# Douyin · Hướng dẫn vận hành cho Muse AI (TikHub-First)

[Hướng dẫn chung Su Studio](../MUSE_AI_GUIDE.md) · [Nhật ký TikTok](../integrations/muse/VIDEO_LOGS.md) · [Cài đặt kỹ thuật](README.md)

Mục tiêu: **Chủ kênh không cần tạo nick Douyin, không cần quét QR, không phải tự đi săn video.** Muse AI dùng **TikHub Douyin Billboard API** để kéo bảng xếp hạng chuẩn thuật toán toàn sàn → lưu lịch sử trên **Supabase** → đẩy thẳng **Top video preview kèm nút bấm 1 chạm (`✅ Duyệt làm` / `⏭️ Bỏ qua`)** lên Telegram → hễ chủ kênh bấm duyệt thì tự chạy Pre-Dubbing (Tầng 4) → Muse AI biên tập dubbing round cuối (Tầng 5) → đẩy video thành phẩm lên Telegram.

> **Nguyên tắc bảo mật bắt buộc:**
> - Supabase chỉ dùng `SUPABASE_PUBLISHABLE_KEY` (`sb_publishable_…`) + credential Muse hiện có (`MUSE_CONNECTOR_KEY` hoặc `MUSE_EMAIL`/`MUSE_PASSWORD`). Không dùng `service_role`.
> - Không commit `TIKHUB_API_KEY`, `GROQ_API_KEY`, `GEMINI_API_KEY`, token Telegram hay file `.mp4` lên GitHub.

---

## 1. Kiến trúc 5 tầng (siêu nhẹ — không Docker, không server nền)

| Tầng | Chức năng | Công cụ | Đích lưu |
|---|---|---|---|
| **Tầng 1** | Kéo bảng **Low-Fan Viral** (`1h / 24h / 72h / 168h`) & **Rising Hot** toàn sàn | `TikHubClient` (`https://api.tikhub.io`) + trần ngân sách ngày | Memory / API |
| **Tầng 2** | Lưu lịch sử snapshot, chấm điểm thuật toán (`Velocity + LFR + DER + 🚀 Bùng nổ lại`), dịch tiêu đề nhanh bằng Gemini free | `douyin/src/analyzer.py` | **Supabase** (`douyin_videos`, `douyin_snapshots`, `douyin_hot_terms`, `douyin_crawl_runs`) |
| **Tầng 3** | Tải MP4 không logo & đẩy thẳng **video preview + nút bấm 1 chạm** lên Telegram | `douyin_client.py` + `telegram_approval.py` | `douyin/workspace/inbox/` + Telegram |
| **Tầng 4** | Pre-Dubbing 0đ: tách BGM (`Demucs`), bóc thoại (`Groq Whisper`), dịch nén câu (`Gemini`), xuất `script_vi.srt` + `dub_draft.mp3` | `douyin/src/predub.py` | `douyin/workspace/ready_for_dub/<DY-CODE>/` |
| **Tầng 5** | **Muse AI biên tập dubbing round cuối** và gửi video thành phẩm lên Telegram preview | Muse AI + `cli.py preview-send` | `douyin/workspace/done/` + Telegram |

---

## 2. Cài đặt 1 lệnh & Lịch chạy 3 video/ngày (UTC+7)

Chạy 1 lệnh duy nhất từ thư mục gốc repo (tự cài `.venv` và lịch `crontab` sống lại sau restart VM):

```sh
bash douyin/scripts/setup_vm.sh
```

| Đợt | Giờ chạy (VN) | Lệnh chạy | Nguồn TikHub | Mục đích |
|---|---|---|---|---|
| **Đợt sáng** | `08:00` | `run-slot morning` | `Low-Fan (24h)` + `Rising Hot` | Chọn 1 video cho khung **12:00 trưa** |
| **Đợt trưa** | `13:00` | `run-slot noon` | `Low-Fan (1h)` + `Rising Hot` | Chọn 1 video cho khung **18:00 chiều** |
| **Đợt chiều** | `17:00` | `run-slot afternoon` | `Low-Fan (1h)` + `Low-Fan (72h)` | Chọn 1 video cho khung **21:00 tối** |
| **Báo cáo tuần** | `CN 21:00` | `run-slot weekly` | `Low-Fan (168h)` | Tổng kết dạng content / hashtag thắng tuần |
| **Poll nút duyệt** | `Mỗi 10 phút` *(08:00–23:00)* | `run-approved` | **0 req TikHub** khi rảnh | Nhận bấm nút `✅ Duyệt làm` / `⏭️ Bỏ qua` hoặc lệnh `/ok` → chạy Tầng 4 |

*(Nếu muốn phản hồi bấm nút gần như tức thì 1–2 giây, Muse có thể chạy song song `python -m douyin.src.cli approval-poll --watch`).*

---

## 3. Tham số mặc định & Ghi đè bằng JSON cho Muse AI

Nếu Muse **không truyền JSON**, pipeline tự dùng bộ mặc định hợp lý trong `douyin/config/`:
- `page_size: 20`, `top_n: 5`, `preview_mode: "video"`, `translate_titles: true`
- `min_digg_count: 500`, `min_duration_sec: 10`, **`max_duration_sec: null` (không giới hạn trần thời lượng)**, `max_video_age_hours: 168`
- `breakout_multiplier: 2.5` (video chưa duyệt phất lên ≥ 2.5× tự nổi lại kèm nhãn `🚀 Bùng nổ lại`)
- `daily_max_requests: 25` (chạm trần tự dừng bảo vệ ví TikHub)

