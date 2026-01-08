import subprocess
import threading
import time
import uuid
from dataclasses import dataclass
from queue import Empty, Queue
from typing import Dict, List, Optional

from langchain.tools import tool


@dataclass
class TerminalSession:
    session_id: str
    working_dir: str
    process: subprocess.Popen
    output_queue: Queue
    error_queue: Queue
    is_running: bool = True


class TerminalSessionManager:
    def __init__(self):
        self.sessions: Dict[str, TerminalSession] = {}

    def create_session(self, working_dir: str, session_name: Optional[str] = None) -> str:
        """Tạo terminal session mới với working directory"""
        session_id = session_name or f"term_{uuid.uuid4().hex[:8]}"

        # Sử dụng PowerShell với cấu hình tối ưu
        process = subprocess.Popen(
            ["pwsh.exe", "-NoLogo", "-NoProfile", "-NoExit", "-Command", "-"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            cwd=working_dir,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
            encoding="utf-8",
            errors="replace",
        )

        output_queue = Queue()
        error_queue = Queue()

        def read_output(pipe, queue):
            try:
                for line in iter(pipe.readline, ""):
                    if line:
                        queue.put(line.rstrip())
            except Exception as e:
                queue.put(f"Error reading output: {str(e)}")

        threading.Thread(
            target=read_output, args=(process.stdout, output_queue), daemon=True
        ).start()

        threading.Thread(
            target=read_output, args=(process.stderr, error_queue), daemon=True
        ).start()

        session = TerminalSession(
            session_id=session_id,
            working_dir=working_dir,
            process=process,
            output_queue=output_queue,
            error_queue=error_queue,
        )

        self.sessions[session_id] = session

        # Chờ một chút để terminal khởi tạo
        time.sleep(0.2)
        # Xóa bỏ các thông báo khởi tạo
        self._clear_queues(session)

        return session_id

    def _clear_queues(self, session: TerminalSession):
        """Xóa các message khởi tạo không cần thiết"""
        try:
            while not session.output_queue.empty():
                session.output_queue.get_nowait()
            while not session.error_queue.empty():
                session.error_queue.get_nowait()
        except Empty:
            pass

    def execute_command(
        self,
        session_id: str,
        command: str,
        timeout: float = 5.0,
        wait_for_output: bool = True,
    ) -> Dict[str, any]:
        """Thực thi lệnh trong session"""
        if session_id not in self.sessions:
            return {"error": f"Session {session_id} không tồn tại"}

        session = self.sessions[session_id]

        if not session.is_running or session.process.poll() is not None:
            return {"error": f"Session {session_id} không còn hoạt động"}

        # Cảnh báo nếu session có thể đang chạy background process
        if (
            hasattr(session, "has_background_process")
            and session.has_background_process
        ):
            return {
                "warning": f"Session {session_id} đang chạy background process. Nên tạo session mới để chạy lệnh.",
                "session_id": session_id,
            }

        try:
            # Gửi lệnh
            session.process.stdin.write(command + "\n")
            session.process.stdin.flush()

            if not wait_for_output:
                # Đánh dấu session đang có background process
                session.has_background_process = True
                return {
                    "session_id": session_id,
                    "command": command,
                    "status": "running_background",
                }

            output_lines = []
            error_lines = []

            start_time = time.time()
            last_output_time = start_time
            idle_timeout = 30.0  # Timeout khi không có output mới

            while time.time() - start_time < timeout:
                got_output = False

                try:
                    line = session.output_queue.get(timeout=0.1)
                    output_lines.append(line)
                    last_output_time = time.time()
                    got_output = True
                except Empty:
                    pass

                try:
                    err = session.error_queue.get_nowait()
                    # Lọc bỏ các thông báo PSReadline không cần thiết
                    if "PSReadline" not in err:
                        error_lines.append(err)
                    last_output_time = time.time()
                    got_output = True
                except Empty:
                    pass

                # Nếu không có output mới trong idle_timeout, coi như hoàn thành
                if not got_output and (time.time() - last_output_time) > idle_timeout:
                    break

            return {
                "session_id": session_id,
                "command": command,
                "output": "\n".join(output_lines),
                "stderr": "\n".join(error_lines),
                "status": "completed",
            }

        except Exception as e:
            return {"error": str(e)}

    def get_session_output(
        self, session_id: str, timeout: float = 1.0
    ) -> Dict[str, any]:
        """Lấy output từ background process"""
        if session_id not in self.sessions:
            return {"error": f"Session {session_id} không tồn tại"}

        session = self.sessions[session_id]
        output_lines = []
        error_lines = []

        start_time = time.time()
        while time.time() - start_time < timeout:
            try:
                line = session.output_queue.get(timeout=0.1)
                output_lines.append(line)
            except Empty:
                pass

            try:
                err = session.error_queue.get_nowait()
                if "PSReadline" not in err:
                    error_lines.append(err)
            except Empty:
                pass

            if (
                not session.is_running
                and session.output_queue.empty()
                and session.error_queue.empty()
            ):
                break

        return {
            "session_id": session_id,
            "output": "\n".join(output_lines),
            "stderr": "\n".join(error_lines),
            "is_running": session.process.poll() is None,
        }

    def list_sessions(self) -> List[Dict]:
        """Liệt kê tất cả sessions đang active"""
        return [
            {
                "session_id": sid,
                "working_dir": s.working_dir,
                "is_running": s.process.poll() is None,
            }
            for sid, s in self.sessions.items()
        ]

    def close_session(self, session_id: str) -> bool:
        """Đóng terminal session và kill tất cả process con"""
        if session_id not in self.sessions:
            return False

        session = self.sessions[session_id]
        session.is_running = False

        try:
            # Gửi lệnh exit
            session.process.stdin.write("exit\n")
            session.process.stdin.flush()
            session.process.stdin.close()
            session.process.wait(timeout=3)
        except:
            pass

        # Kill tất cả process trong process group
        try:
            import psutil

            # Lấy tất cả child processes
            try:
                parent = psutil.Process(session.process.pid)
                children = parent.children(recursive=True)

                # Kill từng child process
                for child in children:
                    try:
                        child.kill()
                    except:
                        pass

                # Đợi các process kết thúc
                gone, alive = psutil.wait_procs(children, timeout=3)

                # Force kill nếu còn sống
                for p in alive:
                    try:
                        p.kill()
                    except:
                        pass
            except psutil.NoSuchProcess:
                pass

            # Kill main process
            try:
                session.process.terminate()
                session.process.wait(timeout=2)
            except:
                session.process.kill()

        except Exception:
            # Fallback: dùng taskkill
            try:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(session.process.pid)],
                    capture_output=True,
                    timeout=5,
                )
            except:
                pass

        del self.sessions[session_id]
        return True

    def close_all_sessions(self):
        """Đóng tất cả các session"""
        for session_id in list(self.sessions.keys()):
            self.close_session(session_id)


