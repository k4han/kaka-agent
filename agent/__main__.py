"""Entry point: python -m agent"""

import asyncio
import concurrent.futures.thread
import logging
import os
import signal
import sys
import threading
from contextlib import suppress
from pathlib import Path

# Windows: SelectorEventLoop is required for psycopg async and asyncio signal compat
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from agent.dashboard.interface import DashboardInterface

# Import interfaces
from agent.interfaces.acp.interface import ACPInterface
from agent.interfaces.api.interface import ApiInterface
from agent.interfaces.profiles import (
    ACP_PROFILE,
    DASHBOARD_PROFILE,
    DISCORD_PROFILE,
    TELEGRAM_PROFILE,
)
from agent.providers.factory import get_dashboard_configured_model_options
from agent.runtime.interface_registry import InterfaceRegistry
from agent.services.agent_runtime import AgentRuntimeProvider
from agent.services.bot_manager import BotManager
from agent.services.config_store import ConfigStore
from agent.services.container import init_services
from agent.services.provider import services
from agent.services.scheduler import SchedulerService

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

async def shutdown(interface_registry, bot_manager, scheduler):
    """Gracefully shutdown the application."""
    logger.info("Starting graceful shutdown...")

    # 1. Stop all interfaces (Dashboard, Telegram, Discord...)
    if interface_registry:
        await interface_registry.teardown_all()

    # Get checkpointers list BEFORE cleanup
    checkpointers_to_close = []
    if bot_manager:
        checkpointers_to_close = bot_manager.get_all_checkpoints()

    # 2.5 Stop bot manager background listeners/tasks
    if bot_manager:
        try:
            await bot_manager.shutdown()
        except Exception:
            pass

    # 3. Stop scheduler
    if scheduler:
        try:
            await scheduler.stop()
        except Exception:
            pass

    # 4. Flush and close checkpointers
    if checkpointers_to_close:
        closed = set()
        for cp in checkpointers_to_close:
            if id(cp) not in closed:
                try:
                    await cp.aclose()
                    closed.add(id(cp))
                except Exception:
                    pass
        if closed:
            logger.info(f"💾 Flushed & closed {len(closed)} checkpointer(s)")

    try:
        runtime_provider = services.get(AgentRuntimeProvider)
        await runtime_provider.aclose()
    except Exception as e:
        logger.error(f"Error closing runtime provider: {e}", exc_info=True)

    # 5. Close terminal sessions để tránh zombie processes
    try:
        from agent.tools.bash_tools.manager import TerminalSessionManager
        if services.has(TerminalSessionManager):
            session_manager = services.get(TerminalSessionManager)
            session_manager.close_all_sessions()
            logger.info("🖥️ Closed all terminal sessions")
    except Exception:
        pass

    logger.info("Graceful shutdown complete. Bye!")

async def run_agent():
    logger.info("🚀 Starting Kaka-Agent v2...")

    # 1. Initialize Core Services
    init_services()

    config_store = services.get(ConfigStore)
    runtime_provider = services.get(AgentRuntimeProvider)
    interface_registry = services.get(InterfaceRegistry)
    bot_manager = services.get(BotManager)
    scheduler = services.get(SchedulerService)

    # 1.2 Set working directory
    # Resolve working_dir from config, with proper path handling for both Unix-style (~) and Windows paths
    raw_working_dir = config_store.get("agent.working_dir")
    if raw_working_dir:
        # Handle both Unix-style ~ and Windows-style paths
        working_dir = Path(raw_working_dir)
        # Expand user home directory (~) first
        if str(raw_working_dir).startswith("~"):
            working_dir = working_dir.expanduser()
        # Then resolve to absolute path
        working_dir = working_dir.resolve()
    else:
        # Fallback to default
        working_dir = Path.home() / "kaka-agent"

    if working_dir.is_dir():
        os.chdir(working_dir)
        logger.info(f"📂 Working directory: {working_dir}")
    else:
        logger.warning(f"⚠️ Working directory does not exist: {working_dir}, keeping {Path.cwd()}")

    # Start scheduler
    try:
        await scheduler.start()
        logger.info("⏰ Scheduler service started")
    except Exception as e:
        logger.warning(f"⚠️ Scheduler startup failed: {e}")

    # 2. Register & Start Interfaces

    # Check if we need the API server (Dashboard or ACP enabled)
    dashboard_enabled = config_store.get("dashboard.enabled")
    acp_enabled = config_store.get("acp.enabled")

    default_model = config_store.get("agent.default_model")
    default_provider = config_store.get("agent.default_provider")

    # Backward compatibility: derive provider from "provider/model" when not explicitly set.
    if not default_provider and isinstance(default_model, str) and "/" in default_model:
        default_provider = default_model.split("/", 1)[0]

    # ACP model selector now uses a single source of truth: providers configured via dashboard.
    acp_model_options = get_dashboard_configured_model_options()
    if not acp_model_options and isinstance(default_model, str) and default_model.strip():
        acp_model_options = [default_model.strip()]

    if dashboard_enabled or acp_enabled:
        # 2.1 Start Shared API Server
        api_interface = ApiInterface(config_store=config_store)
        await interface_registry.register("api", api_interface, auto_start=True)
        shared_facade = runtime_provider.get_default_facade()

        # 2.2 Dashboard
        if dashboard_enabled:
            dashboard = DashboardInterface(
                app=api_interface.app,
                provider=default_provider,
                model=default_model,
                working_dir=str(working_dir),
                facade=shared_facade,
                interface_profile=DASHBOARD_PROFILE,
            )
            await interface_registry.register("dashboard", dashboard, auto_start=True)

        # 2.3 ACP
        if acp_enabled:
            acp_interface = ACPInterface(
                facade=shared_facade,
                app=api_interface.app,
                provider=default_provider,
                model=default_model,
                model_options=acp_model_options,
                interface_profile=ACP_PROFILE,
            )
            await interface_registry.register("acp", acp_interface, auto_start=True)

    # 2.2 Bots

    # Telegram
    if config_store.get("bots.telegram.enabled"):
        try:
            bot_manager.register(
                "telegram",
                working_dir=str(working_dir),
                facade=runtime_provider.get_default_facade(),
                interface_profile=TELEGRAM_PROFILE,
            )
            # Start via BotManager (It will automatically delegate to InterfaceRegistry)
            await bot_manager.start("telegram")
        except ValueError as e:
            logger.warning(f"⚠️ Telegram bot: {e}")

    # Discord
    if config_store.get("bots.discord.enabled"):
        try:
            bot_manager.register(
                "discord",
                working_dir=str(working_dir),
                facade=runtime_provider.get_default_facade(),
                interface_profile=DISCORD_PROFILE,
            )
            await bot_manager.start("discord")
        except ValueError as e:
            logger.warning(f"⚠️ Discord bot: {e}")

    # 3. Handle signals and block until stop requested
    loop = asyncio.get_running_loop()
    stop_event = asyncio.Event()
    shutdown_started = False

    async def _request_shutdown(reason: str) -> None:
        nonlocal shutdown_started
        if shutdown_started:
            return
        shutdown_started = True
        logger.info(reason)
        await shutdown(interface_registry, bot_manager, scheduler)
        stop_event.set()

    if sys.platform != "win32":
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(
                sig,
                lambda s=sig: asyncio.create_task(
                    _request_shutdown(f"Received signal {s.name}, starting graceful shutdown...")
                )
            )

    try:
        await stop_event.wait()
    except (asyncio.CancelledError, KeyboardInterrupt):
        # KeyboardInterrupt: Ctrl+C on Windows (no loop signal handler)
        await _request_shutdown("Received stop signal, starting graceful shutdown...")
    finally:
        # Best-effort: cancel remaining tasks so process can exit cleanly.
        current = asyncio.current_task()
        pending = [
            t for t in asyncio.all_tasks()
            if t is not current and not t.done()
        ]
        if pending:
            logger.info("Cancelling %d pending task(s) before exit...", len(pending))
            for task in pending:
                task.cancel()
            with suppress(Exception):
                await asyncio.wait_for(
                    asyncio.gather(*pending, return_exceptions=True),
                    timeout=2.0,
                )


