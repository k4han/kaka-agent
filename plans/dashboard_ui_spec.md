# Dashboard UI Specification - Mô tả tính năng cho Prompt UI

## Tổng quan
Dashboard quản lý Kaka-Agent với giao diện web, cho phép admin quản lý bots, LLM providers, lịch trình, và tương tác với AI agent.

---

## 1. Trang Overview (Tổng quan)

### Các thành phần cần có

#### Stats Cards (4 cards)
- Bot Running: Số lượng bots đang chạy
- Active Schedules: Số lịch đang active
- Total Messages: Tổng số tin nhắn đã xử lý
- Event Stream: Trạng thái kết nối realtime

#### Quick Bot Status
- Danh sách tất cả bots với tên và status
- Click để navigate đến trang Bots

#### Recent Schedules
- Bảng hiển thị 5 lịch gần nhất
- Cột: Description, Type, Status

---

## 2. Trang Chat (Trò chuyện với AI)

### Các thành phần cần có

#### Chat Toolbar
- Tiêu đề: "Admin Chat"
- Hiển thị Session ID
- Buttons: Reload, Stop, Clear

#### Chat Messages Panel
- Hiển thị lịch sử chat
- User messages: bên phải
- AI messages: bên trái
- Tool calls: Hiển thị danh sách tools với expand/collapse
- Tool results: Hiển thị kết quả từ tools (JSON)
- Streaming: Hiển thị tin nhắn AI đang generate

#### Chat Input
- Textarea với auto-resize
- Keyboard: Enter gửi, Shift+Enter xuống dòng
- Button Send
- Status hiển thị khi đang xử lý

---

## 3. Trang Bots (Quản lý Bots)

### Các thành phần cần có

#### Bot Cards (Grid layout)
Mỗi bot hiển thị trong một card với:
- Header: Icon, Tên bot, Status badge
- Stats:
  - Messages: Số tin nhắn đã xử lý
  - Uptime: Thời gian chạy
- Actions:
  - Start button
  - Stop button
  - Restart button
- Errors: Hiển thị lỗi nếu có

#### Status Values
- running, stopped, starting, stopping, error

---

## 4. Trang Schedules (Quản lý Lịch trình)

### Các thành phần cần có

#### Actions Bar
- Button: New Schedule
- Button: Refresh

#### Create Schedule Form
Các trường:
- Task / Prompt: Textarea
- Schedule Type: Dropdown (cron/interval/once)
- Interface: Telegram hoặc Discord
- Gửi tới: Dropdown chọn user hoặc nhập Chat ID

**Khi cron:**
- Hour (0-23)
- Minute (0-59)
- Day of week

**Khi interval:**
- Hours
- Minutes

**Khi once:**
- Delay in minutes

- Description: Text input
- User ID: Text input

#### Schedules Table
Các cột:
- Job ID
- Description
- Task
- Type
- Params
- Interface
- User
- Created
- Status
- Actions: Pause/Resume, Delete

---

## 5. Trang Config (Cấu hình hệ thống)

### Các thành phần cần có

#### Telegram Bot Section
- Bot Token: Input + Save
- Enabled: Checkbox
- Trim Settings:
  - Enable trim: Checkbox
  - Max Tokens: Number
  - Trim Strategy: Dropdown

#### Discord Bot Section
- Tương tự Telegram

#### Agent Settings Section
- Default Model: Dropdown
- Working Directory: Text input
- Recursion Limit: Number

#### System Section
- ACP Enabled: Checkbox
- Dashboard Host: Text
- Dashboard Port: Number
- Scheduler Timezone: Text
- Max Jobs Per User: Number

---

## 6. Trang Providers (Quản lý LLM Providers)

### Các thành phần cần có

#### Actions Bar
- Refresh button

#### Providers Table
Các cột:
- Provider (ID + Display name)
- Type
- Models
- API Key status
- Status
- Actions: Edit, Delete

#### Add/Edit Provider Form
- Provider Type: Dropdown
- Enabled: Yes/No

**Khi Built-in:**
- Built-in Provider: Dropdown
- API Key: Password
- Display Name: Text

**Khi OpenAI-compatible:**
- Provider ID: Text
- Display Name: Text
- Base URL: URL
- API Key: Password
- Fetch Models Button
- Models: Textarea

---

## 7. Trang Channels (Quản lý Kênh)

### Các thành phần cần có

#### Channel Cards (Telegram + Discord)

Mỗi card có:
- Header: Icon, Tên kênh, Status

##### Pair Code Section
- Active Pair Code: Hiển thị mã + countdown timer + hướng dẫn
- Generate Button

##### Paired Users Section
- Danh sách users với: Avatar, Username, Chat ID, Paired date, Unpair button

---

## 8. Trang Logs (Nhật ký)

### Các thành phần cần có

#### Actions Bar
- Clear Logs button

#### Logs Panel
- Danh sách log entries với timestamp và message
- Phân biệt các loại: info, warning, error

---

## 9. Authentication

### Login Screen
- Username input
- Password input
- Login button
- Error message

### Change Password Modal
- Mật khẩu cũ
- Mật khẩu mới
- Xác nhận mật khẩu
- Save button

---

## 10. Layout Components

### Sidebar Navigation
- Logo + tên app
- Các nav items: Overview, Chat, Bots, Schedules, Config, Providers, Channels, Logs
- Collapse button
- Mobile: Hamburger menu

### Topbar
- Page title
- Health status
- Change password
- Logout

### Toast Notifications
- Thông báo thành công/lỗi
- Đóng thủ công
