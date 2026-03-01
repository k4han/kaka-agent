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

from agent.config import settings
from agent.core.facade import AgentFacade
from agent.services.container import init_services
from agent.services.registry import ServiceRegistry
from agent.runtime.interface_registry import InterfaceRegistry
from agent.services.config_store import ConfigStore
from agent.services.bot_manager import BotManager
from agent.services.scheduler import SchedulerService

# Import interfaces
from agent.dashboard.interface import DashboardInterface
from agent.interfaces.messenger.telegram import create_telegram_bot
from agent.interfaces.messenger.discord import create_discord_bot

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

async def shutdown(interface_registry, bot_manager, scheduler):
    """Gracefully shutdown the application."""
    logger.info("Bắt đầu tắt ứng dụng an toàn (Graceful shutdown)...")
    
    # 1. Stop all interfaces (Dashboard, v.v., KHÔNG bao gồm bots)
    if interface_registry:
        await interface_registry.teardown_all()
    
    # Lấy danh sách checkpointers TRƯỚC khi dừng bots
    checkpointers_to_close = []
    if bot_manager:
        checkpointers_to_close = bot_manager.get_all_checkpoints()

    # 2. Stop bots via BotManager (Nguồn duy nhất quản lý bots)
    if bot_manager:
        await bot_manager.stop_all()
    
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
        from agent.tools.bash import session_manager
        session_manager.close_all_sessions()
        logger.info("🖥️ Closed all terminal sessions")
    except Exception:
        pass
        
    logger.info("Graceful shutdown complete. Bye!")

async def shutdown_and_stop_loop(interface_registry, bot_manager, scheduler):
    """Shutdown all services and stop the event loop."""
    await shutdown(interface_registry, bot_manager, scheduler)

async def main():
    logger.info("🚀 Khởi động Kaka-Agent v2...")
    
    # 1. Khởi tạo Core Services
    init_services(agent_factory=AgentFacade)
    
    config_store = ServiceRegistry.get(ConfigStore)
    interface_registry = ServiceRegistry.get(InterfaceRegistry)
    bot_manager = ServiceRegistry.get(BotManager)
    scheduler = ServiceRegistry.get(SchedulerService)
    
    # 1.1 Chuyển working directory
    working_dir = Path(config_store.get("agent.working_dir", settings.working_dir)).expanduser().resolve()
    if working_dir.is_dir():
        os.chdir(working_dir)
        logger.info(f"📂 Working directory: {working_dir}")
    else:
        logger.warning(f"⚠️ Working directory không tồn tại: {working_dir}, giữ nguyên {Path.cwd()}")
    
    # Start scheduler
    try:
        await scheduler.start()
        logger.info("⏰ Scheduler service started")
    except Exception as e:
        logger.warning(f"⚠️ Khởi động scheduler thất bại: {e}")

    # 2. Đăng ký & Khởi chạy các Interfaces
    # 2.1 Dashboard
    dashboard_enabled = True # Luôn chạy dashboard trừ khi bị cấm
    if dashboard_enabled:
        dashboard = DashboardInterface(
            host=config_store.get("dashboard.host", settings.dashboard.host),
            port=config_store.get("dashboard.port", settings.dashboard.port),
            provider=config_store.get("agent.default_provider", getattr(settings, "default_provider", None)),
            config_store=config_store,
        )
        await interface_registry.register("dashboard", dashboard, auto_start=True)

    # 2.2 Bots
    bots_config = config_store.get("bots", {})
    
    # Telegram
    telegram_config = bots_config.get("telegram", {})
    if telegram_config.get("enabled"):
        telegram_token = telegram_config.get("token")
        if telegram_token:
            bot_manager.register("telegram", create_telegram_bot, token=telegram_token)
            await bot_manager.start("telegram")

    # Discord
    discord_config = bots_config.get("discord", {})
    if discord_config.get("enabled"):
        discord_token = discord_config.get("token")
        if discord_token:
            bot_manager.register("discord", create_discord_bot, token=discord_token)
            await bot_manager.start("discord")
                
    # 3. Handle Signals & Run Forever
    loop = asyncio.get_running_loop()
    
    if sys.platform != "win32":
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(
                sig, 
                lambda s=sig: asyncio.create_task(
                    shutdown_and_stop_loop(interface_registry, bot_manager, scheduler)
                )
            )

    try:
        # Chạy vĩnh viễn cho đến khi bị huỷ
        while True:
            await asyncio.sleep(3600)
    except (asyncio.CancelledError, KeyboardInterrupt):
        # KeyboardInterrupt: Ctrl+C trên Windows (không có signal handler)
        logger.info("Nhận tín hiệu dừng, bắt đầu graceful shutdown...")
        await shutdown(interface_registry, bot_manager, scheduler)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Forced shutdown (KeyboardInterrupt).")
