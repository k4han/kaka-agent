import asyncio
import logging
from agent.interfaces.base import BaseInterface

logger = logging.getLogger(__name__)

class CliInterface(BaseInterface):
    """Command Line Interface (Terminal/Console) dành cho Dev/Debug."""
    
    def __init__(self):
        self._running = False
        
    @property
    def is_running(self) -> bool:
        return self._running
        
    async def start(self) -> None:
        """Khởi động vòng lặp chat CLI."""
        if self._running:
            return
            
        self._running = True
        logger.info("Bắt đầu giao diện CLI. Gõ 'exit' để thoát.")
        
        # Implement a basic REPL loop placeholder
        print("🤖 Kaka-Agent CLI (Dev Mode). Gõ 'q' hoặc 'exit' để thoát.")
        
        while self._running:
            try:
                # This is async, blocking input needs thread executor in real implementation
                user_msg = input("Bạn: ")
                if user_msg.lower() in ("q", "quit", "exit"):
                    break
                    
                print(f"🤖 Đang chờ xử lý: {user_msg} ... (Chưa implement gọi Agent hoàn chỉnh)")
                # response = await self.facade.chat(user_msg, thread_id="cli-user")
                # print(f"Agent: {response}")
            except (KeyboardInterrupt, EOFError):
                break
                
        await self.stop()
        
    async def stop(self) -> None:
        """Dừng CLI."""
        self._running = False
        logger.info("Đã đóng giao diện CLI.")
