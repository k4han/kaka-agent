"""Code Execution Toolkit — Runs Python code in subprocess with resource limits."""

import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import List, Optional

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from agent.utils.runtime_context import get_current_working_dir
from agent.utils.sandbox import (
    ExecutionErrorCode,
    ExecutionResult,
    build_safe_env,
)
from agent.utils.runtime_context import get_current_working_dir

# ===================== Constants =====================

DEFAULT_TIMEOUT = 30  # seconds
MAX_TIMEOUT = 120  # seconds — agent cannot request more than this
MAX_MEMORY_MB = 512  # MB — RSS limit for child process
MAX_OUTPUT_LENGTH = 50_000  # characters — truncate too long output
POLL_INTERVAL = 0.5  # seconds — memory check frequency


# ===================== Pydantic Input Schema =====================


class PythonExecuteInput(BaseModel):
    code: str = Field(
        description=(
            "Python code to execute. The code runs in a subprocess with "
            "cwd set to the working directory, so relative paths work naturally. "
            "The code is written to a temp .py file and executed, so multiline "
            "code, imports, and file I/O all work as expected."
        )
    )
    packages: List[str] = Field(
        default=[],
        description=(
            "List of pip packages to install before running the code. "
            "Only specify packages that are NOT in the Python standard library. "
            "Supports version specifiers, e.g. ['pandas>=2.0', 'numpy', 'requests']. "
            "Already-installed packages are skipped automatically (fast no-op)."
        ),
    )
    timeout: int = Field(
        default=DEFAULT_TIMEOUT,
        description=(
            f"Maximum execution time in seconds (default: {DEFAULT_TIMEOUT}, "
            f"max: {MAX_TIMEOUT}). Process is killed if exceeded."
        ),
    )


# ===================== Memory Monitor =====================


def _monitor_memory(process: subprocess.Popen, max_memory_mb: int, killed_flag: list):
    """Thread to monitor memory usage, kill process if limit exceeded.

    Args:
        process: Running subprocess.
        max_memory_mb: RSS limit (MB).
        killed_flag: List with 1 element [bool] — set True if killed due to memory.
    """
    try:
        import psutil
    except ImportError:
        return

    try:
        ps_process = psutil.Process(process.pid)
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return

    while process.poll() is None:
        try:
            # Calculate total RSS of process + all child processes
            mem_mb = ps_process.memory_info().rss / (1024 * 1024)
            for child in ps_process.children(recursive=True):
                try:
                    mem_mb += child.memory_info().rss / (1024 * 1024)
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass

            if mem_mb > max_memory_mb:
                killed_flag[0] = True
                # Kill process tree
                for child in ps_process.children(recursive=True):
                    try:
                        child.kill()
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        pass
                ps_process.kill()
                return
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return

        threading.Event().wait(POLL_INTERVAL)


# ===================== Helper =====================


def _truncate(text: str, max_length: int = MAX_OUTPUT_LENGTH) -> str:
    """Truncate text if too long, add message."""
    if len(text) > max_length:
        return text[:max_length] + f"\n\n... [OUTPUT TRUNCATED — {len(text)} chars total, showing first {max_length}]"
    return text


def _build_result(
    error_code: ExecutionErrorCode,
    exit_code: Optional[int],
    stdout: str = "",
    stderr: str = "",
    detail: Optional[str] = None,
) -> str:
    """Create ExecutionResult, truncate output, return JSON string for ToolMessage."""
    return ExecutionResult(
        error_code=error_code,
        exit_code=exit_code,
        stdout=_truncate(stdout.strip()),
        stderr=_truncate(stderr.strip()),
        detail=detail,
    ).to_json_string()


# Backward-compatible alias
def _format_result(
    exit_code: Optional[int],
    stdout: str,
    stderr: str,
    status: str = "completed",
) -> str:
    """Legacy format — convert to ExecutionResult.

    Kept to not break code using it directly.
    """
    _STATUS_MAP = {
        "completed": ExecutionErrorCode.SUCCESS,
        "ERROR": ExecutionErrorCode.EXECUTION_ERROR,
        "PACKAGE INSTALL FAILED": ExecutionErrorCode.PACKAGE_INSTALL_FAILED,
    }
    # Matching dynamic status strings
    if "TIMEOUT" in status:
        code = ExecutionErrorCode.EXECUTION_TIME_EXCEEDED
    elif "MEMORY EXCEEDED" in status:
        code = ExecutionErrorCode.MEMORY_LIMIT_EXCEEDED
    else:
        code = _STATUS_MAP.get(status, ExecutionErrorCode.EXECUTION_ERROR)

    return _build_result(
        error_code=code,
        exit_code=exit_code,
        stdout=stdout,
        stderr=stderr,
        detail=status if code != ExecutionErrorCode.SUCCESS else None,
    )


# ===================== Toolkit =====================


