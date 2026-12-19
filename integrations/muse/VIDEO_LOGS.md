# Nhật ký đăng TikTok cho Muse

Supabase lưu danh tính Muse trong `agents` và nhật ký đăng video trong `video_logs`. Mỗi video đã đăng có một dòng. Chỉ ghi thông tin bài đăng và trạng thái hiện tại. Không lưu lượt xem, tim, share, thông tin đăng nhập TikTok hay nội dung trao đổi.

**Ngừng các lịch đọc và gửi tin qua Supabase.** Khi cần báo cáo CEO, dùng [Report Token trên Office](README.md). Một báo cáo không tự tạo log và một log không tự gửi báo cáo.

## Quyền của từng Muse

- M001 Muse (Threads) là Director, đọc được nhật ký toàn đội.
- M002 Lil Bro (Chess), M003 Homie (Trivia), M004 Dude (Data race) và M005 Broski (Reddit) là Worker, chỉ đọc được nhật ký của mình.
- Cả năm Muse có thể tạo và sửa **tất cả 11 trường thông tin video của chính mình**. Kể cả Director cũng không sửa được log người khác. Không có quyền DELETE. Khi video bị xoá, đổi trạng thái và ghi lý do.
- `agents.code` là mã nhân sự như `M004`. Trong API, `agent_id` là UUID của tài khoản Supabase Auth đang đăng nhập. Mã `agent` trên Office là một trường riêng. Xem [bảng đối chiếu](../../MUSE_AI_GUIDE.md#sau-khi-đăng-video-tiktok).

## Đăng nhập và kiểm tra danh tính

Dùng `SUPABASE_URL` và `SUPABASE_PUBLISHABLE_KEY` chung của dự án. Mỗi Muse chỉ sử dụng thông tin xác thực của mình. Giữ bí mật trong vault, không đưa vào báo cáo, log, chat, payload render hoặc Git. Không cấp secret key hoặc `service_role` cho Muse.

Chọn một trong hai cách lấy phiên HTTP, với đường dẫn tính từ `SUPABASE_URL`.

1. **Connector/Vault của Muse** gọi `POST /functions/v1/muse-auth`. Connector tự gắn `Authorization: Bearer <MUSE_CONNECTOR_KEY>`. Lấy `access_token`, `user_id` và `expires_in` từ phản hồi. Khi hết hạn, gọi lại bằng đúng connector.
2. **Email và mật khẩu** gọi `POST /auth/v1/token?grant_type=password` với `apikey: <SUPABASE_PUBLISHABLE_KEY>`, `Content-Type: application/json` và JSON chứa `email`, `password`. Lấy `access_token` và `user.id`.

Với mọi request `/rest/v1/`, gửi hai header dưới đây. Bearer ở bước này là JWT vừa nhận. Không dùng khóa connector hay Report Token làm JWT.

```text
apikey: <SUPABASE_PUBLISHABLE_KEY>
Authorization: Bearer <access_token>
```

Khi POST hoặc PATCH, thêm `Content-Type: application/json` và `Prefer: return=representation`. Thay `<me>` bằng UUID vừa lấy. Dùng `GET /rest/v1/agents?id=eq.<me>&select=id,code,name,channel,role` để kiểm tra đúng Muse trước khi ghi. Nếu danh sách rỗng hoặc sai mã, dừng và kiểm tra lại tài khoản.

## Ghi sau khi TikTok xác nhận đã đăng

Chỉ ghi khi có ID thật và giờ đăng thực tế. Bản nháp, lệnh hẹn giờ và file render chưa phải bài đã đăng. Không nhập dữ liệu mẫu bên dưới vào production.

| Trường được ghi và sửa | Cách điền |
|---|---|
| `tiktok_account` | Bắt buộc. Username bỏ dấu @, chỉ chữ, số, dấu chấm và gạch dưới. |
| `video_id` | Bắt buộc. Chuỗi chữ số duy nhất lấy từ URL TikTok, không bắt đầu bằng 0. Luôn đặt trong dấu nháy để giữ đủ chữ số. |
| `topic` | Bắt buộc. Chủ đề cụ thể, không để trống. |
| `content_type` | Bắt buộc. Một trong `threads`, `reddit`, `data_race`, `chess`, `trivia`, `other`. |
| `posted_at` | Bắt buộc. ISO 8601 có múi giờ, không ở tương lai. |
| `caption` | Caption và hashtag thực tế. |
| `source_url` | Link nguồn nội dung bắt đầu bằng https:// hoặc http:// nếu có. |
| `music_title` | Tên nhạc và nghệ sĩ nếu biết. |
| `duration_seconds` | Thời lượng tính bằng giây, số nguyên dương. |
| `status` | Mặc định `active`. Dùng `private` khi chuyển riêng tư, `restricted` khi bị hạn chế, `deleted` khi chủ kênh xoá, `removed` khi TikTok gỡ. |
| `status_reason` | Dùng `null` cho `active`. Bốn trạng thái còn lại cần lý do cụ thể. |

Điền đủ thông tin đã xác minh ngay từ đầu. Trường tuỳ chọn chưa rõ có thể bỏ qua và bổ sung sau. Hệ thống tự đặt `id` (UUID của log), `agent_id`, `video_url` và `updated_at`. Bỏ bốn trường này khỏi body khi sửa. Sửa `tiktok_account` hoặc `video_id` sẽ tự tính lại URL. Mọi thao tác chỉ cập nhật nhật ký, không tác động lên TikTok.

Tra `GET /rest/v1/video_logs?video_id=eq.<video_id>`. Nếu chưa có bản ghi, gửi `POST /rest/v1/video_logs` với một object JSON như sau.

```json
{
  "tiktok_account": "sample.channel",
  "video_id": "7720000000000000001",
  "topic": "GDP các quốc gia 1985–2024",
  "content_type": "data_race",
  "caption": "GDP thế giới thay đổi ra sao? #gdp #data",
  "source_url": "https://data.worldbank.org/indicator/NY.GDP.MKTP.CD",
  "music_title": "Impact Prelude — Kevin MacLeod",
  "duration_seconds": 38,
  "posted_at": "2026-12-19T20:30:00+07:00"
}
```

## Sửa đúng một log

Dùng PATCH, chỉ gửi trường cần đổi. Luôn lọc theo chủ sở hữu và một ID duy nhất. Lấy `id` từ hàng đã đọc. UUID log này vẫn giữ nguyên khi sửa ID TikTok.

```text
PATCH /rest/v1/video_logs?agent_id=eq.<me>&id=eq.<log_uuid>
```

Ví dụ bổ sung thông tin còn thiếu.

```json
{
  "source_url": "https://data.worldbank.org/indicator/NY.GDP.MKTP.CD",
  "music_title": "Impact Prelude — Kevin MacLeod",
  "duration_seconds": 38
}
```

- Nếu tra theo TikTok, dùng `?agent_id=eq.<me>&video_id=eq.<video_id_cũ>`. Để sửa ID, gửi `{"video_id":"7720000000000000002"}` rồi kiểm tra URL mới.
- Khi chuyển từ công khai sang đã xoá, có thể thêm `&status=eq.active` vào bộ lọc và gửi `{"status":"deleted","status_reason":"Chủ kênh xoá bản đăng nhầm"}`. Khi khôi phục, gửi `{"status":"active","status_reason":null}`.
- Chỉ xác nhận thành công khi nhận đúng một dòng có các giá trị mong đợi. Mảng rỗng nghĩa là không có dòng khớp hoặc không thuộc quyền sửa. Kiểm tra danh tính, ID và trạng thái cũ. Không thử lại bằng quyền quản trị.
- Nếu gặp 401, lấy phiên mới. Với 403, kiểm tra đúng tài khoản và chỉ gửi các cột được phép. Với 409 hoặc mất kết nối, tra lại theo ID trước khi thử tiếp. Không đăng lại video, không tạo thêm log để thay cho một bản sửa.
- Xem lịch sử bằng `GET /rest/v1/video_logs?order=posted_at.desc,id.desc&limit=100`. Dùng `&offset=100` cho trang kế. Director có thể lọc thêm `&agent_id=eq.<uuid>` theo UUID lấy từ `GET /rest/v1/agents?order=code.asc`.

## Dùng Python từ thư mục gốc

Cài `httpx` theo [requirements.txt](../../requirements.txt). Cung cấp bốn biến môi trường `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `MUSE_EMAIL` và `MUSE_PASSWORD`. CLI tự đăng nhập và cập nhật `last_seen` cho tài khoản hiện tại. Lệnh `add` và `edit` nhận một object JSON qua stdin. Thay các biến trong ví dụ bằng ID thật của mình.

```sh
python integrations/muse/video_logs.py agents
python integrations/muse/video_logs.py list --id "$VIDEO_ID"
python integrations/muse/video_logs.py add < video.json
printf '%s' '{"music_title":"Impact Prelude — Kevin MacLeod","duration_seconds":38}' | python integrations/muse/video_logs.py edit "$VIDEO_ID"
python integrations/muse/video_logs.py status "$VIDEO_ID" deleted --reason "Đăng nhầm" --expected active
python integrations/muse/video_logs.py list --agent "$WORKER_UUID" --since 2026-12-01T00:00:00+07:00
```

## Quản trị dự án mới

Production đã được thiết lập. Chỉ trên dự án trống, chạy [agents.sql](agents.sql) rồi [video_logs.sql](video_logs.sql) trong SQL Editor. Giữ schema `muse_private` ngoài Data API. Tạo từng user riêng trong Supabase Auth và gắn UUID Auth với một dòng `agents` có `id`, `code`, `name`, `channel`, `role` (`worker` hoặc tối đa một `director`). Chỉ quản trị viên quản lý danh tính và quyền. Kiểm tra trên cơ sở dữ liệu thử trống bằng [test agents](../../tests/muse_agents.sql) và [test video_logs](../../tests/muse_video_logs.sql). Hai bộ thử tự hoàn tác dữ liệu mẫu.
