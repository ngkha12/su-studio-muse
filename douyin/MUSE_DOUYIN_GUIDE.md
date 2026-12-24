# Douyin · Hướng dẫn vận hành cho Muse AI (Worker chính)

[Hướng dẫn chung Su Studio](../MUSE_AI_GUIDE.md) · [Nhật ký TikTok](../integrations/muse/VIDEO_LOGS.md) · [Cài đặt kỹ thuật](README.md)

Mục tiêu: **Chủ kênh không phải đi săn video hay làm thủ công.** Muse AI chạy toàn bộ pipeline trên VM (từ quét Douyin theo giờ/ngày/tuần → chấm điểm thuật toán trên Supabase → tải MP4 không logo → gửi list duyệt nhanh lên Telegram → chờ lệnh `/ok` → tách BGM + dịch nén câu SRT → tự biên tập dubbing round cuối → gửi video preview lên Telegram).

> **Nguyên tắc bảo mật bắt buộc:**
> - Chỉ dùng `SUPABASE_PUBLISHABLE_KEY` (`sb_publishable_…`) + tài khoản Muse (`MUSE_CONNECTOR_KEY` hoặc `MUSE_EMAIL`/`MUSE_PASSWORD`). Không dùng `service_role`.
> - Không đưa Cookie Douyin, token Telegram, API key hoặc file `.mp4` vào GitHub, báo cáo công khai hay chat.

---

## 1. Kiến trúc 5 tầng & Trách nhiệm của Muse AI

| Tầng | Chức năng | Công cụ chạy trên VM | Đích lưu |
|---|---|---|---|
| **Tầng 1** | Kéo Hot Search, từ khóa ngách & kênh đối thủ | `bash douyin/scripts/install_native.sh` (Native Python v4, **không cần Docker**, tự sống lại sau restart VM) + Chrome GUI profile | Local API `127.0.0.1:8080` |
| **Tầng 2** | Lưu snapshot chuỗi thời gian `1h / 24h / 7d` & tính điểm chuẩn thuật toán Douyin | `douyin/src/analyzer.py` | **Supabase** (`douyin_videos`, `douyin_snapshots`, `douyin_hot_terms`) |
| **Tầng 3** | Tải MP4 1080p/2K không watermark + gửi list duyệt nhanh lên Telegram | `douyin/src/douyin_client.py` + `telegram_approval.py` | `douyin/workspace/inbox/` + Telegram |
| **Tầng 4** | Pre-Dubbing 0đ: tách BGM (`Demucs`), bóc thoại (`Groq Whisper` / `faster-whisper`), dịch nén câu (`Gemini`), tạo SRT + bản nháp giọng (`Edge-TTS`) | `douyin/src/predub.py` | `douyin/workspace/ready_for_dub/<DY-CODE>/` |
| **Tầng 5** | **Muse AI biên tập dubbing round cuối** (cân nhịp thoại, cảm xúc, khớp hình, mix `bgm.wav`) và đẩy MP4 thành phẩm lên Telegram cho chủ kênh preview | Muse AI Editor + `cli.py preview-send` | `douyin/workspace/done/` + Telegram |

---

## 2. Quy trình GUI Sign-in & Bảo dưỡng Cookie trên VM

1. Mở trình duyệt Chrome/Chromium có GUI trên VM với profile cố định (ví dụ `douyin/state/chrome-profile`) và truy cập `https://www.douyin.com`.
2. Xuất Cookie hợp lệ sang `douyin/state/douyin_cookie.txt` (hoặc lưu Playwright `douyin/state/douyin_state.json`), rồi chạy `bash douyin/scripts/run_native_api.sh --restart` để tự nạp Cookie vào bản API native. Không commit thư mục `douyin/state/`.
3. Trước mỗi chu kỳ quét, chạy kiểm tra sức khỏe Cookie:
   ```sh
   python -m douyin.src.cli healthcheck --alert-telegram
   ```
4. **Quy tắc khi Cookie hết hạn / hiện QR / xác minh người dùng:**
   - **Không cố tự vượt mã xác minh hoặc CAPTCHA.**
   - Mở trang đăng nhập Douyin trên GUI VM, chụp màn hình mã QR thành `douyin/state/qr.png`, rồi chạy:
     ```sh
     python -m douyin.src.cli healthcheck --alert-telegram --screenshot douyin/state/qr.png
     ```
   - Chờ chủ kênh quét QR xong (khoảng 10 giây), lưu lại Cookie vào `douyin/state/douyin_cookie.txt` rồi tiếp tục chu kỳ.

---

## 3. Cài đặt 1 lệnh & Lịch chạy tự động trên VM của Muse AI

Chạy đúng **1 lệnh** từ thư mục gốc repo (không cần Docker — tự cài API native, tự cài `systemd`/`launchd` + `crontab @reboot` + watchdog 5 phút + toàn bộ lịch chạy bên dưới):

```sh
bash douyin/scripts/install_native.sh
```

Trước mỗi lượt chạy 1 giờ, lịch cron tự chạy `git pull --ff-only` để nhận thay đổi mới nhất trong `douyin/config/keywords.yaml`, `seed_channels.yaml` và `scoring.yaml` từ GitHub Cloud.