def _run_agent_managed() -> None:
    """Run agent with bounded loop teardown to avoid hanging forever on exit."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    try:
        try:
            loop.run_until_complete(run_agent())
        except asyncio.CancelledError:
            # A cancelled main task during shutdown is expected in some edge cases.
            logger.info("Main task cancelled during shutdown; continuing teardown.")
    finally:
        pending = [t for t in asyncio.all_tasks(loop) if not t.done()]
        if pending:
            logger.warning("Loop teardown: force-cancelling %d task(s)", len(pending))
            for task in pending:
                task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                loop.run_until_complete(asyncio.wait(pending, timeout=2.0))
        with suppress(asyncio.CancelledError, Exception):
            loop.run_until_complete(loop.shutdown_asyncgens())
        with suppress(asyncio.CancelledError, Exception):
            loop.run_until_complete(loop.shutdown_default_executor())
        loop.close()

def main() -> int:
    """Synchronous entry point for the CLI."""
    # Handle 'agent config ...' subcommand before starting the full agent
    if len(sys.argv) > 1 and sys.argv[1] == "config":
        from agent.cli.config_cmd import handle_config_command
        return handle_config_command(sys.argv[2:])

    # First-run setup wizard (must run in sync context, before async loop)
    from agent.cli.setup_wizard import needs_setup, run_setup_wizard
    from agent.services.config_store import ConfigStore as _CS
    _setup_store = _CS()
    _setup_store.migrate_from_legacy()
    _setup_store.bootstrap_defaults()
    if needs_setup(_setup_store):
        run_setup_wizard(_setup_store)
    del _setup_store

    exit_code = 0
    try:
        # KeyboardInterrupt is handled in run_agent; this is a hard fallback.
        _run_agent_managed()
    except asyncio.CancelledError:
        # Do not treat graceful cancellation during shutdown as a crash.
        exit_code = 0
    except KeyboardInterrupt:
        # Ctrl+C is an expected shutdown path for local CLI runs.
        exit_code = 0
    except Exception:
        logger.exception("Unhandled error in main")
        exit_code = 1
    finally:
        # Ask global ThreadPoolExecutor workers to exit (commonly named asyncio_*).
        with suppress(Exception):
            concurrent.futures.thread._python_exit()

        # Give non-daemon threads a brief chance to finish naturally.
        for t in threading.enumerate():
            if t is threading.main_thread() or not t.is_alive() or t.daemon:
                continue
            with suppress(Exception):
                t.join(timeout=0.3)

        alive_non_daemon = [
            t for t in threading.enumerate()
            if t is not threading.main_thread() and t.is_alive() and not t.daemon
        ]
        if alive_non_daemon:
            names = ", ".join(t.name for t in alive_non_daemon)
            logger.warning(
                "Force-exiting process due to lingering non-daemon thread(s): %s",
                names,
            )
            os._exit(exit_code)

    logger.info("Process exiting with code %d", exit_code)
    return exit_code

if __name__ == "__main__":
    raise SystemExit(main())