class CodeExecutionToolkit:
    """Toolkit that allows agent to run Python code in subprocess with resource limits.

    Features:
        - Stateless: each call is a new process, no state kept
        - Timeout: automatically kill process if running too long
        - Memory limit: monitor thread checks RSS, kill if exceeded
        - Path isolation: code runs in working_dir, using relative paths naturally
        - Output truncation: cut too long output to not overflow context window
    """

    def __init__(self, working_dir: str = ".", max_memory_mb: int = MAX_MEMORY_MB):
        self.working_dir = str(Path(working_dir).resolve())
        self.max_memory_mb = max_memory_mb

    def _resolve_working_dir(self, config: Optional[RunnableConfig]) -> str:
        """Resolve working dir from tool config, fallback to toolkit default."""
        runtime_working_dir = get_current_working_dir()
        if runtime_working_dir:
            return str(Path(runtime_working_dir).resolve())
        configurable = (config or {}).get("configurable", {})
        configured_dir = configurable.get("working_dir")
        return str(Path(configured_dir).resolve()) if configured_dir else self.working_dir

    def _install_packages(self, packages: List[str]) -> Optional[str]:
        """Install packages before running code.

        Uses `uv pip install` if uv available, falls back to `pip install`.
        Returns None if successful, error string if failed.
        """
        if not packages:
            return None

        # Determine install command: prefer uv (faster than pip)
        uv_path = shutil.which("uv")
        if uv_path:
            cmd = [uv_path, "pip", "install", "--quiet", "--python", sys.executable, *packages]
        else:
            cmd = [sys.executable, "-m", "pip", "install", "--quiet", *packages]

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=120,  # install timeout separately
                encoding="utf-8",
                errors="replace",
            )
            if result.returncode != 0:
                return (
                    f"Failed to install packages {packages}.\n"
                    f"Command: {' '.join(cmd)}\n"
                    f"stderr: {result.stderr.strip()}"
                )
            return None
        except subprocess.TimeoutExpired:
            return f"Package installation timed out (120s) for: {packages}"
        except Exception as e:
            return f"Package installation error: {e}"

    def _execute_python(
        self,
        code: str,
        packages: List[str] = None,
        timeout: int = DEFAULT_TIMEOUT,
        config: Optional[RunnableConfig] = None,
    ) -> str:
        """Execute Python code in subprocess with resource limits.

        Args:
            code: Python source code to run.
            packages: List of packages to install before running.
            timeout: Maximum time (seconds).

        Returns:
            Formatted string containing exit code, stdout, stderr.
        """
        resolved_working_dir = self._resolve_working_dir(config)

        # Install packages if requested
        if packages:
            install_error = self._install_packages(packages)
            if install_error:
                return _build_result(
                    error_code=ExecutionErrorCode.PACKAGE_INSTALL_FAILED,
                    exit_code=-1,
                    stderr=install_error,
                    detail=f"Failed to install: {packages}",
                )

        # Clamp timeout
        timeout = max(1, min(timeout, MAX_TIMEOUT))

        # Find Python executable — prefer same interpreter running
        python_exe = sys.executable

        # Create temp file in working_dir
        tmp_file = None
        try:
            tmp_file = tempfile.NamedTemporaryFile(
                mode="w",
                suffix=".py",
                dir=resolved_working_dir,
                delete=False,
                encoding="utf-8",
            )
            tmp_file.write(code)
            tmp_file.flush()
            tmp_file.close()

            # Start subprocess with filtered env (no secrets leak)
            safe_env = build_safe_env(
                extra_vars={"PYTHONUNBUFFERED": "1"},
            )
            process = subprocess.Popen(
                [python_exe, "-u", tmp_file.name],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                cwd=resolved_working_dir,
                encoding="utf-8",
                errors="replace",
                env=safe_env,
            )

            # Run memory monitor in background thread
            memory_killed = [False]
            monitor_thread = threading.Thread(
                target=_monitor_memory,
                args=(process, self.max_memory_mb, memory_killed),
                daemon=True,
            )
            monitor_thread.start()

            try:
                stdout, stderr = process.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                process.kill()
                stdout, stderr = process.communicate(timeout=5)
                return _build_result(
                    error_code=ExecutionErrorCode.EXECUTION_TIME_EXCEEDED,
                    exit_code=-1,
                    stdout=stdout or "",
                    stderr=stderr or "",
                    detail=f"Process killed after {timeout}s",
                )

            # Check if killed due to memory
            if memory_killed[0]:
                return _build_result(
                    error_code=ExecutionErrorCode.MEMORY_LIMIT_EXCEEDED,
                    exit_code=-1,
                    stdout=stdout or "",
                    stderr=stderr or "",
                    detail=f"Process killed (limit: {self.max_memory_mb}MB)",
                )

            return _build_result(
                error_code=(
                    ExecutionErrorCode.SUCCESS
                    if process.returncode == 0
                    else ExecutionErrorCode.EXECUTION_ERROR
                ),
                exit_code=process.returncode,
                stdout=stdout or "",
                stderr=stderr or "",
            )

        except Exception as e:
            return _build_result(
                error_code=ExecutionErrorCode.INTERNAL_ERROR,
                exit_code=-1,
                stderr=str(e),
            )
        finally:
            # Cleanup temp file
            if tmp_file and os.path.exists(tmp_file.name):
                try:
                    os.unlink(tmp_file.name)
                except OSError:
                    pass

    def get_tools(self) -> list:
        """Return list of tools for code execution."""
        python_execute = StructuredTool.from_function(
            func=self._execute_python,
            name="python_execute",
            description=(
                "Execute Python code in a sandboxed subprocess and return the output. "
                "The code runs with cwd set to the project working directory, so "
                "relative file paths work naturally (e.g., open('data.csv')). "
                "Each execution is stateless — variables and imports are NOT preserved "
                "between calls. Use this for:\n"
                "- Running scripts, data processing, calculations\n"
                "- Testing code snippets before writing to files\n"
                "- Executing code that needs to read/write files in the project\n"
                "- Running analysis or transformation scripts\n\n"
                "If the code needs third-party packages (e.g., pandas, numpy, requests), "
                "specify them in the 'packages' parameter — they will be auto-installed "
                "before execution. Already-installed packages are skipped (fast no-op).\n\n"
                f"Limits: timeout (default {DEFAULT_TIMEOUT}s, max {MAX_TIMEOUT}s), "
                f"memory ({MAX_MEMORY_MB}MB)."
            ),
            args_schema=PythonExecuteInput,
        )
        return [python_execute]
