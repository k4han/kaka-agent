"""Sandbox utilities — environment isolation & structured error codes for tool execution."""

import json
import os
import platform
import re
from enum import Enum
from typing import Any, Dict, List, Optional, Set

# ===================== Env Filtering =====================

# Whitelist: chỉ các biến hệ thống cần thiết để subprocess Python chạy được.
# Tất cả biến khác (API keys, tokens, secrets...) bị loại bỏ mặc định.
_WINDOWS_ESSENTIAL = {
    "SYSTEMROOT",
    "SYSTEMDRIVE",
    "COMSPEC",
    "WINDIR",
    "PATHEXT",
    "APPDATA",
    "LOCALAPPDATA",
    "PROGRAMDATA",
    "PROGRAMFILES",
    "PROGRAMFILES(X86)",
    "COMMONPROGRAMFILES",
    "COMMONPROGRAMFILES(X86)",
    "USERPROFILE",
    "NUMBER_OF_PROCESSORS",
    "PROCESSOR_ARCHITECTURE",
    "OS",
}

_UNIX_ESSENTIAL = {
    "USER",
    "LOGNAME",
    "SHELL",
    "DISPLAY",
    "XAUTHORITY",
    "XDG_RUNTIME_DIR",
    "DBUS_SESSION_BUS_ADDRESS",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
}

# Biến chung (cross-platform) luôn được cho phép
_COMMON_ESSENTIAL = {
    "PATH",
    "HOME",
    "TEMP",
    "TMP",
    "TMPDIR",
    "PYTHONPATH",
    "PYTHONUNBUFFERED",
    "PYTHONHASHSEED",
    "VIRTUAL_ENV",
    "CONDA_DEFAULT_ENV",
    "CONDA_PREFIX",
    "UV_CACHE_DIR",
    "PIP_CACHE_DIR",
    "TERM",
    "COLORTERM",
    "COLUMNS",
    "LINES",
    "ENCODING",
    "HOSTNAME",
}

# Pattern chặn tuyệt đối — dù có trong whitelist cũng bị loại
_BLOCKED_PATTERNS: List[re.Pattern] = [
    re.compile(r".*API[_-]?KEY", re.IGNORECASE),
    re.compile(r".*SECRET", re.IGNORECASE),
    re.compile(r".*TOKEN", re.IGNORECASE),
    re.compile(r".*PASSWORD", re.IGNORECASE),
    re.compile(r".*CREDENTIAL", re.IGNORECASE),
    re.compile(r".*PRIVATE[_-]?KEY", re.IGNORECASE),
    re.compile(r".*AUTH", re.IGNORECASE),
    re.compile(r"^AWS_", re.IGNORECASE),
    re.compile(r"^AZURE_", re.IGNORECASE),
    re.compile(r"^GCP_", re.IGNORECASE),
    re.compile(r"^GOOGLE_", re.IGNORECASE),
    re.compile(r"^OPENAI_", re.IGNORECASE),
    re.compile(r"^ANTHROPIC_", re.IGNORECASE),
    re.compile(r"^HF_", re.IGNORECASE),
    re.compile(r"^HUGGING", re.IGNORECASE),
    re.compile(r"^ZAI_", re.IGNORECASE),
    re.compile(r"^OPENROUTER_", re.IGNORECASE),
    re.compile(r"^MEGALLM_", re.IGNORECASE),
    re.compile(r"^GEMINI_", re.IGNORECASE),
    re.compile(r"^MISTRAL_", re.IGNORECASE),
    re.compile(r"^OPENCODE_", re.IGNORECASE),
    re.compile(r"^NVIDIA_", re.IGNORECASE),
]


def _is_blocked(var_name: str) -> bool:
    """Kiểm tra biến có nằm trong danh sách chặn không."""
    return any(pat.search(var_name) for pat in _BLOCKED_PATTERNS)


