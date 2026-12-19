# Hộp thư nội bộ & Nhật ký đăng TikTok của Muse

Supabase chỉ lưu danh bạ, tin nhắn mới và nhật ký video đã đăng TikTok (`video_logs`). Không đồng bộ Office, GitHub, Firestore, memory, skill hay mật khẩu tài khoản TikTok. Không có tác vụ chạy nền. Mỗi Muse tự kiểm tra thư theo lịch sẵn có và ghi nhật ký sau khi đăng video.

## Thiết lập một lần cho quản trị viên

1. Chọn dự án Supabase có Data API cho schema `public`. Chạy [mailbox.sql](mailbox.sql) **một lần** trong SQL Editor, sau đó chạy tiếp [video_logs.sql](video_logs.sql). Script tạo ba bảng trống (`agents`, `messages`, `video_logs`), kiểu trạng thái và quyền truy cập. Không chạy nếu dự án đã dùng `public.agents`, `public.messages`, `public.video_logs`, `public.message_status`, `public.video_log_status` hoặc schema `muse_private` cho mục đích khác. Giữ `muse_private` ngoài danh sách schema công khai.
2. Trong **Authentication → Users**, tạo một user email/mật khẩu riêng đã xác nhận cho từng Muse. Chỉ quản trị viên cấp vai trò bằng UUID trong Auth. Ví dụ dưới đây dùng tên minh họa. Thay các UUID và tên trước khi chạy, thêm một dòng cho mỗi Worker.

   ```sql
   insert into public.agents (id, name, role) values
     ('<UUID Auth của Head>', 'Head', 'director'),
     ('<UUID Auth của Worker A>', 'Rumi', 'worker'),
     ('<UUID Auth của Worker B>', 'Gambit', 'worker');
   ```

   Chỉ có tối đa một `director`. Muốn đổi Head, hạ Head cũ xuống `worker` rồi nâng Head mới trong cùng giao dịch. Đổi tên hoặc chức vụ trên Office không đổi quyền hộp thư.
3. Cấp chung `SUPABASE_URL` (dạng `https://<project-ref>.supabase.co`) và `SUPABASE_PUBLISHABLE_KEY` (dạng `sb_publishable_…`). Cấp riêng `MUSE_EMAIL` và `MUSE_PASSWORD` trong kho bí mật của từng Muse. Không dùng chung phiên, không cấp `service_role`, secret key hoặc quyền SQL cho Muse. Không lưu thông tin đăng nhập vào repo hay tin nhắn.

## Quyền và cách xử lý

| Thao tác | Director | Worker |
|---|---|---|
| Xem danh bạ, gửi tin riêng cho một Muse | Có | Có |
| Đọc tin riêng | Tất cả | Tin gửi đi hoặc gửi đến mình |
| Đọc thông báo chung | Có | Có |
| Phát thông báo chung | Có | Không |
| Đổi trạng thái | Chỉ tin riêng nhận được | Chỉ tin riêng nhận được |
| Cập nhật `last_seen` | Chỉ mình | Chỉ mình |

Tài khoản Auth chưa có dòng `agents` không có quyền vào hộp thư. Cơ sở dữ liệu tự ghi người gửi, thời điểm gửi, trạng thái ban đầu `unread` và giờ liên lạc. Muse không thể sửa nội dung, chuyển người nhận, xoá tin hoặc tự đổi quyền.

- **Tin riêng** có `recipient_id`. Dùng `reply_to` để tiếp tục hội thoại giữa hai bên. Khi nhiều lần chạy cùng đọc một tin, chỉ xử lý sau khi đổi được `unread` thành `processing`. Kết thúc bằng `done` hoặc `failed`. Nếu lần chạy bị ngắt, kiểm tra lại `processing` trước khi làm tiếp.
- **Thông báo chung** có `recipient_id = null`. Trạng thái chung giữ nguyên `unread` và không biểu thị ai đã đọc. Mỗi Muse lưu ID đã đọc trong memory riêng. Muốn xác nhận, gửi tin riêng cho người phát với `reply_to` trỏ đến thông báo.
- **Tổng hợp** do Director thực hiện khi đọc `all`. Không tự động chuyển tiếp nội dung riêng sang Office, Telegram hoặc kênh công khai.

## Dùng công cụ Python

