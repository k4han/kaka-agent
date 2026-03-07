"""Sandbox utilities — environment isolation & structured error codes for tool execution."""

import json
import os
import platform
import re
from enum import Enum
from typing import Any, Dict, List, Optional, Set

# ===================== Env Filtering =====================

# Whitelist: only essential system variables needed for Python subprocess.
# All other variables (API keys, tokens, secrets...) are removed by default.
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

# Common variables (cross-platform) always allowed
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

# Absolute block patterns — blocked even if in whitelist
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
    """Check if variable is in block list."""
    return any(pat.search(var_name) for pat in _BLOCKED_PATTERNS)


def build_safe_env(
    extra_allowed: Optional[Set[str]] = None,
    extra_vars: Optional[Dict[str, str]] = None,
) -> Dict[str, str]:
    """Build safe environment dict for subprocess.

    Whitelist strategy:
    1. Start from essential variables set (platform-specific + common).
    2. Add ``extra_allowed`` if needed.
    3. Filter through blocked patterns → remove all sensitive variables.
    4. Merge ``extra_vars`` last (override).

    Args:
        extra_allowed: Additional variable names allowed from os.environ.
        extra_vars: Variables to inject directly (e.g., ``PYTHONUNBUFFERED=1``).

    Returns:
        Safe env dict, ready to pass to ``subprocess.Popen(env=...)``.
    """
    allowed: Set[str] = set(_COMMON_ESSENTIAL)

    if platform.system() == "Windows":
        allowed |= _WINDOWS_ESSENTIAL
    else:
        allowed |= _UNIX_ESSENTIAL

    if extra_allowed:
        allowed |= extra_allowed

    # Filter from os.environ: only keep variables in whitelist AND not blocked
    safe: Dict[str, str] = {}
    for key in allowed:
        val = os.environ.get(key)
        if val is not None and not _is_blocked(key):
            safe[key] = val

    # Merge extra_vars (override), but still check blocked
    if extra_vars:
        for key, val in extra_vars.items():
            if not _is_blocked(key):
                safe[key] = val

    return safe


# ===================== Structured Error Codes =====================


class ExecutionErrorCode(str, Enum):
    """Standard error codes for code/tool execution.

    Uses ``str`` mixin so enum value serializes naturally in JSON.
    """

    # --- Success ---
    SUCCESS = "success"

    # --- Execution errors ---
    EXECUTION_ERROR = "execution_error"
    EXECUTION_TIME_EXCEEDED = "execution_time_exceeded"
    MEMORY_LIMIT_EXCEEDED = "memory_limit_exceeded"

    # --- Setup errors ---
    PACKAGE_INSTALL_FAILED = "package_install_failed"

    # --- Input errors ---
    INVALID_INPUT = "invalid_input"

    # --- System errors ---
    INTERNAL_ERROR = "internal_error"


class ExecutionResult:
    """Structured execution result.

    Keeps both structured (dict/JSON) and human-readable string.
    When ToolMessage.content needs string, call ``str(result)`` or ``result.to_json_string()``.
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
        """Serialize to JSON string — used as ToolMessage.content."""
        return json.dumps(self.to_dict(), ensure_ascii=False)

    def __str__(self) -> str:
        return self.to_json_string()

    def __repr__(self) -> str:
        return (
            f"ExecutionResult(error_code={self.error_code.value!r}, "
            f"exit_code={self.exit_code}, success={self.success})"
        )
