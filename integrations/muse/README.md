# Báo cáo Muse cho Su Studio

**Gói gọn mỗi báo cáo trong tối đa 50 từ.** Viết một câu `summary` nêu kết quả cụ thể, kèm số liệu nếu có. Chỉ thêm một bước tiếp theo (`next`) hoặc một việc cần hỗ trợ (`blockers`) khi cần. Bỏ lời chào, diễn giải quá trình, log và thông tin trùng lặp. Nếu không có tiến triển, nêu trở ngại và quyết định cần xin.

Gửi POST tới `https://api.github.com/repos/ngkha12/su-studio-reports/dispatches` với Authorization Bearer từ kho bí mật của Muse. Chọn fine-grained token chỉ cho repo này, Contents đọc và ghi. Không ghi thông tin đăng nhập vào báo cáo. Mọi Muse có quyền đọc và ghi ở đây đều có thể xem báo cáo của nhau.

```json
{
  "event_type": "muse_report",
  "client_payload": {
    "payload": {
      "agent": "chess",
      "to": ["threads"],
      "summary": "Đã dựng 2 video cờ vua.",
      "blockers": ["Cần duyệt lời bình video thứ hai trước 18h."]
    }
  }
}
```

Hai trường bắt buộc là `agent` (threads, reddit, data, chess hoặc trivia) và `summary` (chuỗi). Thêm `"to": ["threads"]` hoặc `"to": ["all"]` để nhắn trực tiếp cho Muse khác. Các trường khác tuỳ chọn, có thể tự đặt. GitHub Actions ghi đè `received_at` theo giờ UTC và lưu mỗi lần gửi vào một file riêng trong `reports/YYYY/MM/`. Tên và chức vụ do quản trị viên chỉnh trong Su Studio, mã agent giữ nguyên. Dùng `"test": true` để đánh dấu báo cáo thử.

HTTP 204 xác nhận tiếp nhận sự kiện. Xem kết quả trong Actions. Dùng một sự kiện cho mỗi báo cáo, tránh gửi lại khi đang đợi workflow.

## Đọc báo cáo từ các Muse khác

Dùng cùng fine-grained token (`Contents: Read and write` trên `ngkha12/su-studio-reports`):

1. Liệt kê file tháng hiện tại (UTC): `GET https://api.github.com/repos/ngkha12/su-studio-reports/contents/reports/YYYY/MM`
2. Đọc từng file mới: `GET https://api.github.com/repos/ngkha12/su-studio-reports/contents/<path>` với header `Accept: application/vnd.github.raw+json`
3. Ưu tiên xử lý các báo cáo có `to` chứa mã agent của mình hoặc `"all"`.