# Global session manager
session_manager = TerminalSessionManager()


@tool
def create_terminal_session(
    working_dir: str, session_name: Optional[str] = None
) -> str:
    """
    Tạo terminal session mới với working directory.

    Args:
        working_dir: Thư mục làm việc cho terminal
        session_name: Tên tùy chọn cho session

    Returns:
        Session ID để sử dụng cho các lệnh tiếp theo
    """
    return session_manager.create_session(working_dir, session_name)


@tool
def execute_terminal_command(
    session_id: str,
    command: str,
    timeout: float = 5.0,
    wait_for_output: bool = True,
) -> Dict[str, any]:
    """
    Thực thi lệnh trong terminal session.

    Args:
        session_id: ID của session
        command: Lệnh cần thực thi
        timeout: Thời gian chờ tối đa (giây)
        wait_for_output: Có chờ output không (False cho background process)

    Returns:
        Dict chứa output, stderr và status
    """
    return session_manager.execute_command(session_id, command, timeout, wait_for_output)


@tool
def get_session_output(session_id: str, timeout: float = 1.0) -> Dict[str, any]:
    """
    Lấy output từ background process.

    Args:
        session_id: ID của session
        timeout: Thời gian chờ output (giây)

    Returns:
        Dict chứa output và stderr hiện tại
    """
    return session_manager.get_session_output(session_id, timeout)


@tool
def list_terminal_sessions() -> str:
    """
    Liệt kê tất cả các terminal session đang hoạt động.

    Returns:
        Danh sách các session với thông tin chi tiết
    """
    sessions = session_manager.list_sessions()
    if not sessions:
        return "Không có session nào đang hoạt động"

    result = "Các session đang hoạt động:\n"
    for s in sessions:
        status = "✓ Running" if s["is_running"] else "✗ Stopped"
        result += f"  • {s['session_id']} - {s['working_dir']} [{status}]\n"
    return result


@tool
def close_terminal_sessions(session_ids: List[str] = []) -> str:
    """
    Đóng một hoặc nhiều terminal session. Nếu list rỗng thì đóng tất cả.

    Args:
        session_ids: Danh sách ID của các session cần đóng. [] để đóng tất cả session.

    Returns:
        Thông báo kết quả

    Examples:
        - close_terminal_sessions(["term_abc123"]) -> Đóng 1 session cụ thể
        - close_terminal_sessions(["term_abc123", "term_def456"]) -> Đóng nhiều session
        - close_terminal_sessions([]) -> Đóng tất cả session
    """
    # Nếu list rỗng -> đóng tất cả
    if not session_ids:
        count = len(session_manager.sessions)
        session_manager.close_all_sessions()
        return f"Đã đóng tất cả {count} session(s)"

    # Đóng từng session trong list
    closed = []
    not_found = []

    for session_id in session_ids:
        success = session_manager.close_session(session_id)
        if success:
            closed.append(session_id)
        else:
            not_found.append(session_id)

    # Tạo thông báo kết quả
    result = []
    if closed:
        result.append(f"Đã đóng {len(closed)} session(s): {', '.join(closed)}")
    if not_found:
        result.append(
            f"Không tìm thấy {len(not_found)} session(s): {', '.join(not_found)}"
        )

    return "\n".join(result) if result else "Không có session nào được đóng"