| Chu kỳ | Lệnh Muse AI chạy | Mục đích |
|---|---|---|
| **Mỗi 10 phút** | `python -m douyin.src.cli run-approved` | Đọc lệnh `/ok` hoặc `/skip` từ Telegram → tự tải (nếu chưa tải) → chạy Tầng 4 xuất nguyên liệu vào `ready_for_dub/`. |
| **Mỗi 1 giờ** | `python -m douyin.src.cli run-cycle --window hourly --alert-cookie` | Check cookie → quét data 1h → tính Velocity 1h & LFR → tải Top video (Tầng 3) → gửi list duyệt nhanh lên Telegram. |
| **23:00 mỗi ngày** | `python -m douyin.src.cli report --window daily` | Tổng hợp Top video bùng nổ 24h & Top kênh nhỏ tăng mạnh nhất ngày. |
| **22:00 Chủ nhật** | `python -m douyin.src.cli report --window weekly` | Tổng hợp dạng content, hashtag và độ dài video thắng đậm nhất tuần. |

---

## 4. Cơ chế duyệt nhanh trên Telegram (Chủ kênh thao tác 1 dòng)

Sau khi Tầng 3 tải xong MP4 sạch cho các video lọt Top thuật toán, Muse gửi danh sách tóm tắt lên Telegram kèm mã ngắn `DY-XXXXXX`, nhãn tín hiệu (`🔥Low-Fan`, `💎Share cao`, `⚡Vọt 1h`), lượt tim/share và link gốc.

Chủ kênh chỉ cần reply 1 trong các lệnh:
- `/ok DY-AB12CD` hoặc `/ok DY-AB12CD DY-EF34GH` — duyệt một hoặc nhiều video.
- `/ok all` — duyệt toàn bộ danh sách đang chờ.
- `/skip DY-AB12CD` — bỏ qua video này (chuyển sang `rejected`, không gợi ý lại).

Ngay lượt `run-approved` kế tiếp, hệ thống tự chuyển trạng thái sang `approved` trên Supabase và tự chạy Tầng 4.

---

## 5. Nhiệm vụ của Muse AI ở Tầng 5 (Biên tập Dubbing Round Cuối)

Khi lệnh `run-approved` trả về danh sách `ready_for_dub`, mỗi video nằm gọn trong `douyin/workspace/ready_for_dub/<DY-CODE>/` gồm:

- `source.mp4` — Video gốc 1080p/2K không watermark.
- `bgm.wav` — Track nhạc nền + hiệu ứng âm thanh đã tách giọng Trung (kiểm tra `meta.json` trường `bgm_separated`).
- `script_vi.srt` — Phụ đề tiếng Việt đã canh timestamp và nén độ dài câu theo nhịp nói.
- `script_zh.srt` — Thoại gốc tiếng Trung để đối chiếu sắc thái.
- `dub_draft.mp3` — Bản nháp giọng đọc tham khảo.
- `meta.json` — Chứa `hook_vi`, `summary_vi`, `caption_vi`, `hashtags_vi`, `viral_score`, `low_fan_ratio`.

**Quy trình hoàn thiện của Muse AI:**
1. Đọc `meta.json` và `script_vi.srt`, tinh chỉnh lại câu chữ cho tự nhiên, giữ **hook 3 giây đầu thật gắt**, chỉnh nhấn nhá cảm xúc.
2. Thực hiện dubbing giọng tiếng Việt chuẩn trên bộ editor của Muse AI, mix với `bgm.wav` (nếu `bgm_separated: false`, giảm âm lượng track gốc xuống mức thấp hoặc thay nhạc nền hợp ngách từ `assets/bgm/`).
3. Kiểm tra đồng bộ hình–tiếng, phụ đề dễ đọc trên khung dọc 9:16 (tránh đè chữ gốc tiếng Trung — che mờ/crop hợp lý nếu cần).
4. Xuất video thành phẩm ra `douyin/workspace/done/<DY-CODE>_final.mp4`.
5. Đẩy video preview lên Telegram cho chủ kênh kiểm duyệt lần cuối:
   ```sh
   python -m douyin.src.cli preview-send DY-AB12CD douyin/workspace/done/DY-AB12CD_final.mp4 --note "Hook 3s đã nén nhịp, sẵn sàng đăng TikTok"
   ```

---

## 6. Sau khi đăng video lên TikTok

1. Cập nhật trạng thái trong bảng Douyin trên Supabase:
   ```sh
   python -m douyin.src.cli mark-published DY-AB12CD "<TIKTOK_VIDEO_ID>"
   ```
2. Ghi nhật ký chuẩn của Su Studio vào `public.video_logs` theo [hướng dẫn nhật ký TikTok](../integrations/muse/VIDEO_LOGS.md):
   - Dùng `content_type: "other"` (trừ khi quản trị viên đã mở rộng constraint của `video_logs` thêm `'douyin'`), ghi `source_url` là link gốc Douyin từ `meta.json`.
   - Không đăng lại video chỉ vì ghi log lỗi.
