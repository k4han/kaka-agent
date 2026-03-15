from pathlib import Path

from agent.core.runtime_context import (
    reset_current_working_dir,
    set_current_working_dir,
)
from agent.tools.code import CodeExecutionToolkit
from agent.tools.file_ops import FileToolkit


def test_file_toolkit_prefers_runtime_working_dir(tmp_path):
    init_dir = tmp_path / "init"
    runtime_dir = tmp_path / "runtime"
    init_dir.mkdir()
    runtime_dir.mkdir()

    (init_dir / "value.txt").write_text("from-init", encoding="utf-8")
    (runtime_dir / "value.txt").write_text("from-runtime", encoding="utf-8")

    toolkit = FileToolkit(working_dir=str(init_dir))

    default_result = toolkit._read(file_path="value.txt")
    assert "from-init" in default_result

    token = set_current_working_dir(str(runtime_dir))
    try:
        runtime_result = toolkit._read(file_path="value.txt")
        assert "from-runtime" in runtime_result
    finally:
        reset_current_working_dir(token)


def test_code_toolkit_prefers_runtime_working_dir(tmp_path):
    init_dir = tmp_path / "init"
    runtime_dir = tmp_path / "runtime"
    init_dir.mkdir()
    runtime_dir.mkdir()

    toolkit = CodeExecutionToolkit(working_dir=str(init_dir))

    token = set_current_working_dir(str(runtime_dir))
    try:
        resolved = toolkit._resolve_working_dir(config=None)
    finally:
        reset_current_working_dir(token)

    assert Path(resolved) == runtime_dir.resolve()