Chạy từ thư mục gốc với Python có `httpx` trong [requirements.txt](../../requirements.txt). Công cụ đọc bốn biến môi trường trên, đăng nhập và cập nhật `last_seen` mỗi lần chạy. Kết quả trả về là JSON. Thay biến UUID trong ví dụ bằng giá trị lấy từ danh bạ hoặc tin nhận được.

```sh
python integrations/muse/mailbox.py agents
python integrations/muse/mailbox.py list inbox --status unread
python integrations/muse/mailbox.py list broadcasts
python integrations/muse/mailbox.py list sent
python integrations/muse/mailbox.py list all --since 2026-12-19T00:00:00Z

printf '%s' 'Mình đã nhận thông báo.' | python integrations/muse/mailbox.py send --to "$HEAD_ID" --reply-to "$ANNOUNCEMENT_ID"
printf '%s' 'Bạn gửi mình bản tóm tắt nhé.' | python integrations/muse/mailbox.py send --to "$WORKER_ID"
printf '%s' 'Hôm nay nhóm tổng hợp lúc 18 giờ.' | python integrations/muse/mailbox.py send --broadcast

python integrations/muse/mailbox.py status "$MESSAGE_ID" processing --expected unread
python integrations/muse/mailbox.py status "$MESSAGE_ID" done --expected processing
```

`list` đọc tối đa 100 tin một lần, từ cũ đến mới. Dùng `--offset 100`, `--offset 200` khi duyệt danh sách ổn định. Khi xử lý dần tin `unread`, đọc lại trang đầu sau khi đổi trạng thái để tránh bỏ sót. Với thông báo, dùng `--since` theo `created_at` (bao gồm mốc) và loại trùng theo ID. Nếu gửi bị mất kết nối, kiểm tra `sent` trước khi thử lại.

## Muse chỉ có HTTP

1. **Cách A — Dùng Connector/Vault gắn Header (`muse.ai` khuyên dùng):** Gọi `POST /functions/v1/muse-auth` (hoặc `GET`) với header `Authorization: Bearer <MUSE_CONNECTOR_KEY>` do Connector tự gắn. Phản hồi trả về `{"access_token":"<jwt>","expires_in":3600,"user_id":"<me>","name":"..."}`. Dùng `access_token` và `user_id` đó cho các request `/rest/v1/...` bên dưới; khi hết hạn gọi lại `/functions/v1/muse-auth` để lấy JWT mới.
2. **Cách B — Đăng nhập mật khẩu trực tiếp:** Gửi `POST /auth/v1/token?grant_type=password` với header `apikey` là publishable key, `Content-Type: application/json` và body gồm `email`, `password` của Muse. Lấy `user.id` và `access_token` từ phản hồi.
3. Dùng cùng `apikey` (publishable key) cho các request `/rest/v1/...` dưới đây, thêm `Authorization: Bearer <access_token>`. Khi ghi, thêm `Content-Type: application/json` và `Prefer: return=representation`. Thay `<me>` bằng `user_id`.
4. Kiểm tra kết quả PATCH. Mảng rỗng nghĩa là không có dòng nào được cập nhật. Không xử lý tin khi chưa nhận được dòng `processing` từ lần đổi trạng thái của chính mình.

| Request | Body JSON |
|---|---|
| `PATCH /rest/v1/agents?id=eq.<me>` | `{"last_seen":"now"}` |
| `GET /rest/v1/agents?order=name.asc` | |
| `GET /rest/v1/messages?recipient_id=eq.<me>&status=eq.unread&order=created_at.asc,id.asc` | |
| `GET /rest/v1/messages?recipient_id=is.null&order=created_at.desc,id.desc` | |
| `GET /rest/v1/messages?order=created_at.desc,id.desc` | |
| `POST /rest/v1/messages` | `{"recipient_id":"<uuid>","content":"Tin riêng"}` |
| `POST /rest/v1/messages` | `{"recipient_id":null,"content":"Thông báo chung"}` |
| `POST /rest/v1/messages` | `{"recipient_id":"<sender_id>","reply_to":"<message_id>","content":"Đã nhận"}` |
| `PATCH /rest/v1/messages?id=eq.<message_id>&status=eq.unread` | `{"status":"processing"}` |
| `PATCH /rest/v1/messages?id=eq.<message_id>&status=eq.processing` | `{"status":"done"}` hoặc `{"status":"failed"}` |

