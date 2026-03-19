"""Application lifecycle — startup, run loop, and graceful shutdown."""

import asyncio
import logging
import os
import signal
import sys
from contextlib import suppress
from pathlib import Path

logger = logging.getLogger(__name__)


async def shutdown(interface_registry, bot_manager, scheduler):
    """Gracefully shutdown the application."""
    logger.info("Starting graceful shutdown...")

    if interface_registry:
        await interface_registry.teardown_all()

    checkpointers_to_close = []
    if bot_manager:
        checkpointers_to_close = bot_manager.get_all_checkpoints()

    if bot_manager:
        try:
            await bot_manager.shutdown()
        except Exception:
            pass

    if scheduler:
        try:
            await scheduler.stop()
        except Exception:
            pass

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
            logger.info(f"Flushed & closed {len(closed)} checkpointer(s)")

    try:
        from agent.core.agent_runtime import AgentRuntimeProvider
        from agent.services.core.provider import services
        runtime_provider = services.get(AgentRuntimeProvider)
        await runtime_provider.aclose()
    except Exception as e:
        logger.error(f"Error closing runtime provider: {e}", exc_info=True)

    try:
        from agent.services.core.provider import services
        from agent.tools.bash_tools.manager import TerminalSessionManager
        if services.has(TerminalSessionManager):
            session_manager = services.get(TerminalSessionManager)
            session_manager.close_all_sessions()
            logger.info("Closed all terminal sessions")
    except Exception:
        pass

    logger.info("Graceful shutdown complete. Bye!")


async def run_agent():
    logger.info("Starting Kaka-Agent v2...")

    from agent.core.agent_runtime import AgentRuntimeProvider
    from agent.dashboard.interface import DashboardInterface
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
    from agent.services.bots.bot_manager import BotManager
    from agent.services.core.config_store import ConfigStore
    from agent.services.core.container import init_services
    from agent.services.core.provider import services
    from agent.services.scheduler.scheduler import SchedulerService

    # 1. Initialize Core Services
    init_services()

    config_store = services.get(ConfigStore)
    runtime_provider = services.get(AgentRuntimeProvider)
    interface_registry = services.get(InterfaceRegistry)
    bot_manager = services.get(BotManager)
    scheduler = services.get(SchedulerService)

    # 1.1 Warn early if no provider configured (agent will start but chat will fail)
    providers = config_store.get("agent.providers")
    has_provider = isinstance(providers, dict) and any(
        isinstance(v, dict) and v.get("enabled", True) for v in providers.values()
    )
    if not has_provider:
        logger.warning(
            "No LLM provider configured — the agent will start but cannot process "
            "chat requests. Configure a provider via dashboard (http://localhost:8000) "
            "or run 'agent config'."
        )

    # 1.2 Set working directory
    raw_working_dir = config_store.get("agent.working_dir")
    if raw_working_dir:
        working_dir = Path(raw_working_dir)
        if str(raw_working_dir).startswith("~"):
            working_dir = working_dir.expanduser()
        working_dir = working_dir.resolve()
    else:
        working_dir = Path.home() / "kaka-agent"

    if working_dir.is_dir():
        os.chdir(working_dir)
        logger.info(f"Working directory: {working_dir}")
    else:
        logger.warning(f"Working directory does not exist: {working_dir}, keeping {Path.cwd()}")

    try:
        await scheduler.start()
        logger.info("Scheduler service started")
    except Exception as e:
        logger.warning(f"Scheduler startup failed: {e}")

    # 2. Register & Start Interfaces
    dashboard_enabled = config_store.get("dashboard.enabled")
    acp_enabled = config_store.get("acp.enabled")

    default_model = config_store.get("agent.default_model")
    default_provider = config_store.get("agent.default_provider")

    if not default_provider and isinstance(default_model, str) and "/" in default_model:
        default_provider = default_model.split("/", 1)[0]

    acp_model_options = get_dashboard_configured_model_options()
    if not acp_model_options and isinstance(default_model, str) and default_model.strip():
        acp_model_options = [default_model.strip()]

    if dashboard_enabled or acp_enabled:
        api_interface = ApiInterface(config_store=config_store)
        await interface_registry.register("api", api_interface, auto_start=True)
        shared_facade = runtime_provider.get_default_facade()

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

    if config_store.get("bots.telegram.enabled"):
        try:
            bot_manager.register(
                "telegram",
                working_dir=str(working_dir),
                facade=runtime_provider.get_default_facade(),
                interface_profile=TELEGRAM_PROFILE,
            )
            await bot_manager.start("telegram")
        except ValueError as e:
            logger.warning(f"Telegram bot: {e}")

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
            logger.warning(f"Discord bot: {e}")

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
        await _request_shutdown("Received stop signal, starting graceful shutdown...")
    finally:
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


def _teardown_loop(loop: asyncio.AbstractEventLoop) -> None:
    """Cancel pending tasks and close event loop. Errors are logged, not suppressed."""
    pending = [t for t in asyncio.all_tasks(loop) if not t.done()]
    if pending:
        logger.warning("Loop teardown: force-cancelling %d task(s)", len(pending))
        for task in pending:
            task.cancel()
        try:
            loop.run_until_complete(asyncio.wait(pending, timeout=2.0))
        except Exception as exc:
            logger.debug("Error waiting for pending tasks during teardown: %s", exc)

    for step_name, coro in [
        ("shutdown_asyncgens", loop.shutdown_asyncgens()),
        ("shutdown_default_executor", loop.shutdown_default_executor()),
    ]:
        try:
            loop.run_until_complete(coro)
        except Exception as exc:
            logger.debug("Error in loop.%s: %s", step_name, exc)

    loop.close()


def run_agent_managed() -> None:
    """Run agent with bounded loop teardown to avoid hanging forever on exit."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(run_agent())
    except asyncio.CancelledError:
        # Expected when graceful shutdown cancels the main task.
        logger.info("Main task cancelled during shutdown; continuing teardown.")
    finally:
        _teardown_loop(loop)
