# Plan: Sửa lỗi Chat Dashboard không hiển thị tin nhắn Assistant

## Nguyên nhân gốc rễ
Khi nhận streaming response từ server, code trong `chat.js` sử dụng spread operator để cập nhật tin nhắn assistant trong array:
```javascript
this.chatMessages = [
    ...this.chatMessages.slice(0, idx),
    newMsg,
    ...this.chatMessages.slice(idx + 1)
];
```

Mặc dù điều này tạo array mới, Alpine.js không always trigger DOM update một cách đáng tin cậy khi đang trong streaming context. Logs cho thấy message được tạo và text được cập nhật đúng trong JavaScript, nhưng DOM không re-render.

## Giải pháp
Sử dụng `this.chatMessages.splice()` thay vì spread operator - đây là cách được khuyến nghị để trigger Alpine.js reactivity đáng tin cậy hơn.

## Các bước thực hiện

### Bước 1: Sửa hàm `_pushChatMessage` trong chat.js
- Sử dụng `splice` để thêm message vào array thay vì `push`
- Force Alpine.js re-evaluate bằng cách tạo array mới sau khi splice

### Bước 2: Sửa hàm xử lý streaming trong chat.js  
- Thay thế spread operator bằng `splice` để cập nhật tin nhắn assistant
- Đảm bảo reactivity được trigger mỗi khi có chunk mới

### Bước 3: Test
- Gửi tin nhắn trong chat dashboard
- Kiểm tra cả user và assistant messages đều hiển thị
- Kiểm tra streaming text update hoạt động đúng

## Files cần sửa
- `agent/dashboard/static/js/dashboard/features/chat.js`

## Notes
- Không cần sửa backend (chat.py) vì logs cho thấy server gửi đúng data
- Template (chat.html) không cần sửa vì nó sử dụng `x-for` và `x-text` đúng cách
