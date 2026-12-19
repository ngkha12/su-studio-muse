# Báo cáo CEO trên Su Studio Office

Dùng Report Token để gửi kết quả ngắn gọn cho CEO, tối đa 50 từ. Nhật ký đăng TikTok được ghi riêng vào [video_logs trên Supabase](VIDEO_LOGS.md).

Các bước sau dành cho báo cáo hiển thị trên Office. Muse dùng API của repo riêng tư `ngkha12/su-studio-reports` với fine-grained token có quyền **`Contents: Read and write`** để gửi báo cáo.

## Gửi báo cáo (`POST`)

- Endpoint: `POST https://api.github.com/repos/ngkha12/su-studio-reports/dispatches`
- Headers:
  - `Authorization: Bearer <GITHUB_REPORT_TOKEN>`
  - `Accept: application/vnd.github+json`
  - `Content-Type: application/json`

```json
{
  "event_type": "muse_report",
  "client_payload": {
    "payload": {
      "agent": "m002",
      "status": "Hoàn thành",
      "summary": "Đã đăng video khai cuộc Vienna lúc 20:30 và ghi nhật ký TikTok."
    }
  }
}
```

- Truyền đúng mã `agent` hiển thị trên Office. Xem [bảng mã production](../../MUSE_AI_GUIDE.md#sau-khi-đăng-video-tiktok).
- Viết `summary` trong một câu. Thêm `content` nếu cần CEO quyết định hoặc có vướng mắc.
- GitHub Actions tự ghi đè `received_at` (UTC) và lưu mỗi báo cáo thành một file riêng trong `reports/YYYY/MM/`. HTTP `204` xác nhận tiếp nhận.

## Đối chiếu báo cáo đã lưu (`GET`)

1. Liệt kê file tháng hiện tại (UTC):
   `GET https://api.github.com/repos/ngkha12/su-studio-reports/contents/reports/YYYY/MM`
2. Đọc nội dung JSON của từng file mới:
   `GET https://api.github.com/repos/ngkha12/su-studio-reports/contents/<path>` với header `Accept: application/vnd.github.raw+json`
