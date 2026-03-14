# Giới thiệu về Agent Client Protocol (ACP)

Agent Client Protocol (ACP) là một tiêu chuẩn hóa giao tiếp giữa các trình soạn thảo mã nguồn/IDE và các coding agent. Giao thức này phù hợp cho cả kịch bản chạy local và remote.

## Tại sao cần ACP?

Trước đây, các coding agent và trình soạn thảo thường bị ràng buộc chặt chẽ với nhau (tightly coupled), gây ra một số vấn đề:
*   **Chi phí tích hợp lớn**: Mỗi cặp trình soạn thảo - agent mới đều yêu cầu công việc tùy chỉnh riêng.
*   **Khả năng tương thích hạn chế**: Agent chỉ hoạt động với một số trình soạn thảo nhất định.
*   **Phụ thuộc vào nhà cung cấp (Lock-in)**: Việc chọn một agent thường đồng nghĩa với việc chấp nhận giao diện có sẵn của họ.

ACP giải quyết vấn đề này bằng cách cung cấp một giao thức chuẩn, tương tự như cách **Language Server Protocol (LSP)** chuẩn hóa việc tích hợp server ngôn ngữ.

## Cách thức hoạt động

ACP giả định rằng người dùng chủ yếu làm việc trong trình soạn thảo và muốn sử dụng các agent để hỗ trợ các nhiệm vụ cụ thể.

*   **Local agents**: Chạy như một tiến trình con của trình soạn thảo, giao tiếp qua JSON-RPC qua stdio.
*   **Remote agents**: Có thể được lưu trữ trên đám mây hoặc hạ tầng riêng, giao tiếp qua HTTP hoặc WebSocket (Hiện đang trong quá trình hoàn thiện).

## Đặc điểm kỹ thuật

*   Tái sử dụng các biểu diễn JSON từ MCP (Model Context Protocol).
*   Bao gồm các kiểu dữ liệu tùy chỉnh cho các yếu tố UX lập trình agent, như hiển thị diff.
*   Định dạng văn bản mặc định là **Markdown**, cho phép định dạng phong phú mà không cần trình soạn thảo hỗ trợ HTML.

---
*Nguồn: [agentclientprotocol.com](https://agentclientprotocol.com/get-started/introduction.md)*
