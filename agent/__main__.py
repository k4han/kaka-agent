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

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

async def shutdown(interface_registry, bot_manager, scheduler):
    """Gracefully shutdown the application."""
    logger.info("Bắt đầu tắt ứng dụng an toàn (Graceful shutdown)...")
    
    # 1. Stop all interfaces (Dashboard, Telegram, Discord...)
    if interface_registry:
        await interface_registry.teardown_all()
    
    # Lấy danh sách checkpointers TRƯỚC khi dọn dẹp biến, dù bot_manager đã không còn chạy task riêng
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

async def shutdown_and_stop_loop(interface_registry, bot_manager, scheduler):
    """Shutdown all services and stop the event loop."""
    await shutdown(interface_registry, bot_manager, scheduler)

async def run_agent():
    logger.info("🚀 Khởi động Kaka-Agent v2...")
    
    # 1. Khởi tạo Core Services
    init_services(agent_factory=AgentFacade)
    
    config_store = ServiceRegistry.get(ConfigStore)
    interface_registry = ServiceRegistry.get(InterfaceRegistry)
    bot_manager = ServiceRegistry.get(BotManager)
    scheduler = ServiceRegistry.get(SchedulerService)
    
    # 1.1 Chuyển working directory
    working_dir = Path(config_store.get("agent.working_dir") or config_store.get("working_dir")).expanduser().resolve()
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
    # dashboard_enabled = True # Luôn chạy dashboard trừ khi bị cấm
    dasboard_config = config_store.get("dashboard", {})
    if dasboard_config.get("enabled"):
        dashboard = DashboardInterface(
            host=config_store.get("dashboard.host"),
            port=config_store.get("dashboard.port"),
            provider=config_store.get("agent.default_provider") or config_store.get("default_provider"),
            config_store=config_store,
        )
        await interface_registry.register("dashboard", dashboard, auto_start=True)

    # 2.2 Bots
    
    # Telegram
    if config_store.get("bots.telegram.enabled"):
        try:
            bot_manager.register("telegram", working_dir=str(working_dir))
            # Thay vì để BotManager start rồi tự đẩy vào InterfaceRegistry
            # ở đây caller nắm luồng điều hướng
            bot_instance = bot_manager.get_bot("telegram")
            if bot_instance:
                # Báo cho InterfaceRegistry chạy Task ngầm (polling API)
                await interface_registry.register("telegram", bot_instance, auto_start=True)
                # Báo cho BotManager biết là bot đã bắt đầu
                await bot_manager.start("telegram")
        except ValueError as e:
            logger.warning(f"⚠️ Telegram bot: {e}")

    # Discord
    if config_store.get("bots.discord.enabled"):
        try:
            bot_manager.register("discord", working_dir=str(working_dir))
            bot_instance = bot_manager.get_bot("discord")
            if bot_instance:
                await interface_registry.register("discord", bot_instance, auto_start=True)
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

def main():
    """Synchronous entry point for the CLI."""
    try:
        asyncio.run(run_agent())
    except KeyboardInterrupt:
        logger.info("Forced shutdown (KeyboardInterrupt).")

if __name__ == "__main__":
    main()
