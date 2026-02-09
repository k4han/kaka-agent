"""Tests cho CodeExecutionToolkit."""

import json
import os
import sys
import textwrap

import pytest

# Thêm project root vào path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agent.tools.code import (
    MAX_OUTPUT_LENGTH,
    CodeExecutionToolkit,
    _build_result,
    _format_result,
    _truncate,
)
from agent.utils.sandbox import (
    ExecutionErrorCode,
    ExecutionResult,
    _is_blocked,
    build_safe_env,
)


def _parse(result: str) -> dict:
    """Parse JSON result string thành dict."""
    return json.loads(result)


@pytest.fixture
def toolkit(tmp_path):
    """Tạo CodeExecutionToolkit với working_dir là tmp folder."""
    return CodeExecutionToolkit(working_dir=str(tmp_path), max_memory_mb=128)


@pytest.fixture
def working_dir(tmp_path):
    return str(tmp_path)


class TestHelpers:
    """Test các helper functions."""

    def test_truncate_short(self):
        assert _truncate("hello", 100) == "hello"

    def test_truncate_long(self):
        text = "a" * 200
        result = _truncate(text, 100)
        assert len(result) < 250  # 100 + thông báo
        assert "TRUNCATED" in result
        assert "200 chars total" in result

    def test_build_result_success(self):
        result = _build_result(ExecutionErrorCode.SUCCESS, 0, "hello world", "")
        parsed = _parse(result)
        assert parsed["error_code"] == "success"
        assert parsed["exit_code"] == 0
        assert parsed["stdout"] == "hello world"
        assert "retryable" not in parsed  # không có cho success

    def test_build_result_no_output(self):
        result = _build_result(ExecutionErrorCode.SUCCESS, 0, "", "")
        parsed = _parse(result)
        assert parsed["error_code"] == "success"
        assert "stdout" not in parsed
        assert "stderr" not in parsed

    def test_build_result_with_stderr(self):
        result = _build_result(ExecutionErrorCode.EXECUTION_ERROR, 1, "", "error msg")
        parsed = _parse(result)
        assert parsed["exit_code"] == 1
        assert parsed["stderr"] == "error msg"
        assert parsed["error_code"] == "execution_error"

    def test_build_result_timeout(self):
        result = _build_result(
            ExecutionErrorCode.EXECUTION_TIME_EXCEEDED, -1, "", "", "killed after 5s"
        )
        parsed = _parse(result)
        assert parsed["error_code"] == "execution_time_exceeded"
        assert parsed["retryable"] is True
        assert parsed["detail"] == "killed after 5s"

    def test_build_result_memory(self):
        result = _build_result(
            ExecutionErrorCode.MEMORY_LIMIT_EXCEEDED, -1, "", "", "limit 512MB"
        )
        parsed = _parse(result)
        assert parsed["error_code"] == "memory_limit_exceeded"
        assert parsed["retryable"] is False

    def test_format_result_backward_compat(self):
        """_format_result legacy API vẫn trả JSON hợp lệ."""
        result = _format_result(0, "hello world", "")
        parsed = _parse(result)
        assert parsed["error_code"] == "success"
        assert "hello world" in parsed.get("stdout", "")


