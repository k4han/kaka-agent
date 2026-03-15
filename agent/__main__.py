"""Entry point: python -m agent"""

import asyncio
import logging
import os
import signal
import sys
from pathlib import Path

# Windows: SelectorEventLoop is required for psycopg async and asyncio signal compat
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from agent.core.facade import AgentFacade

# Import interfaces
# Import interfaces
from agent.interfaces.api.interface import ApiInterface
from agent.interfaces.acp.interface import ACPInterface
from agent.dashboard.interface import DashboardInterface
from agent.runtime.interface_registry import InterfaceRegistry
from agent.services.bot_manager import BotManager
from agent.services.config_store import ConfigStore
from agent.services.container import init_services
from agent.services.registry import ServiceRegistry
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

    # 5. Close terminal sessions để tránh zombie processes
    try:
        from agent.tools.bash_tools.manager import TerminalSessionManager
        if ServiceRegistry.has(TerminalSessionManager):
            session_manager = ServiceRegistry.get(TerminalSessionManager)
            session_manager.close_all_sessions()
            logger.info("🖥️ Closed all terminal sessions")
    except Exception:
        pass

    logger.info("Graceful shutdown complete. Bye!")

async def run_agent():
    logger.info("🚀 Starting Kaka-Agent v2...")

    # 1. Initialize Core Services
    init_services(agent_factory=AgentFacade)

    config_store = ServiceRegistry.get(ConfigStore)
    interface_registry = ServiceRegistry.get(InterfaceRegistry)
    bot_manager = ServiceRegistry.get(BotManager)
    scheduler = ServiceRegistry.get(SchedulerService)

    # 1.1 Set working directory
    working_dir = Path(config_store.get("agent.working_dir") or config_store.get("working_dir")).expanduser().resolve()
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
    acp_enabled = config_store.get("acp.enabled", True)  # ACP enabled by default

    # Resolve default LLM config from ConfigStore first, then legacy keys.
    default_model = (
        config_store.get("agent.default_model")
        or config_store.get("default_model")
    )
    default_provider = (
        config_store.get("agent.default_provider")
        or config_store.get("default_provider")
    )

    # Backward compatibility: derive provider from "provider/model" when not explicitly set.
    if not default_provider and isinstance(default_model, str) and "/" in default_model:
        default_provider = default_model.split("/", 1)[0]

    if dashboard_enabled or acp_enabled:
        # 2.1 Start Shared API Server
        api_interface = ApiInterface(config_store=config_store)
        await interface_registry.register("api", api_interface, auto_start=True)

        # 2.2 Dashboard
        if dashboard_enabled:
            dashboard = DashboardInterface(
                app=api_interface.app,
                provider=default_provider,
                model=default_model,
                working_dir=str(working_dir),
            )
            await interface_registry.register("dashboard", dashboard, auto_start=True)

        # 2.3 ACP
        if acp_enabled:
            acp_facade = AgentFacade(
                provider=default_provider,
                model=default_model,
                working_dir=str(working_dir)
            )
            acp_interface = ACPInterface(facade=acp_facade, app=api_interface.app)
            await interface_registry.register("acp", acp_interface, auto_start=True)

    # 2.2 Bots

    # Telegram
    if config_store.get("bots.telegram.enabled"):
        try:
            bot_manager.register("telegram", working_dir=str(working_dir))
            # Start via BotManager (It will automatically delegate to InterfaceRegistry)
            await bot_manager.start("telegram")
        except ValueError as e:
            logger.warning(f"⚠️ Telegram bot: {e}")

    # Discord
    if config_store.get("bots.discord.enabled"):
        try:
            bot_manager.register("discord", working_dir=str(working_dir))
            await bot_manager.start("discord")
        except ValueError as e:
            logger.warning(f"⚠️ Discord bot: {e}")

    # 3. Handle Signals & Run Forever
    loop = asyncio.get_running_loop()

    if sys.platform != "win32":
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(
                sig,
                lambda s=sig: asyncio.create_task(
                    shutdown(interface_registry, bot_manager, scheduler)
                )
            )

    try:
        # Run forever until cancelled
        while True:
            await asyncio.sleep(3600)
    except (asyncio.CancelledError, KeyboardInterrupt):
        # KeyboardInterrupt: Ctrl+C on Windows (no signal handler)
        logger.info("Received stop signal, starting graceful shutdown...")
        await shutdown(interface_registry, bot_manager, scheduler)

def main():
    """Synchronous entry point for the CLI."""
    # KeyboardInterrupt is safely addressed natively in run_agent loop.
    asyncio.run(run_agent())

if __name__ == "__main__":
    main()
