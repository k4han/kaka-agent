import subprocess
import threading
import time
import uuid
from dataclasses import dataclass
from queue import Empty, Queue
from typing import Any, Dict, List, Optional

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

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
    ) -> Dict[str, Any]:
        """Execute command in session"""
        if session_id not in self.sessions:
            return {"error": f"Session {session_id} does not exist"}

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


# Global session manager
session_manager = TerminalSessionManager()


# ===================== Pydantic Input Schemas =====================

class CreateSessionInput(BaseModel):
    session_name: Optional[str] = Field(
        default=None,
        description="Optional name for the session. If not provided, an ID will be auto-generated."
    )


class ExecuteCommandInput(BaseModel):
    session_id: str = Field(description="ID of the session to execute command in")
    command: str = Field(description="Command to execute")
    timeout: float = Field(default=5.0, description="Maximum wait time in seconds")
    wait_for_output: bool = Field(
        default=True,
        description="Whether to wait for output (False for background processes)"
    )


class GetSessionOutputInput(BaseModel):
    session_id: str = Field(description="ID of the session")
    timeout: float = Field(default=1.0, description="Time to wait for output in seconds")


class CloseSessionsInput(BaseModel):
    session_ids: List[str] = Field(
        default_factory=list,
        description="List of session IDs to close. Empty list closes all sessions."
    )


# ===================== BashToolkit Class =====================

class BashToolkit:
    """
    Toolkit for managing terminal sessions with a fixed working directory.
    
    Similar to FileManagementToolkit, this toolkit allows:
    - Creating and managing terminal sessions
    - Executing commands in a predefined working directory
    - Monitoring output from background processes
    
    Usage:
        toolkit = BashToolkit(working_dir="/path/to/project")
        tools = toolkit.get_tools()
    """

    def __init__(self, working_dir: str):
        """
        Initialize BashToolkit with working directory.
        
        Args:
            working_dir: Default working directory for all terminal sessions
        """
        self.working_dir = working_dir
        self._session_manager = session_manager

    def _create_terminal_session(self, session_name: Optional[str] = None) -> str:
        """
        Create a new terminal session in the working directory.
        
        Args:
            session_name: Optional name for the session
            
        Returns:
            Session ID for subsequent commands
        """
        return self._session_manager.create_session(self.working_dir, session_name)

    def _execute_terminal_command(
        self,
        session_id: str,
        command: str,
        timeout: float = 5.0,
        wait_for_output: bool = True,
    ) -> Dict[str, Any]:
        """
        Execute command in terminal session.
        
        Args:
            session_id: ID of the session
            command: Command to execute
            timeout: Maximum wait time in seconds
            wait_for_output: Whether to wait for output (False for background processes)
            
        Returns:
            Dict containing output, stderr and status
        """
        return self._session_manager.execute_command(
            session_id, command, timeout, wait_for_output
        )

    def _get_session_output(
        self, session_id: str, timeout: float = 1.0
    ) -> Dict[str, Any]:
        """
        Get output from background process.
        
        Args:
            session_id: ID of the session
            timeout: Time to wait for output in seconds
            
        Returns:
            Dict containing current output and stderr
        """
        return self._session_manager.get_session_output(session_id, timeout)

    def _list_terminal_sessions(self) -> str:
        """
        List all active terminal sessions.
        
        Returns:
            List of sessions with detailed information
        """
        sessions = self._session_manager.list_sessions()
        if not sessions:
            return "No active sessions"

        result = f"Working directory: {self.working_dir}\n"
        result += "Active sessions:\n"
        for s in sessions:
            status = "✓ Running" if s["is_running"] else "✗ Stopped"
            result += f"  • {s['session_id']} - {s['working_dir']} [{status}]\n"
        return result

    def _close_terminal_sessions(self, session_ids: List[str] = None) -> str:
        """
        Close one or more terminal sessions.
        
        Args:
            session_ids: List of session IDs to close. None/[] closes all sessions.
            
        Returns:
            Result message
        """
        session_ids = session_ids or []

        # If empty list -> close all
        if not session_ids:
            count = len(self._session_manager.sessions)
            self._session_manager.close_all_sessions()
            return f"Closed all {count} session(s)"

        # Close each session in list
        closed = []
        not_found = []

        for session_id in session_ids:
            success = self._session_manager.close_session(session_id)
            if success:
                closed.append(session_id)
            else:
                not_found.append(session_id)

        # Build result message
        result = []
        if closed:
            result.append(f"Closed {len(closed)} session(s): {', '.join(closed)}")
        if not_found:
            result.append(
                f"Not found {len(not_found)} session(s): {', '.join(not_found)}"
            )

        return "\n".join(result) if result else "No sessions were closed"

    def get_tools(self) -> List[StructuredTool]:
        """
        Return list of tools for use with LangChain.
        
        Returns:
            List of StructuredTool
        """
        return [
            StructuredTool.from_function(
                func=self._create_terminal_session,
                name="create_terminal_session",
                description=f"Create a new terminal session in directory: {self.working_dir}",
                args_schema=CreateSessionInput,
            ),
            StructuredTool.from_function(
                func=self._execute_terminal_command,
                name="execute_terminal_command",
                description="Execute command in terminal session. Returns output, stderr and status.",
                args_schema=ExecuteCommandInput,
            ),
            StructuredTool.from_function(
                func=self._get_session_output,
                name="get_session_output",
                description="Get output from background process running in session.",
                args_schema=GetSessionOutputInput,
            ),
            StructuredTool.from_function(
                func=self._list_terminal_sessions,
                name="list_terminal_sessions",
                description=f"List all active terminal sessions (working_dir: {self.working_dir}).",
                args_schema=None,  # No input
            ),
            StructuredTool.from_function(
                func=self._close_terminal_sessions,
                name="close_terminal_sessions",
                description="Close one or more terminal sessions. Pass empty list to close all.",
                args_schema=CloseSessionsInput,
            ),
        ]