class TestPythonExecute:
    """Test thực thi Python code."""

    def test_simple_print(self, toolkit):
        result = toolkit._execute_python('print("hello from python")')
        parsed = _parse(result)
        assert parsed["error_code"] == "success"
        assert parsed["exit_code"] == 0
        assert "hello from python" in parsed["stdout"]

    def test_multiline_code(self, toolkit):
        code = textwrap.dedent("""\
            x = 10
            y = 20
            print(f"sum = {x + y}")
        """)
        result = toolkit._execute_python(code)
        parsed = _parse(result)
        assert parsed["error_code"] == "success"
        assert "sum = 30" in parsed["stdout"]

    def test_import_works(self, toolkit):
        code = textwrap.dedent("""\
            import json
            data = {"key": "value"}
            print(json.dumps(data))
        """)
        result = toolkit._execute_python(code)
        parsed = _parse(result)
        assert '"key": "value"' in parsed.get("stdout", "")

    def test_syntax_error(self, toolkit):
        result = toolkit._execute_python("def foo(:\n    pass")
        parsed = _parse(result)
        assert parsed["exit_code"] != 0
        assert "SyntaxError" in parsed.get("stderr", "")

    def test_runtime_error(self, toolkit):
        result = toolkit._execute_python("1 / 0")
        parsed = _parse(result)
        assert "ZeroDivisionError" in parsed.get("stderr", "")
        assert parsed["exit_code"] == 1
        assert parsed["error_code"] == "execution_error"

    def test_timeout_enforced(self, toolkit):
        """Code chạy quá timeout bị kill."""
        code = textwrap.dedent("""\
            import time
            time.sleep(60)
            print("should not reach here")
        """)
        result = toolkit._execute_python(code, timeout=2)
        parsed = _parse(result)
        assert parsed["error_code"] == "execution_time_exceeded"
        assert parsed["retryable"] is True
        assert "should not reach here" not in result

    def test_timeout_clamped_to_max(self, toolkit):
        """Timeout không thể vượt MAX_TIMEOUT."""
        # Hàm nên clamp timeout — không crash
        # Chỉ verify nó không raise exception
        result = toolkit._execute_python('print("ok")', timeout=999)
        assert "ok" in result

    def test_read_file_in_working_dir(self, toolkit, working_dir):
        """Code có thể đọc file trong working_dir bằng relative path."""
        # Tạo file test
        test_file = os.path.join(working_dir, "test_data.txt")
        with open(test_file, "w") as f:
            f.write("hello from file")

        code = textwrap.dedent("""\
            with open("test_data.txt") as f:
                print(f.read())
        """)
        result = toolkit._execute_python(code)
        assert "hello from file" in result

    def test_write_file_in_working_dir(self, toolkit, working_dir):
        """Code có thể tạo file trong working_dir."""
        code = textwrap.dedent("""\
            with open("output.txt", "w") as f:
                f.write("created by code execution")
            print("file written")
        """)
        result = toolkit._execute_python(code)
        assert "file written" in result

        # Verify file được tạo
        output_file = os.path.join(working_dir, "output.txt")
        assert os.path.exists(output_file)
        with open(output_file) as f:
            assert f.read() == "created by code execution"

    def test_stderr_captured(self, toolkit):
        """stderr được capture và trả về."""
        code = textwrap.dedent("""\
            import sys
            print("stdout line", file=sys.stdout)
            print("stderr line", file=sys.stderr)
        """)
        result = toolkit._execute_python(code)
        assert "stdout line" in result
        assert "stderr line" in result

    def test_temp_file_cleaned_up(self, toolkit, working_dir):
        """Temp file được xóa sau khi chạy."""
        toolkit._execute_python('print("cleanup test")')

        # Không có file .py temp nào còn lại
        py_files = [f for f in os.listdir(working_dir) if f.endswith(".py")]
        assert len(py_files) == 0, f"Temp files not cleaned up: {py_files}"

    def test_output_truncation(self, toolkit):
        """Output quá dài bị truncate."""
        code = f'print("x" * {MAX_OUTPUT_LENGTH + 10000})'
        result = toolkit._execute_python(code)
        assert "TRUNCATED" in result

    def test_memory_limit(self, toolkit):
        """Code dùng quá nhiều memory bị kill.

        Toolkit fixture dùng max_memory_mb=128, nên allocate memory dần
        sẽ vượt giới hạn và bị kill bởi monitor thread.
        """
        code = textwrap.dedent("""\
            import time
            # Allocate memory gradually so monitor thread can detect it
            chunks = []
            for i in range(20):
                chunks.append(bytearray(32 * 1024 * 1024))  # 32MB per chunk
                time.sleep(0.3)  # Give monitor time to check
            print("should not reach here")
        """)
        result = toolkit._execute_python(code, timeout=30)
        parsed = _parse(result)
        # Có thể bị kill vì memory hoặc MemoryError từ OS
        assert (
            parsed["error_code"] == "memory_limit_exceeded"
            or "MemoryError" in result
            or parsed["exit_code"] == -1
            or "killed" in result.lower()
            or "should not reach here" not in result
        )


class TestToolkitInterface:
    """Test toolkit interface — get_tools()."""

    def test_get_tools_returns_list(self, toolkit):
        tools = toolkit.get_tools()
        assert isinstance(tools, list)
        assert len(tools) == 1

    def test_tool_name(self, toolkit):
        tools = toolkit.get_tools()
        assert tools[0].name == "python_execute"

    def test_tool_has_description(self, toolkit):
        tools = toolkit.get_tools()
        assert len(tools[0].description) > 0

    def test_tool_invokable(self, toolkit):
        """Tool có thể được invoke qua LangChain interface."""
        tools = toolkit.get_tools()
        result = tools[0].invoke({"code": 'print("invoked")', "timeout": 10})
        assert "invoked" in result


class TestPackageInstall:
    """Test tính năng tự động cài packages."""

    def test_install_and_use_package(self, toolkit):
        """Install package rồi dùng ngay trong code."""
        result = toolkit._execute_python(
            code='import cowsay; print(cowsay.char_names)',
            packages=["cowsay"],
            timeout=30,
        )
        parsed = _parse(result)
        assert parsed["error_code"] == "success"
        assert parsed["exit_code"] == 0

    def test_already_installed_package_fast(self, toolkit):
        """Package đã cài sẵn (stdlib) thì nhanh, không lỗi."""
        result = toolkit._execute_python(
            code='import json; print(json.dumps({"ok": True}))',
            packages=[],  # no packages needed
            timeout=10,
        )
        parsed = _parse(result)
        assert parsed["error_code"] == "success"
        assert "ok" in result

    def test_invalid_package_name(self, toolkit):
        """Package không tồn tại → trả thông báo lỗi rõ ràng."""
        result = toolkit._execute_python(
            code='print("should not run")',
            packages=["this-package-does-not-exist-xyz-999"],
            timeout=30,
        )
        parsed = _parse(result)
        assert parsed["error_code"] == "package_install_failed" or "should not run" not in result

    def test_empty_packages_list(self, toolkit):
        """packages=[] thì bỏ qua install, chạy code bình thường."""
        result = toolkit._execute_python(
            code='print("no packages needed")',
            packages=[],
        )
        parsed = _parse(result)
        assert "no packages needed" in parsed.get("stdout", "")
        assert parsed["error_code"] == "success"

    def test_install_method_returns_none_on_success(self, toolkit):
        """_install_packages trả về None khi thành công."""
        # json là stdlib, pip install sẽ skip nhưng không lỗi
        result = toolkit._install_packages([])
        assert result is None

    def test_install_method_returns_error_on_bad_package(self, toolkit):
        """_install_packages trả về error string khi package không tồn tại."""
        result = toolkit._install_packages(["this-package-does-not-exist-xyz-999"])
        assert result is not None
        assert "Failed" in result or "error" in result.lower()


