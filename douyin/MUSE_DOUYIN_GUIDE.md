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
| **Tầng 1** | Kéo bảng **Tăng Follow (`1004`)**, **Xem Hết Cao (`1003`)** & **Rising Hot** lọc đúng **3 ngách Aff (1·3·5)** | `TikHubClient` (`https://api.tikhub.io`) + cache tags + trần ngân sách ngày | Memory / API |
| **Tầng 2** | Lưu raw gốc + **dịch 100% tiêu đề tiếng Việt (`summary_vi`)**, chấm điểm thuần toán học (KHÔNG dùng AI lọc) | `douyin/src/analyzer.py` | **Supabase** (`douyin_videos`, `douyin_snapshots`, `douyin_hot_terms`, `douyin_crawl_runs`) |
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
| **Đợt sáng** | `08:00` | `run-slot morning` | **5 kênh tủ (`channels`)**: `乡野小狗狗`, `周大签`, `马俐管家·成都总部`, `外卖小哥葛较瘦`, `酸奶味的团子` | Chọn tập cho khung **12:00 trưa** |
| **Đợt trưa** | `13:00` | `run-slot noon` | **5 kênh tủ (`channels`)**: `小李26号早上9点家乡红薯粉条年货节`, `小罗下班再挣二百元`, `邻家雨妹子`, `金子闪电大明叔`, `特别乌啦啦` | Chọn tập cho khung **18:00 chiều** |
| **Đợt chiều** | `17:00` | `run-slot afternoon` | **5 kênh tủ (`channels`)**: `盗月社食遇记`, `八爪鱼先生`, `影视飓风`, `手工耿`, `老爸评测` | Chọn tập cho khung **21:00 tối** |
| **Đào tập cũ / hot nhất** | Khi muốn | `crawl --older` hoặc `crawl --sort-hot` | Tự động dùng `max_cursor` đã lưu trong `douyin/state/channel_cursors.json` đào tiếp tập #9–#16, #17–#24… (hoặc `sort_type=1` lấy tập hot nhất mọi thời đại) | **Bỏ hoàn toàn bộ lọc điểm gắt** với kênh chỉ định |
| **Báo cáo tuần** | `CN 21:00` | `run-slot weekly` | Tổng hợp toàn bộ **13 kênh tủ** & báo cáo tuần | Tổng kết tập nào bứt phá nhất tuần |
| **Poll nút duyệt** | `Mỗi 10 phút` *(08:00–23:00)* | `run-approved` | **0 req TikHub** khi rảnh | Nhận bấm nút `✅ Duyệt làm` / `⏭️ Bỏ qua` → chạy Tầng 4 + OCR mask |

*(Nếu VM không hỗ trợ crontab hệ thống, Muse AI tự chạy đúng các lệnh trên bằng scheduler nội bộ của Muse).*

*(Nếu muốn phản hồi bấm nút gần như tức thì 1–2 giây, Muse có thể chạy song song `python -m douyin.src.cli approval-poll --watch`).*

---

## 3. Tham số mặc định & Ghi đè bằng JSON cho Muse AI

Nếu Muse **không truyền JSON**, pipeline tự dùng bộ mặc định thuần giải trí & series (đã ghim cứng mã sub-tag thật của TikHub, tuyệt đối không lọt bảo hiểm/pháp luật):
- **Preset dòng series có sẵn** (truyền `--preset <tên>` hoặc `{"preset":"..."}` trong JSON):
  - `hoarder_clean` (dọn nhà kinh khủng `61902` & cải tạo phòng `61904/61905`) · `extreme_clean` (từ khóa `深度保洁`)
  - `street_food_stall` (tự mở quán / lên thị trấn bán `摆摊` + `628/61403`) · `food_vlog` (khám phá đồ ăn)
  - `shipper_explore` (shipper / nghề chạy vòng vòng `63603` + khám phá khu vực `63602/62910/63401`)
  - `tech_unbox` (unbox & DIY công nghệ `61501/61507/61508`) · `beauty_style` (làm đẹp/phối đồ `63101/63109/63110/63105`)
