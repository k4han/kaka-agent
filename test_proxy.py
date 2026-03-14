import asyncio
import asyncio.subprocess as aio_subprocess
import os
import sys
from typing import Any

from acp import PROTOCOL_VERSION, Client, connect_to_agent, RequestError
from acp.schema import (
    AgentMessageChunk,
    ClientCapabilities,
    Implementation,
    TextContentBlock,
)

class TestIDEClient(Client):
    
    async def session_update(
        self,
        session_id: str,
        update: Any,
        **kwargs: Any,
    ) -> None:
        print(f"\n[DEBUG] session_update received type: {type(update)}", flush=True)
        if isinstance(update, AgentMessageChunk):
            content = update.content
            if isinstance(content, TextContentBlock):
                print(content.text, end="", flush=True)
            else:
                print(f"[DEBUG] content block is not text: {type(content)}", flush=True)
        else:
            print(f"[DEBUG] raw update: {update}", flush=True)

    # Required Ext implementations
    async def ext_method(self, method: str, params: dict) -> dict:
        raise RequestError.method_not_found(method)

    async def ext_notification(self, method: str, params: dict) -> None:
        raise RequestError.method_not_found(method)

async def main():
    command = ["uv", "run", "python", "agent/interfaces/acp/proxy.py"]
    print("🚀 Khởi động script test giả lập IDE...")
    proc = await asyncio.create_subprocess_exec(
        *command,
        stdin=aio_subprocess.PIPE,
        stdout=aio_subprocess.PIPE,
        stderr=aio_subprocess.PIPE,
    )

    async def read_stderr(stream):
        while True:
            line = await stream.readline()
            if not line:
                break
            print(f"[PROXY STDERR] {line.decode().strip()}", file=sys.stderr)

    asyncio.create_task(read_stderr(proc.stderr))

    if not proc.stdin or not proc.stdout:
        print("Lỗi tạo pipe I/O")
        return 1

    client_impl = TestIDEClient()
    conn = connect_to_agent(client_impl, proc.stdin, proc.stdout)

    print("🔄 Đang gửi InitializeRequest...")
    await conn.initialize(
        protocol_version=PROTOCOL_VERSION,
        client_capabilities=ClientCapabilities(),
        client_info=Implementation(name="test-ide-client", title="Test IDE", version="1.0.0"),
    )
    print("✅ Đã kết nối!")

    print("🔄 Đang tạo Session mới...")
    session = await conn.new_session(mcp_servers=[], cwd=os.getcwd())
    print(f"✅ Session ID: {session.session_id}")

    prompt_text = "Chào bạn, hãy kể một câu chuyện ngắn bằng code Python nhé!"
    print(f"\n👤 Gửi Prompt: '{prompt_text}'\n🤖 Trả lời:")
    
    from acp import text_block
    try:
        await conn.prompt(
            session_id=session.session_id,
            prompt=[text_block(prompt_text)],
        )
    except Exception as e:
        print(f"\n❌ Lỗi gọi prompt: {e}")

    print("\n✅ Task hoàn tất.")
    proc.terminate()
    try:
        await proc.wait()
    except BaseException:
        pass

if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    asyncio.run(main())
