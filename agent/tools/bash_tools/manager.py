import subprocess
import threading
import time
import uuid
from dataclasses import dataclass
from queue import Empty, Queue
from typing import Any, Dict, List, Optional

from agent.utils.sandbox import build_safe_env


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
        """Create a new terminal session with working directory"""
        session_id = session_name or f"term_{uuid.uuid4().hex[:8]}"

        # Use PowerShell with optimized configuration
        safe_env = build_safe_env()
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
            env=safe_env,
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

        # Wait a bit for terminal to initialize
        time.sleep(0.2)
        # Clear initialization messages
        self._clear_queues(session)

        return session_id

    def _clear_queues(self, session: TerminalSession):
        """Clear unnecessary initialization messages"""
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
        working_dir: str | None = None,
    ) -> Dict[str, Any]:
        """Execute command in session, auto-create if not exists"""
        if session_id not in self.sessions:
            if working_dir is None:
                return {"error": f"Session {session_id} does not exist and no working_dir provided"}
            self.create_session(working_dir, session_id)

        session = self.sessions[session_id]

        if not session.is_running or session.process.poll() is not None:
            return {"error": f"Session {session_id} is no longer active"}

        # Warning if session may have a background process running
        if (
            hasattr(session, "has_background_process")
            and session.has_background_process
        ):
            return {
                "warning": f"Session {session_id} has a background process running. Consider creating a new session.",
                "session_id": session_id,
            }

        try:
            # Send command
            session.process.stdin.write(command + "\n")
            session.process.stdin.flush()

            if not wait_for_output:
                # Mark session as having background process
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
            idle_timeout = 30.0  # Timeout when no new output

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
                    # Filter out unnecessary PSReadline messages
                    if "PSReadline" not in err:
                        error_lines.append(err)
                    last_output_time = time.time()
                    got_output = True
                except Empty:
                    pass

                # If no new output within idle_timeout, consider complete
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
    ) -> Dict[str, Any]:
        """Get output from background process"""
        if session_id not in self.sessions:
            return {"error": f"Session {session_id} does not exist"}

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
        """List all active sessions"""
        return [
            {
                "session_id": sid,
                "working_dir": s.working_dir,
                "is_running": s.process.poll() is None,
            }
            for sid, s in self.sessions.items()
        ]

    def close_session(self, session_id: str) -> bool:
        """Close terminal session and kill all child processes"""
        if session_id not in self.sessions:
            return False

        session = self.sessions[session_id]
        session.is_running = False

        try:
            # Send exit command
            session.process.stdin.write("exit\n")
            session.process.stdin.flush()
            session.process.stdin.close()
            session.process.wait(timeout=3)
        except Exception:
            pass

        # Kill all processes in process group
        try:
            import psutil

            # Get all child processes
            try:
                parent = psutil.Process(session.process.pid)
                children = parent.children(recursive=True)

                # Kill each child process
                for child in children:
                    try:
                        child.kill()
                    except Exception:
                        pass

                # Wait for processes to terminate
                gone, alive = psutil.wait_procs(children, timeout=3)

                # Force kill if still alive
                for p in alive:
                    try:
                        p.kill()
                    except Exception:
                        pass
            except psutil.NoSuchProcess:
                pass

            # Kill main process
            try:
                session.process.terminate()
                session.process.wait(timeout=2)
            except Exception:
                session.process.kill()

        except Exception:
            # Fallback: use taskkill
            try:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(session.process.pid)],
                    capture_output=True,
                    timeout=5,
                )
            except Exception:
                pass

        del self.sessions[session_id]
        return True

    def close_all_sessions(self):
        """Close all sessions"""
        for session_id in list(self.sessions.keys()):
            self.close_session(session_id)


