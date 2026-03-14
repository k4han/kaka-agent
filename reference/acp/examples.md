# Các ví dụ thực tế về ACP Python SDK

Dưới đây là tóm tắt các mẫu code ví dụ quan trọng từ kho lưu trữ ACP Python SDK để giúp bạn bắt đầu nhanh chóng.

## 1. Echo Agent (Agent cơ bản nhất)

Ví dụ này minh họa cách tạo một agent đơn giản nhất chỉ phản hồi lại nội dung người dùng gửi.

```python
import asyncio
from acp import Agent, run_agent
from acp.schema import TextContentBlock

class EchoAgent(Agent):
    async def prompt(self, message: str, **kwargs):
        # Đơn giản là trả về nội dung người dùng đã gửi
        return message

if __name__ == "__main__":
    run_agent(EchoAgent())
```

## 2. Agent đầy đủ chức năng (Session & Capabilities)

Minh họa cách quản lý vòng đời phiên làm việc và khai báo các khả năng của agent.

*   **Initialize**: Khai báo phiên bản ACP và các tính năng (capabilities).
*   **Session Management**: Sử dụng `new_session` hoặc `load_session` để quản lý các MCP server đi kèm.
*   **Content Types**: Xử lý nhiều loại nội dung như `TextContentBlock`, hình ảnh hoặc tài nguyên.
*   **Stream Updates**: Sử dụng `session_update` để gửi thông tin trạng thái cho client trong khi đang xử lý (ví dụ: "Đang tìm kiếm file...").

## 3. ACP Client (Tương tác với Agent)

Cách một ứng dụng client kết nối và gửi yêu cầu đến Agent qua giao diện stdio.

```python
from acp import connect_to_agent
from acp.interfaces import Client

# Khởi tạo kết nối đến một agent đang chạy
async with connect_to_agent("python my_agent.py") as connection:
    # Gửi tin nhắn và nhận phản hồi
    response = await connection.prompt("Hello Agent!")
    print(f"Phản hồi từ Agent: {response}")
```

## Các tính năng nâng cao

*   **Xác thực (Authentication)**: Triển khai phương thức `authenticate` để kiểm tra thông tin đăng nhập hoặc token.
*   **Quản lý tài nguyên (Resources)**: Định nghĩa và truy cập các tài nguyên hệ thống thông qua giao thức chuẩn hóa.

---
*Nguồn: [ACP Python SDK Examples on GitHub](https://github.com/agentclientprotocol/python-sdk/tree/main/examples)*