class TestSandboxEnvFiltering:
    """Test env var filtering — đảm bảo secrets không bị leak ra subprocess."""

    def test_blocked_patterns(self):
        """Các pattern API key / token bị chặn."""
        assert _is_blocked("ZAI_API_KEY")
        assert _is_blocked("OPENROUTER_API_KEY")
        assert _is_blocked("MY_SECRET")
        assert _is_blocked("HF_TOKEN")
        assert _is_blocked("DB_PASSWORD")
        assert _is_blocked("AWS_ACCESS_KEY_ID")
        assert _is_blocked("GOOGLE_APPLICATION_CREDENTIALS")

    def test_allowed_vars(self):
        """Biến hệ thống bình thường không bị chặn."""
        assert not _is_blocked("PATH")
        assert not _is_blocked("HOME")
        assert not _is_blocked("TEMP")
        assert not _is_blocked("PYTHONPATH")
        assert not _is_blocked("VIRTUAL_ENV")

    def test_build_safe_env_excludes_secrets(self):
        """build_safe_env loại bỏ secrets dù có trong os.environ."""
        # Inject fake secrets vào environ tạm thời
        os.environ["TEST_FAKE_API_KEY"] = "should-not-appear"
        os.environ["TEST_FAKE_SECRET"] = "should-not-appear"
        try:
            safe = build_safe_env()
            assert "TEST_FAKE_API_KEY" not in safe
            assert "TEST_FAKE_SECRET" not in safe
        finally:
            del os.environ["TEST_FAKE_API_KEY"]
            del os.environ["TEST_FAKE_SECRET"]

    def test_build_safe_env_includes_path(self):
        """PATH luôn được giữ lại."""
        safe = build_safe_env()
        assert "PATH" in safe

    def test_build_safe_env_extra_vars(self):
        """extra_vars được inject vào safe env."""
        safe = build_safe_env(extra_vars={"MY_CUSTOM": "value"})
        assert safe["MY_CUSTOM"] == "value"

    def test_build_safe_env_extra_vars_blocked(self):
        """extra_vars cũng bị chặn nếu match blocked pattern."""
        safe = build_safe_env(extra_vars={"MY_API_KEY": "leaked"})
        assert "MY_API_KEY" not in safe

    def test_env_not_leaked_in_subprocess(self, toolkit):
        """Code thực thi KHÔNG thể đọc API keys từ env."""
        os.environ["TEST_LEAKED_API_KEY"] = "super-secret-key-12345"
        try:
            code = textwrap.dedent("""\
                import os
                val = os.environ.get("TEST_LEAKED_API_KEY", "NOT_FOUND")
                print(f"result={val}")
            """)
            result = toolkit._execute_python(code)
            assert "super-secret-key-12345" not in result
            assert "NOT_FOUND" in result
        finally:
            del os.environ["TEST_LEAKED_API_KEY"]


class TestExecutionResult:
    """Test ExecutionResult structured output."""

    def test_success_result(self):
        r = ExecutionResult(ExecutionErrorCode.SUCCESS, 0, "output")
        assert r.success is True
        assert r.retryable is False
        d = r.to_dict()
        assert d["error_code"] == "success"
        assert "retryable" not in d

    def test_timeout_result(self):
        r = ExecutionResult(
            ExecutionErrorCode.EXECUTION_TIME_EXCEEDED, -1, detail="killed"
        )
        assert r.success is False
        assert r.retryable is True
        d = r.to_dict()
        assert d["retryable"] is True
        assert d["error_code"] == "execution_time_exceeded"

    def test_json_roundtrip(self):
        r = ExecutionResult(ExecutionErrorCode.EXECUTION_ERROR, 1, stderr="boom")
        s = r.to_json_string()
        d = json.loads(s)
        assert d["error_code"] == "execution_error"
        assert d["stderr"] == "boom"
        assert d["exit_code"] == 1

    def test_str_is_json(self):
        r = ExecutionResult(ExecutionErrorCode.SUCCESS, 0, "hi")
        assert json.loads(str(r))["stdout"] == "hi"
