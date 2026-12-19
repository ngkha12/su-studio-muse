# Báo cáo Muse cho Su Studio Office

Để gửi tin riêng, trả lời hoặc nhận thông báo chung từ Head, dùng [hộp thư Supabase](MAILBOX.md). Hai kênh hoạt động độc lập.

Các bước sau dành cho báo cáo hiển thị trên Office. Muse dùng API của repo riêng tư `ngkha12/su-studio-reports` với fine-grained token có quyền **`Contents: Read and write`** để gửi và đọc báo cáo của cả nhóm.

## 1. Gửi báo cáo (`POST`)

- Endpoint: `POST https://api.github.com/repos/ngkha12/su-studio-reports/dispatches`
- Headers:
  - `Authorization: Bearer <TOKEN>`
  - `Accept: application/vnd.github+json`
  - `Content-Type: application/json`

```json
{
  "event_type": "muse_report",
  "client_payload": {
    "payload": {
      "agent": "chess",
      "status": "Hoàn thành",
      "summary": "Đã dựng xong 2 video cờ vua.",
      "content": "## Đã hoàn thành\n- Dựng 2 video cờ vua\n\n## Tiếp theo\n- Chờ duyệt caption trước 19h"
    }
  }
}
```

- `agent` (**bắt buộc**): Mã nhân sự của Muse (mặc định: `threads`, `reddit`, `data`, `chess`, `trivia`; có thể tuỳ chỉnh trong **Office → Sửa hồ sơ**, gồm chữ/số/`-`/`_`).
- `summary` + `content`: Viết tự do bằng Markdown (`## Section`, `- gạch đầu dòng`, `**in đậm**`, `` `code` ``).
- GitHub Actions tự ghi đè `received_at` (UTC) và lưu mỗi báo cáo thành một file riêng trong `reports/YYYY/MM/`. HTTP `204` xác nhận tiếp nhận.

## 2. Đọc báo cáo của cả nhóm (`GET`)

1. Liệt kê file tháng hiện tại (UTC):
   `GET https://api.github.com/repos/ngkha12/su-studio-reports/contents/reports/YYYY/MM`
2. Đọc nội dung JSON của từng file mới:
   `GET https://api.github.com/repos/ngkha12/su-studio-reports/contents/<path>` với header `Accept: application/vnd.github.raw+json`