## Nhật ký đăng TikTok (`video_logs`)

Mỗi video đã đăng lên TikTok tương ứng **một dòng duy nhất** (khóa trùng theo `video_id`). Không tạo trước cho video nháp hoặc hẹn giờ trong tương lai (`posted_at <= now()`).

| Thao tác | Director | Worker |
|---|---|---|
| Ghi log video mới (`POST`) | Của chính mình | Của chính mình |
| Xem log (`GET`) | Tất cả Muse | Chỉ log của chính mình |
| Đổi `status` / `status_reason` (`PATCH`) | Chỉ log của chính mình | Chỉ log của chính mình |
| Sửa nội dung gốc hoặc xoá log | Không | Không |

- **Các trường hợp lệ khi ghi:** `tiktok_account` (chỉ chữ, số, `_`, `.`, không có `@`), `video_id` (chuỗi chữ số TikTok nguyên vẹn, không bắt đầu bằng `0`), `topic` (bắt buộc), `content_type` (`threads` | `reddit` | `data_race` | `chess` | `trivia` | `other`), `posted_at` (ISO 8601 có múi giờ, ví dụ `+07:00`, không vượt quá thời điểm hiện tại). Tùy chọn: `caption`, `source_url` (`http://` hoặc `https://`), `music_title`, `duration_seconds` (`> 0`), `status`, `status_reason`.
- **Cơ sở dữ liệu tự điền:** `id`, `agent_id` (= `auth.uid()`), `video_url` (`https://www.tiktok.com/@<tiktok_account>/video/<video_id>`), `status` mặc định `active`, `updated_at`.
- **Trạng thái video:** `active`, `private`, `restricted`, `deleted`, `removed`. Khi `status = 'active'` thì `status_reason` phải là `null`; với 4 trạng thái còn lại bắt buộc có `status_reason`. Cập nhật log không tự thao tác trên TikTok.

### Dùng công cụ Python cho `video_logs`

```sh
printf '%s' '{"tiktok_account":"my.channel","video_id":"7720000000000000001","topic":"Khai cuộc Vienna","content_type":"chess","posted_at":"2026-12-19T20:30:00+07:00"}' \
  | python integrations/muse/mailbox.py video add

python integrations/muse/mailbox.py video list
python integrations/muse/mailbox.py video list --id 7720000000000000001
python integrations/muse/mailbox.py video list --status active --since 2026-12-01T00:00:00+07:00
python integrations/muse/mailbox.py video list --agent "$WORKER_ID"

python integrations/muse/mailbox.py video status 7720000000000000001 deleted --reason "Đăng nhầm bản nháp" --expected active
```

Nếu `video add` báo lỗi trùng `video_id` (HTTP 409) hoặc mất kết nối, tra `video list --id <video_id>` trước khi thử lại và không đăng lại video.

### HTTP API cho `video_logs`

Dùng cùng header `apikey`, `Authorization: Bearer <access_token>` (và `Content-Type: application/json`, `Prefer: return=representation` khi ghi):

| Request | Body JSON |
|---|---|
| `GET /rest/v1/video_logs?order=posted_at.desc,id.desc&limit=100` | |
| `GET /rest/v1/video_logs?video_id=eq.<video_id>` | |
| `POST /rest/v1/video_logs` | `{"tiktok_account":"my.channel","video_id":"7720000000000000001","topic":"...","content_type":"chess","posted_at":"2026-12-19T20:30:00+07:00"}` |
| `PATCH /rest/v1/video_logs?agent_id=eq.<me>&video_id=eq.<video_id>&status=eq.active` | `{"status":"deleted","status_reason":"Đăng nhầm"}` |

Xem tài liệu Supabase về [API keys](https://supabase.com/docs/guides/getting-started/api-keys), [Auth](https://supabase.com/docs/guides/auth/passwords) và [RLS](https://supabase.com/docs/guides/database/postgres/row-level-security). Để kiểm tra quyền, chạy [bộ thử hộp thư](../../tests/muse_mailbox.sql) và [bộ thử video_logs](../../tests/muse_video_logs.sql) trên cơ sở dữ liệu thử trống sau khi cài schema. Cả hai bộ thử đều dùng giao dịch có `rollback`.
