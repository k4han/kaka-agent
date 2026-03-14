# Các Module thực nghiệm (Contrib) trong ACP Python SDK

Thư mục `acp.contrib` chứa các module thực nghiệm cung cấp các tính năng bổ sung cho việc phát triển agent.

## Các module chính

### 1. Quản lý trạng thái phiên làm việc (Session Management)
*   **`acp.contrib.session_state`**: Cung cấp `SessionAccumulator` để quản lý và tích lũy trạng thái trong suốt một phiên làm việc của agent.

### 2. Theo dõi công cụ và Quyền hạn (Tooling & Permissions)
*   **`acp.contrib.tool_calls`**: Cung cấp `ToolCallTracker` để theo dõi quá trình thực thi các công cụ.
*   **`acp.contrib.permissions`**: Cung cấp `PermissionBroker` để quản lý việc cấp quyền cho agent thực hiện các hành động (như đọc/ghi file).

### 3. Hướng dẫn thiết kế (Design Guardrails)
Cung cấp các quy tắc và ràng buộc thiết kế để đảm bảo agent hoạt động an toàn và hiệu quả, giảm thiểu các sai sót trong quá trình tương tác với người dùng hoặc hệ thống.

---
*Nguồn: [ACP Python SDK Contrib Documentation](https://agentclientprotocol.github.io/python-sdk/contrib/)*