Khi Muse muốn tùy biến cho riêng 1 lượt chạy (ví dụ kéo **Top 10**, lọc theo từ khóa hoặc đổi sang chế độ card), truyền `--config-json` hoặc `--config-file`:

```sh
# Ví dụ: Kéo Top 10 video khung 24h & 72h, không giới hạn trần thời lượng, gửi thẳng video lên Telegram
.venv/bin/python -m douyin.src.cli \
  --config-json '{"windows":["24h","72h"],"billboards":["low_fan"],"page_size":30,"top_n":10,"max_duration_sec":null,"preview_mode":"video","send_telegram":true}' \
  crawl
```

| Trường JSON | Ý nghĩa | Mặc định |
|---|---|---|
| `slot` | Preset đợt chạy: `"morning"`, `"noon"`, `"afternoon"`, `"weekly"` | — |
| `windows` / `date_window` | Khung giờ TikHub: `"1h"`, `"24h"`, `"72h"`, `"168h"` (hỗ trợ mảng) | Theo `slot` hoặc `["24h"]` |
| `billboards` | Chọn bảng: `["low_fan", "rising"]` | `["low_fan", "rising"]` |
| `page_size` | Số video lấy mỗi request TikHub (`1..50`) | `20` |
| `top_n` | Số video lọc gửi duyệt lên Telegram | `5` |
| `tags` | Mảng mã ngành hàng Douyin (tra bằng `cli.py tags`) | `[]` (toàn sàn) |
| `keyword` | Lọc thêm từ khóa trên Billboard | `""` |
| `min_digg_count` | Lượt tim tối thiểu | `500` |
| `min_duration_sec` / `max_duration_sec` | Lọc thời lượng giây (`null` = không chặn trần) | `10` / `null` |
| `max_video_age_hours` | Tuổi video tối đa (`null` = không chặn) | `168` |
| `low_fan_ratio_min` | Lọc cứng tỷ lệ `Like / max(Follower, 1000)` | `0.0` |
| `breakout_multiplier` | Ngưỡng nhân tương tác để gắn `🚀 Bùng nổ lại` | `2.5` |
| `preview_mode` | `"video"` (MP4 + nút bấm), `"card"` (ảnh bìa + nút), `"text"` | `"video"` |
| `translate_titles` | Dịch nhanh tiêu đề Trung → Việt bằng Gemini free | `true` |
| `send_telegram` | Gửi lên Telegram (`false` khi Muse chạy nháp) | `true` |
| `daily_max_requests` | Trần bảo vệ request TikHub trong ngày | `25` |
| `weights` / `composite_weights` | Ghi đè trọng số thuật toán (`share`, `comment`, `collect`, `digg`…) | Theo `scoring.yaml` |

---

## 4. Cơ chế Trigger Muse AI ở Tầng 5 (Biên tập Dubbing Round Cuối)

1. Chủ kênh bấm nút **`✅ Duyệt làm`** dưới video trên Telegram (hoặc gõ `/ok DY-XXXXXX`, `/ok all` — kể cả mã tự chọn từ bảng `douyin_viral_board` trên Supabase).
2. `run-approved` cập nhật `status = 'approved'` → tải MP4 (nếu chưa có) → chạy Tầng 4 đóng gói vào `douyin/workspace/ready_for_dub/<DY-CODE>/` gồm:
   - `source.mp4` (bản gốc đầy đủ, không cắt dù video dài), `bgm.wav`, `script_vi.srt`, `script_zh.srt`, `dub_draft.mp3`, `meta.json`.
3. Trạng thái trên Supabase đổi thành `predub_ready` (và nếu có `MUSE_TRIGGER_CMD` trong `.env` sẽ gọi hook đánh thức Muse ngay lập tức).
4. **Muse AI làm Tầng 5:**
   - Đọc `meta.json` + `script_vi.srt`, tinh chỉnh câu chữ tự nhiên, giữ hook 3 giây đầu thật gắt.
   - Hoàn thiện dubbing tiếng Việt + mix `bgm.wav` (hoặc nhạc từ `assets/bgm/` nếu `bgm_separated: false`) → xuất ra `douyin/workspace/done/<DY-CODE>_final.mp4`.
   - Đẩy video thành phẩm lên Telegram cho chủ kênh preview:
     ```sh
     .venv/bin/python -m douyin.src.cli preview-send DY-AB12CD douyin/workspace/done/DY-AB12CD_final.mp4 --note "Sẵn sàng đăng khung 12:00"
     ```

---

## 5. Sau khi đăng video lên TikTok

1. Cập nhật trạng thái trên bảng Douyin:
   ```sh
   .venv/bin/python -m douyin.src.cli mark-published DY-AB12CD "<TIKTOK_VIDEO_ID>"
   ```
2. Ghi nhật ký chuẩn của Su Studio vào `public.video_logs` theo [VIDEO_LOGS.md](../integrations/muse/VIDEO_LOGS.md) (dùng `content_type: "other"`, `source_url` lấy từ `meta.json`).