def build_safe_env(
    extra_allowed: Optional[Set[str]] = None,
    extra_vars: Optional[Dict[str, str]] = None,
) -> Dict[str, str]:
    """Xây dựng environment dict an toàn cho subprocess.

    Chiến lược whitelist:
    1. Bắt đầu từ tập biến essential (platform-specific + common).
    2. Thêm ``extra_allowed`` nếu cần.
    3. Lọc qua blocked patterns → loại bỏ mọi biến sensitive.
    4. Merge ``extra_vars`` cuối cùng (override).

    Args:
        extra_allowed: Tên biến bổ sung được phép lấy từ os.environ.
        extra_vars: Biến inject trực tiếp (ví dụ ``PYTHONUNBUFFERED=1``).

    Returns:
        Dict env vars an toàn, sẵn sàng truyền vào ``subprocess.Popen(env=...)``.
    """
    allowed: Set[str] = set(_COMMON_ESSENTIAL)

    if platform.system() == "Windows":
        allowed |= _WINDOWS_ESSENTIAL
    else:
        allowed |= _UNIX_ESSENTIAL

    if extra_allowed:
        allowed |= extra_allowed

    # Lọc từ os.environ: chỉ giữ biến trong whitelist VÀ không bị blocked
    safe: Dict[str, str] = {}
    for key in allowed:
        val = os.environ.get(key)
        if val is not None and not _is_blocked(key):
            safe[key] = val

    # Merge extra_vars (override), nhưng vẫn check blocked
    if extra_vars:
        for key, val in extra_vars.items():
            if not _is_blocked(key):
                safe[key] = val

    return safe


# ===================== Structured Error Codes =====================


class ExecutionErrorCode(str, Enum):
    """Mã lỗi chuẩn cho code/tool execution.

    Dùng ``str`` mixin để giá trị enum serialize tự nhiên trong JSON.
    """

    # --- Thành công ---
    SUCCESS = "success"

    # --- Lỗi thực thi ---
    EXECUTION_ERROR = "execution_error"
    EXECUTION_TIME_EXCEEDED = "execution_time_exceeded"
    MEMORY_LIMIT_EXCEEDED = "memory_limit_exceeded"

    # --- Lỗi setup ---
    PACKAGE_INSTALL_FAILED = "package_install_failed"

    # --- Lỗi input ---
    INVALID_INPUT = "invalid_input"

    # --- Lỗi hệ thống ---
    INTERNAL_ERROR = "internal_error"


class ExecutionResult:
    """Kết quả thực thi có cấu trúc.

    Giữ cả dạng structured (dict/JSON) lẫn human-readable string.
    Khi ToolMessage.content cần string, gọi ``str(result)`` hoặc ``result.to_json_string()``.
    """

    __slots__ = ("error_code", "exit_code", "stdout", "stderr", "detail")

    def __init__(
        self,
        error_code: ExecutionErrorCode,
        exit_code: Optional[int],
        stdout: str = "",
        stderr: str = "",
        detail: Optional[str] = None,
    ):
        self.error_code = error_code
        self.exit_code = exit_code
        self.stdout = stdout
        self.stderr = stderr
        self.detail = detail

    # ---- Properties ----

    @property
    def success(self) -> bool:
        return self.error_code == ExecutionErrorCode.SUCCESS

    @property
    def retryable(self) -> bool:
        """Gợi ý cho agent: lỗi này có đáng retry không."""
        return self.error_code in {
            ExecutionErrorCode.EXECUTION_TIME_EXCEEDED,
            ExecutionErrorCode.PACKAGE_INSTALL_FAILED,
        }

    # ---- Serialization ----

    def to_dict(self) -> Dict[str, Any]:
        d: Dict[str, Any] = {
            "error_code": self.error_code.value,
            "exit_code": self.exit_code,
        }
        if self.stdout:
            d["stdout"] = self.stdout
        if self.stderr:
            d["stderr"] = self.stderr
        if self.detail:
            d["detail"] = self.detail
        if not self.success:
            d["retryable"] = self.retryable
        return d

    def to_json_string(self) -> str:
        """Serialize thành JSON string — dùng làm ToolMessage.content."""
        return json.dumps(self.to_dict(), ensure_ascii=False)

    def __str__(self) -> str:
        return self.to_json_string()

    def __repr__(self) -> str:
        return (
            f"ExecutionResult(error_code={self.error_code.value!r}, "
            f"exit_code={self.exit_code}, success={self.success})"
        )
