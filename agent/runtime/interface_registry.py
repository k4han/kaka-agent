"""Interface Registry — Quản lý vòng đời của các giao diện (Dashboard, Telegram, Discord)."""

import asyncio
import logging
from typing import Dict, List, Optional

from agent.interfaces.base import BaseInterface

logger = logging.getLogger(__name__)


class InterfaceRegistry:
    """Quản lý các interface ngoại vi như Dashboard, Telegram chat, Discord."""

    def __init__(self):
        self._interfaces: Dict[str, BaseInterface] = {}
        # Theo dõi các task asyncio của các interface
        self._tasks: Dict[str, asyncio.Task] = {}

    async def register(self, name: str, interface: BaseInterface, auto_start: bool = True) -> None:
        """Đăng ký một interface mới.
        
        Args:
            name: Tên định danh (vd: 'dashboard', 'telegram')
            interface: Thể hiện của lớp kế thừa BaseInterface
            auto_start: Tự động gọi start() sau khi đăng ký thành công
        """
        if name in self._interfaces:
            logger.warning("Vô tình ghi đè interface: %s", name)

        self._interfaces[name] = interface
        logger.info("Đã đăng ký interface: %s", name)

        if auto_start:
            await self.start(name)

    async def start(self, name: str) -> None:
        """Khởi động một interface."""
        if name not in self._interfaces:
            logger.error("Không tìm thấy interface: %s", name)
            return

        interface = self._interfaces[name]
        if interface.is_running:
            logger.debug("Interface %s đã đang chạy.", name)
            return

        logger.info("Đang khởi động interface %s...", name)
        try:
            # Tạo một task riêng biệt để chạy interface (đặc biệt hữu ích cho Dashboard - uvicorn / Telegram polling)
            task = asyncio.create_task(interface.start())
            self._tasks[name] = task
        except Exception as e:
            logger.error("Lỗi khi khởi động %s: %s", name, e)

    async def stop(self, name: str) -> None:
        """Dừng một interface."""
        if name not in self._interfaces:
            return

        interface = self._interfaces[name]
        if not interface.is_running:
            return

        logger.info("Đang dừng interface %s...", name)
        try:
            await interface.stop()
            
            # Đợi task kết thúc nếu có
            if name in self._tasks:
                task = self._tasks[name]
                if not task.done():
                    # Gọi cancel() nếu task không tự thoát
                    task.cancel()
                    try:
                        await task
                    except asyncio.CancelledError:
                        pass
                del self._tasks[name]
                
        except Exception as e:
            logger.error("Lỗi khi dừng %s: %s", name, e)

    def get(self, name: str) -> Optional[BaseInterface]:
        """Lấy một interface theo tên."""
        return self._interfaces.get(name)

    async def teardown_all(self) -> None:
        """Dừng tất cả các module khi shutdown ứng dụng."""
        logger.info("Teardown: Đang đóng tất cả các giao diện...")
        # Tạo danh sách các tác vụ stop
        stop_tasks = [self.stop(name) for name in self._interfaces.keys()]
        if stop_tasks:
            await asyncio.gather(*stop_tasks, return_exceptions=True)
        self._interfaces.clear()
        self._tasks.clear()
        logger.info("Teardown hoàn tất.")

    def health_check(self) -> Dict[str, dict]:
        """Báo cáo tình trạng của tất cả các giao diện."""
        return {
            name: (interface.health_check() if hasattr(interface, 'health_check') else {"status": "ok" if interface.is_running else "stopped"})
            for name, interface in self._interfaces.items()
        }
