from typing import Any, Dict, List

from langchain_core.tools import StructuredTool

from agent.core.runtime_context import get_current_working_dir
from agent.services.registry import ServiceRegistry

from .manager import TerminalSessionManager
from .schemas import (
    CloseSessionsInput,
    ExecuteCommandInput,
    GetSessionOutputInput,
)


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

    def _resolve_working_dir(self, config=None) -> str:
        """Resolve working dir from tool config, fallback to toolkit default."""
        runtime_working_dir = get_current_working_dir()
        if runtime_working_dir:
            return runtime_working_dir
        configurable = (config or {}).get("configurable", {})
        return configurable.get("working_dir", self.working_dir)

    @property
    def _session_manager(self) -> TerminalSessionManager:
        return ServiceRegistry.get(TerminalSessionManager)

    def _execute_terminal_command(
        self,
        session_id: str,
        command: str,
        timeout: float = 5.0,
        wait_for_output: bool = True,
        config=None,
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
        resolved_working_dir = self._resolve_working_dir(config)
        return self._session_manager.execute_command(
            session_id, command, timeout, wait_for_output, resolved_working_dir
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
                func=self._execute_terminal_command,
                name="bash",
                description=f"Run a shell command in working directory: {self.working_dir}. Session auto-created if not exists. Returns output, stderr and status.",
                args_schema=ExecuteCommandInput,
            ),
            StructuredTool.from_function(
                func=self._get_session_output,
                name="bash_read_output",
                description="Get output from background process running in session.",
                args_schema=GetSessionOutputInput,
            ),
            StructuredTool.from_function(
                func=self._list_terminal_sessions,
                name="bash_list_sessions",
                description="List all active terminal sessions.",
                args_schema=None,  # No input
            ),
            StructuredTool.from_function(
                func=self._close_terminal_sessions,
                name="bash_close",
                description="Close one or more terminal sessions. Pass empty list to close all.",
                args_schema=CloseSessionsInput,
            ),
        ]
