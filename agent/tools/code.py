"""Code Execution Toolkit — chạy Python code trong subprocess có resource limits."""

import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import List, Optional

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from agent.utils.sandbox import (
    ExecutionErrorCode,
    ExecutionResult,
    build_safe_env,
)

# ===================== Constants =====================

DEFAULT_TIMEOUT = 30  # giây
MAX_TIMEOUT = 120  # giây — agent không thể yêu cầu vượt quá
MAX_MEMORY_MB = 512  # MB — giới hạn RSS cho process con
MAX_OUTPUT_LENGTH = 50_000  # ký tự — truncate output quá dài
POLL_INTERVAL = 0.5  # giây — tần suất kiểm tra memory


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
    """Thread giám sát memory usage, kill process nếu vượt giới hạn.

    Args:
        process: Subprocess đang chạy.
        max_memory_mb: Giới hạn RSS (MB).
        killed_flag: List 1 phần tử [bool] — set True nếu bị kill vì memory.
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
            # Tính tổng RSS của process + tất cả child processes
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
    """Truncate text nếu quá dài, thêm thông báo."""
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
    """Tạo ExecutionResult, truncate output, trả về JSON string cho ToolMessage."""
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
    """Legacy format — chuyển đổi sang ExecutionResult.

    Giữ lại để không break code đang dùng trực tiếp.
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
    """Toolkit cho phép agent chạy Python code trong subprocess có resource limits.

    Features:
        - Stateless: mỗi lần gọi là process mới, không giữ state
        - Timeout: tự động kill process nếu chạy quá lâu
        - Memory limit: monitor thread kiểm tra RSS, kill nếu vượt giới hạn
        - Path isolation: code chạy trong working_dir, dùng relative path tự nhiên
        - Output truncation: cắt output quá dài để không tràn context window
    """

    def __init__(self, working_dir: str = ".", max_memory_mb: int = MAX_MEMORY_MB):
        self.working_dir = str(Path(working_dir).resolve())
        self.max_memory_mb = max_memory_mb

    def _install_packages(self, packages: List[str]) -> Optional[str]:
        """Cài đặt packages trước khi chạy code.

        Dùng `uv pip install` nếu có uv, fallback sang `pip install`.
        Trả về None nếu thành công, error string nếu thất bại.
        """
        if not packages:
            return None

        # Xác định install command: ưu tiên uv (nhanh hơn pip)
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
                timeout=120,  # install timeout riêng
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
    ) -> str:
        """Thực thi Python code trong subprocess với resource limits.

        Args:
            code: Python source code cần chạy.
            packages: Danh sách packages cần cài trước khi chạy.
            timeout: Thời gian tối đa (giây).

        Returns:
            Formatted string chứa exit code, stdout, stderr.
        """
        # Cài packages nếu có yêu cầu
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

        # Tìm Python executable — ưu tiên cùng interpreter đang chạy
        python_exe = sys.executable

        # Tạo temp file trong working_dir
        tmp_file = None
        try:
            tmp_file = tempfile.NamedTemporaryFile(
                mode="w",
                suffix=".py",
                dir=self.working_dir,
                delete=False,
                encoding="utf-8",
            )
            tmp_file.write(code)
            tmp_file.flush()
            tmp_file.close()

            # Khởi chạy subprocess với filtered env (không leak secrets)
            safe_env = build_safe_env(
                extra_vars={"PYTHONUNBUFFERED": "1"},
            )
            process = subprocess.Popen(
                [python_exe, "-u", tmp_file.name],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                cwd=self.working_dir,
                encoding="utf-8",
                errors="replace",
                env=safe_env,
            )

            # Chạy memory monitor trong background thread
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

            # Kiểm tra nếu bị kill vì memory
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
        """Trả về danh sách tools cho code execution."""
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