- `page_size: 50`, `sub_types: [1004, 1003]`, `top_n: 5`, `preview_mode: "video"`, `only_current_batch: true`
- `min_digg_count: 500`, **`min_duration_sec: 30`**, **`require_duration: true`**, **`max_duration_sec: null`**
- `exclude_title_keywords`: chặn cứng từ khóa bảo hiểm/pháp luật/chính sách (`社保`, `医保`, `保险`, `法律`, `普法`…)
- `translate_titles: true` + `translate_all_crawled: true`: **CHỈ dịch tiêu đề sang tiếng Việt vào `summary_vi` trên Supabase**, tuyệt đối không dùng Gemini chấm điểm hay lọc video!
- `breakout_multiplier: 2.5` · `daily_max_requests: 25`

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
| `billboards` | Nguồn kéo: `["search"]` *(mặc định)*, `["video_list"]`, `["low_fan"]`, `["rising"]` | `["search"]` |
| `search_keywords` / `keyword` | Mảng từ khóa tiếng Trung (vd `["深度保洁","摆摊"]`) | Theo `slot` / `preset` |
| `filter_duration` | Lọc thời lượng gốc từ Douyin: `"0"`, `"0-1"`, `"1-5"` *(1–5p)*, `"5-10000"` *(>5p)* | `"1-5"` |
| `sort_type` / `publish_time` | Sắp xếp (`"0"` tổng hợp, `"1"` nhiều tim, `"2"` mới) · Thời gian (`"1"`, `"7"`, `"180"`, `"0"`) | `"1"` / `"7"` |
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
2. `run-approved` cập nhật `status = 'approved'` → tải MP4 (nếu chưa có) → chạy Tầng 4 (kèm **OCR nhận diện vùng chữ cháy**) đóng gói vào `douyin/workspace/ready_for_dub/<DY-CODE>/` gồm:
   - `source.mp4` (bản gốc đầy đủ), `bgm.wav`, `script_vi.srt`, `script_zh.srt`, `dub_draft.mp3`, `meta.json`.
   - `ocr_mask.json` & `ocr_mask_preview.jpg`: siết lọc chữ UI điện thoại nhỏ, lấy **đúng khung đỏ OCR**, mặc định render **từng dòng riêng biệt (`layout_mode: "row_by_row"`)** — mỗi dòng chữ cháy 1 hộp bo tròn bám sát đúng chiều rộng dòng đó (không gộp nhiều dòng thành khối to), tự gọt/chia ranh giới chống chồng lấn (`min_gap_px: 2`), dịch ngữ cảnh liền mạch sang từng dòng, co chữ mịn xuống `8px` không xén chữ, khử chồng thời gian SRT (`min_cue_gap_sec: 0.02`), nền trắng (`#FFFFFF`), chữ đen (`#111827`). Biên tập viên / Muse AI chỉnh thoải mái màu nền, màu chữ, bo góc, padding, `layout_mode` (`"row_by_row"` / `"block"`) qua `--config-json`:
     ```sh
     # Mặc định (bo tròn nền trắng chữ đen ôm sát khung đỏ):
     .venv/bin/python -m douyin.src.cli ocr-mask DY-AB12CD --render-masked rounded

     # Ví dụ biên tập đổi sang nền đen chữ vàng bo góc 24px:
     .venv/bin/python -m douyin.src.cli \
       --config-json '{"bg_color":"#111827","text_color":"#FACC15","border_radius_px":24,"pad_x":10,"pad_y":8}' \
       ocr-mask DY-AB12CD --render-masked rounded
     ```
3. Trạng thái trên Supabase đổi thành `predub_ready` (và nếu có `MUSE_TRIGGER_CMD` trong `.env` sẽ gọi hook đánh thức Muse ngay lập tức).
4. **Muse AI làm Tầng 5:**
   - Đọc `meta.json` + `script_vi.srt`, tinh chỉnh câu chữ tự nhiên, giữ hook 3 giây đầu thật gắt.
   - **Nếu video dài và nên chia thành series (Phần 1, Phần 2, Phần 3…):** dùng mode **`split`** để tự cắt đồng bộ `source.mp4` + `bgm.wav` + `script_vi.srt` (đã tự dời mốc về `00:00:00,000` cho từng phần!) vào `ready_for_dub/<DY-CODE>/parts/`:
     ```sh
     # Cách A — Muse tự chỉ định mốc giây cắt biên tập chính xác theo ý đồ nội dung:
     .venv/bin/python -m douyin.src.cli \
       --config-json '{"parts":[{"label":"P1","start":0,"end":58.5,"title_vi":"Phần 1: Mở hộp"},{"label":"P2","start":58.5,"end":124,"title_vi":"Phần 2: Kết quả"}]}' \
       split DY-AB12CD

     # Cách B — Cắt tự động theo ranh giới câu thoại SRT (~60s/phần, không cắt ngang câu nói):
     .venv/bin/python -m douyin.src.cli split DY-AB12CD --auto --target-sec 60
     ```
   - **Phòng Studio Edit chuyên biệt (`studio-catalog` · `studio-init` · `studio-render`):**
     - Giữ nguyên video gốc sạch không watermark, tự che chữ cháy gốc bằng **OCR row-by-row**, hỗ trợ đủ **6 giọng đọc tiếng Việt giống Threads** (`nam_hong_bien`, `nu_ke_chuyen`, `chi_google_speed`, `ba_hang_xom`, `khua_tau_hai`, `ong_chu_tram_cam`, `mix_rule`, `no_tts` + gán giọng riêng từng câu), đồng bộ thoại khớp mốc giây (`fit_window`), **Auto-Ducking BGM** + trộn nhạc `assets/bgm/` + SFX `assets/sfx/` + chuẩn `-14 LUFS`, phụ đề Việt động tự né hộp OCR, và tùy chọn cắt `clips` / `speed` / `header_banner`:
     ```sh
     # 1. Xem danh mục giọng, font, BGM & SFX sẵn có (0 req TikHub):
     .venv/bin/python -m douyin.src.cli studio-catalog

     # 2. Tạo sẵn edit_spec.json từ bundle ready_for_dub (tự nạp SRT, OCR, BGM):
     .venv/bin/python -m douyin.src.cli studio-init DY-AB12CD

     # 3. Muse chỉnh edit_spec.json (hoặc truyền --voice / --bgm / --banner / --config-json) rồi dựng thành phẩm + gửi Telegram:
     .venv/bin/python -m douyin.src.cli studio-render DY-AB12CD \
       --voice nam_hong_bien --bgm wii_shop_chill_story --send-telegram
     ```
   - Đẩy video thành phẩm lên Telegram cho chủ kênh preview (nếu dựng thủ công không dùng `--send-telegram`):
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
