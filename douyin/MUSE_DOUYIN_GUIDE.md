# Douyin · Sổ Tay Vận Hành & Phòng Studio Edit Cho Muse AI

[Hướng dẫn chung Su Studio](../MUSE_AI_GUIDE.md) · [Cài đặt kỹ thuật](README.md) · [Danh sách 15 kênh tủ](config/seed_channels.yaml)

> **Lưu ý quan trọng về lịch chạy:** Tài liệu này **KHÔNG quy định cứng lịch chạy**. Tần suất và giờ chạy cron hoàn toàn do **chủ kênh chỉ định trực tiếp cho Muse AI** (có thể thay đổi bất cứ lúc nào).

> **Nguyên tắc bảo mật & chất lượng bắt buộc:**
> - **Supabase:** chỉ dùng `SUPABASE_PUBLISHABLE_KEY` (`sb_publishable_…`) + credential Muse hiện có (`MUSE_CONNECTOR_KEY` hoặc `MUSE_EMAIL`/`MUSE_PASSWORD`). **Tuyệt đối không dùng `service_role`.**
> - **Không commit** `.env`, `TIKHUB_API_KEY`, `GROQ_API_KEY`, `GEMINI_API_KEY`, token Telegram, `douyin/state/` hay file `.mp4` lên GitHub.
> - **KHÔNG dùng AI/Gemini chấm điểm hay lọc bỏ video** — Gemini chỉ dùng để **dịch tiêu đề/kịch bản** Trung → Việt.
> - **Video từ 15 kênh chỉ định (`source_kind == "channel"`) bỏ toàn bộ tiêu chí lọc điểm gắt** — mọi tập mới (chưa từng `rejected`/`published`) đều được đưa thẳng vào kho.
> - **Bắt buộc khai báo thủ công `Đã dựng`:** `studio-render` **KHÔNG tự cập nhật** trạng thái lên Dashboard (tránh sai lệch khi dựng thử/lỗi). Chỉ sau khi Muse tự kiểm tra video thành phẩm đạt chuẩn, Muse **chủ động chạy**:
>   `.venv/bin/python -m douyin.src.cli mark-rendered <DY-XXXXXX>`

---

## 1. Kiến trúc 5 tầng (TikHub Channel-First + Phòng Studio Edit)

| Tầng | Chức năng | Công cụ chính | Đích lưu |
|---|---|---|---|
| **Tầng 1 · Thu thập** | Kéo tập mới hoặc đào tập cũ (`--older`) / tập hot nhất (`--sort-hot`) từ **15 kênh tủ đã ghim sẵn `sec_user_id`** (1 req/kênh = tối đa **20 video**) | `TikHubClient` (`api.tikhub.io`) + `channel_cursors.json` + cầu chì chống đốt budget | Memory / API |
| **Tầng 2 · Kho & Dịch** | Lưu raw gốc + **dịch 100% tiêu đề tiếng Việt vào `summary_vi`** để đọc trên Dashboard & Telegram | `douyin/src/analyzer.py` | **Supabase** (`douyin_videos`, `douyin_snapshots`, `douyin_crawl_runs`, `douyin_viral_board`) |
| **Tầng 3 · Kho & Điều phối (Phương án A)** | **Quét im lặng vào Supabase (`send_telegram_on_crawl: false`), KHÔNG spam thẻ Telegram.** Chủ kênh theo dõi tại **Tab Douyin** trên Su Studio Dashboard rồi gọi Muse bốc video theo chủ đề/kênh bằng `cli.py pick` (0 req TikHub); chỉ tải MP4 gốc sau khi có lệnh dựng | `cli.py pick` + `douyin_client.py` + Su Studio Tab Douyin | `douyin/workspace/inbox/` + Supabase |
| **Tầng 4 · Tiền kỳ 0đ** | Tách nhạc nền `bgm.wav` (`Demucs` nếu có), bóc thoại (`Groq Whisper`), dịch 3 lượt nén câu (`Gemini`) → `script_vi.srt`, quét **OCR row-by-row** → `ocr_mask.json` & `ocr_mask_preview.jpg`, cắt tập dài (`split`) | `predub.py` + `ocr_mask.py` | `douyin/workspace/ready_for_dub/<DY-CODE>/` |
| **Tầng 5 · Dựng & Xuất bản** | Giữ video gốc sạch không watermark, che chữ cháy OCR row-by-row (chỉnh tay từng hộp trong `cues[i].box`), **6 giọng đọc tiếng Việt giống Threads**, Auto-Ducking BGM + SFX + `-14 LUFS`, nén chuẩn `9:16` gửi Telegram. **Sau khi kiểm tra thành phẩm đạt chuẩn, Muse chủ động chạy `cli.py mark-rendered <DY-CODE>` để cập nhật mục "Video đã dựng" trên Dashboard** | `studio_editor.py` (`studio-init`, `studio-render`) + `mark-rendered` | `douyin/workspace/done/<DY-CODE>_final.mp4` |

---

## 2. Cài đặt & Kiểm tra môi trường

Chạy 1 lệnh duy nhất từ thư mục gốc repo (cài đủ `httpx`, `PyYAML`, `Pillow`, `yt-dlp`, `edge-tts`, `gTTS`, `rapidocr-onnxruntime`, không ghi cứng crontab):

```sh
bash douyin/scripts/setup_vm.sh
```

Kiểm tra nhanh trạng thái kết nối, số dư TikHub và ngân sách hôm nay (**0 request TikHub**):

```sh
.venv/bin/python -m douyin.src.cli healthcheck
.venv/bin/python -m douyin.src.cli budget
```

---

## 3. Danh sách 15 kênh tủ đã ghim cứng `sec_user_id` ([seed_channels.yaml](config/seed_channels.yaml))

Toàn bộ 15 kênh đã ghim sẵn `sec_user_id` trong file cấu hình — **tốn 0 request dò kênh**, mỗi kênh chỉ tốn đúng **1 request = tối đa 20 video**.

| Nhóm (`--slot`) | Kênh | Ngách (`niche`) | Ghi chú biên tập |
|---|---|---|---|
| `morning` (5 kênh) | `乡野小狗狗` · `周大签` · `马俐管家·成都总部` · `外卖小哥葛较瘦` · `酸奶味的团子` | Chó quê · Giải trí · Dọn nhà kinh khủng · Shipper · Đời sống | Nhịp nhanh, nhiều tình huống hài/giải tỏa stress |
| `noon` (5 kênh) | `小李26号早上9点家乡红薯粉条年货节` · `小罗下班再挣二百元` · `邻家雨妹子` · `金子闪电大明叔` · `特别乌啦啦` | Bán đồ ăn thị trấn · Bán đồ ăn cổng trường · Ẩm thực nông thôn · Review ăn uống | Nhiều tập dài 5–10 phút → nên dùng `split` chia Phần 1/2/3 |
| `afternoon` (5 kênh) | `盗月社食遇记` · `八爪鱼先生` · `影视飓风` · `手工耿` · `老爸评测` | Ẩm thực đường phố · Giải trí sáng tạo · Unbox công nghệ · Chế tạo · Test đồ Aff | Rất hợp gắn giỏ hàng Affiliate về sau |

- **Thêm kênh mới không tốn request:** chủ kênh gửi link chia sẻ `v.douyin.com/...` → chuyển hướng sang URL chứa `sec_uid=MS4wLjABAAAA...`, dán thẳng vào `seed_channels.yaml`. Hoặc dùng `find-channel "<tên kênh>"` (đúng 1 request, tự lưu vào `douyin/state/channel_ids_cache.json`).

---

## 4. Toàn bộ lệnh CLI & Bảng tham số chi tiết

### 4.1. Cờ toàn cục (dùng trước mọi subcommand)

| Cờ | Ý nghĩa | Ví dụ |
|---|---|---|
| `--config-json '<JSON>'` | Ghi đè mọi tham số mặc định cho riêng lượt chạy này | `--config-json '{"run_max_requests":5,"top_n":10}'` |
| `--config-file <path>` | Đọc file JSON ghi đè tham số | `--config-file custom_run.json` |

---

### 4.2. Kéo video im lặng vào kho Supabase (`crawl`) & Bốc video theo lệnh (`pick`)

> **Phương án A (Mặc định):** `crawl` kéo video và dịch tiêu đề tiếng Việt vào Supabase **im lặng (`send_telegram: false`)**, tuyệt đối không spam thẻ đề xuất lên Telegram. Khi chủ kênh yêu cầu dựng theo chủ đề (`food` / `life_aff` / `pets`) hoặc tên kênh cụ thể, Muse dùng `cli.py pick` (**0 request TikHub**) để bốc đúng tập rồi chạy Tầng 4 → Tầng 5.

```sh
# 1. Kéo im lặng tối đa 20 video/kênh cho TẤT CẢ 15 kênh vào kho Supabase (15 request, 0 spam Telegram):
.venv/bin/python -m douyin.src.cli \
  --config-json '{"daily_max_requests":30,"run_max_requests":15,"send_telegram":false}' \
  crawl --slot all --count 20

# 2. Bốc ngay 1 tập mới nhất chưa render theo CHỦ ĐỀ hoặc TÊN KÊNH (0 request TikHub!):
.venv/bin/python -m douyin.src.cli pick --cluster food --limit 1 --approve
.venv/bin/python -m douyin.src.cli pick --channel "Cơm bò kho thị trấn" --limit 1 --approve
# Bốc cả tập đang gắn nhãn `rejected` trong kho nếu chủ kênh yêu cầu đích danh:
.venv/bin/python -m douyin.src.cli pick --cluster pets --include-rejected --limit 1 --approve

# 3. Đào tập CŨ HƠN của 1 kênh bằng max_cursor đã lưu (1 request = 20 tập cũ tiếp theo!):
.venv/bin/python -m douyin.src.cli \
  --config-json '{"billboards":["channels"],"channel_names":["小李26号早上9点家乡红薯粉条年货节"],"run_max_requests":1,"send_telegram":false}' \
  crawl --older --count 20

# 4. Kéo 20 tập HOT NHẤT MỌI THỜI ĐẠI của 1 kênh (sort_type=1, 1 request):
.venv/bin/python -m douyin.src.cli \
  --config-json '{"billboards":["channels"],"channel_names":["小罗下班再挣二百元"],"run_max_requests":1,"send_telegram":false}' \
  crawl --sort-hot --count 20
```

#### Bảng tham số CLI của `crawl`

| Cờ CLI | Giá trị | Ý nghĩa |
|---|---|---|
| `--slot` | `all` · `morning` · `noon` · `afternoon` · `weekly` | Chọn nhóm kênh trong `seed_channels.yaml` (`all` = cả 15 kênh) |
| `--count` | `1..20` | Số video kéo mỗi kênh trong **1 request TikHub** (tối đa `20`) |
| `--older` | *(flag)* | Tự đọc `next_max_cursor` trong `douyin/state/channel_cursors.json` để đào trang video cũ hơn (tập #21–#40, #41–#60…); hết kho (`has_more: false`) tự bỏ qua không đốt request |
| `--sort-hot` | *(flag)* | Kéo theo thứ tự video nhiều tim nhất mọi thời đại của kênh (`sort_type=1`) |
| `--limit` | số nguyên | Ghi đè `top_n` số video đẩy lên Telegram duyệt |
| `--download-shortlist` | *(flag)* | Ép tải MP4 gốc trước khi gửi Telegram (mặc định không cần — chỉ tải sau khi chủ kênh bấm duyệt) |
| `--send-review` | *(flag)* | Gửi thẻ xem nhanh kèm nút `✅ Duyệt làm` / `⏭️ Bỏ qua` lên Telegram |
| `--preset` / `--window` | *(tùy chọn)* | Chỉ dùng nếu chủ động chuyển sang chế độ search/billboard |

#### Bảng tham số JSON override (`--config-json`) cho `crawl`

| Khóa JSON | Kiểu / Giá trị | Mặc định | Ý nghĩa |
|---|---|---|---|
| `billboards` | `["channels"]` · `["search"]` · `["video_list"]` · `["low_fan"]` · `["rising"]` | `["channels"]` | Nguồn kéo dữ liệu |
| `channel_slot` | `"all"` · `"morning"` · `"noon"` · `"afternoon"` | Theo `--slot` | Lọc nhóm kênh |
| `channel_names` | `["tên kênh 1", ...]` | `[]` | Kéo đích danh 1 hoặc vài kênh trong `seed_channels.yaml` |
| `channel_mode` | `"latest"` · `"older"` | `"latest"` | `"latest"` (`max_cursor=0`) hoặc `"older"` (đào tập cũ hơn) |
| `channel_sort` | `0` (`"latest"`) · `1` (`"hot"`) | `0` | Sắp theo mới nhất (`0`) hoặc hot nhất mọi thời đại (`1`) |
| `channel_count` | `1..20` | `20` *(mặc định tối đa/req)* | Số video kéo mỗi kênh trong 1 request |
| `max_cursor` | chuỗi số (vd `"1734512000000"`) | `null` | Ép mốc con trỏ phân trang thủ công |
| `reset_cursor` | `true` / `false` | `false` | Đặt lại con trỏ đào tập cũ của kênh về đầu (`0`) |
| `top_n` | số nguyên | `8` | Số video đẩy lên Telegram sau lượt quét |
| `only_current_batch` | `true` / `false` | `true` | Chỉ gửi duyệt video mới kéo trong mẻ này |
| `preview_mode` | `"card"` · `"video"` · `"text"` | `"card"` | `"card"` (ảnh bìa + tiếng Việt + nút bấm, **0 req tải thừa**), `"video"` (tải MP4 gửi thẳng) |
| `lazy_download_after_approval` | `true` / `false` | `true` | Chỉ tải MP4 gốc khi chủ kênh đã bấm `✅ Duyệt làm` |
| `translate_titles` / `translate_all_crawled` | `true` / `false` | `true` / `true` | Dịch tiêu đề Trung → Việt lưu vào `summary_vi` trên Supabase (không lọc) |
| `send_telegram` | `true` / `false` | Theo `--send-review` | Bật/tắt gửi thẻ duyệt lên Telegram |
| `daily_max_requests` | số nguyên | `30` | Trần bảo vệ tổng request TikHub trong ngày (giờ VN) |
| `run_max_requests` | số nguyên | `null` | Khóa trần cứng số request tối đa cho riêng 1 lệnh chạy |
| `search_keywords` | `["từ khóa"]` | `[]` | Chỉ dùng khi `billboards: ["search"]` để săn kênh mới |
| `filter_duration` | `"0"` · `"0-1"` · `"1-5"` · `"5-10000"` | `"1-5"` | Lọc thời lượng gốc khi `billboards: ["search"]` (`"5-10000"` cho vlog >5 phút) |
| `sort_type` / `publish_time` | `"0"/"1"/"2"` · `"0"/"1"/"7"/"30"/"180"` | `"1"` / `"7"` | Sắp xếp & khoảng thời gian đăng khi `billboards: ["search"]` |

> **Cơ chế tự bảo vệ budget:** cả `crawl` lẫn `resolve-channels` đều có cầu chì dừng ngay nếu **2 kênh liên tiếp** không giải mã được `sec_user_id`, và `run_max_requests` khóa cứng không cho vượt trần trong 1 lệnh.

---

### 4.3. Duyệt Telegram, Tải MP4, Tiền kỳ & Cắt tập (`split`)

| Lệnh | Mục đích & Tham số chính |
|---|---|
| `approval-send [--limit N] [--preview-mode card\|video\|text] [--include-discovered] [--download-first]` | Đẩy video đang ở `shortlisted` (hoặc thêm `--include-discovered` để đẩy cả video kênh tủ đang ở `discovered`, **0 req TikHub**) lên Telegram kèm nút `✅ Duyệt làm` / `⏭️ Bỏ qua`. |
| `approval-poll [--watch] [--no-notify]` | Đọc nút bấm 1 chạm và lệnh chat `/ok DY-XXXXXX`, `/ok all`, `/skip DY-XXXXXX`. Dùng `--watch` để lắng nghe tức thì 1–2 giây. |
| `run-approved [--limit 5] [--skip-poll] [--no-draft-tts]` | Poll duyệt Telegram → tải MP4 gốc không watermark (`download_url` → `hybrid/video_data` → `fetch_one_video` → `yt-dlp`) → chạy Tầng 4 (`predub` + `ocr-mask`) vào `douyin/workspace/ready_for_dub/<DY-CODE>/` → đổi trạng thái Supabase thành `predub_ready`. **Tốn 0 req TikHub nếu không có video nào được duyệt.** |
| `download <DY-CODE>` | Tải riêng MP4 gốc không logo cho 1 mã video. |
| `predub <DY-CODE> [--no-draft-tts]` | Chạy riêng Tầng 4 (tách `bgm.wav`, Groq Whisper, dịch 3 lượt Gemini → `script_vi.srt`, `ocr_mask.json`). |
| `split <DY-CODE\|dir> [--auto] [--target-sec 60] [--min-sec 20] [--no-draft-tts]` | **Cắt video dài thành nhiều phần độc lập** (`source.mp4` + `bgm.wav` + `script_vi.srt` đã tự dời mốc về `00:00:00,000`!) lưu vào `ready_for_dub/<DY-CODE>/parts/P1/`, `P2/`… |
| `clear-stale [--include-awaiting]` | Đánh dấu `rejected` video cũ tồn đọng ở `discovered`/`shortlisted` (**0 req TikHub**). |
| `find-channel "<tên>"` / `resolve-channels [--slot all\|morning\|noon\|afternoon] [--refresh]` | Dò & lưu cache `sec_user_id` cho kênh mới (đúng 1 req/kênh chưa có ID). |
| `report [--window hourly\|daily\|weekly]` | Xuất báo cáo Markdown & JSON từ dữ liệu Supabase (**0 req TikHub**). |

**Ví dụ cắt tập dài (`split`):**
```sh
# Cách A — Muse tự chỉ định mốc giây cắt theo diễn biến câu chuyện:
.venv/bin/python -m douyin.src.cli \
  --config-json '{"parts":[{"label":"P1","start":0,"end":72.5,"title_vi":"Phần 1: Chuẩn bị 500 tệ nguyên liệu"},{"label":"P2","start":72.5,"end":155,"title_vi":"Phần 2: Ra chợ thị trấn chốt lãi"}]}' \
  split DY-AB12CD

# Cách B — Tự chia theo ranh giới hết câu thoại SRT (~60s/phần, không cắt ngang câu nói):
.venv/bin/python -m douyin.src.cli split DY-AB12CD --auto --target-sec 60 --min-sec 25
```

---

### 4.4. OCR che chữ cháy gốc từng dòng (`ocr-mask`)

Chạy tự động trong `predub` / `studio-render`, hoặc gọi riêng để kiểm tra `ocr_mask_preview.jpg`:

```sh
# Mặc định: row-by-row từng dòng, hộp bo tròn nền trắng chữ đen ôm sát khung đỏ:
.venv/bin/python -m douyin.src.cli ocr-mask DY-AB12CD --fps 1.0 --render-masked rounded

# Tùy biến màu sắc / padding / chế độ gộp khối qua JSON:
.venv/bin/python -m douyin.src.cli \
  --config-json '{"bg_color":"#111827","text_color":"#FACC15","border_radius_px":14,"pad_x":8,"pad_y":4,"layout_mode":"row_by_row"}' \
  ocr-mask DY-AB12CD --render-masked rounded
```

#### Toàn bộ tham số `textbox_style` của OCR Mask

| Tham số | Mặc định | Ý nghĩa |
|---|---|---|
| `layout_mode` | `"row_by_row"` | **`"row_by_row"`** (mỗi dòng chữ cháy 1 hộp riêng ôm đúng bề rộng dòng đó — tự nhiên như thay chữ gốc) · `"block"` (gộp nhiều dòng sát nhau thành 1 khối đoạn văn) |
| `bg_color` / `bg_opacity` | `"#FFFFFF"` / `1.0` | Màu nền hộp & độ đục (`1.0` = che kín 100% chữ Trung bên dưới) |
| `text_color` | `"#111827"` | Màu chữ tiếng Việt bên trong hộp |
| `border_radius_px` | `12` | Độ bo tròn góc hộp (px) |
| `border_color` / `border_width` | `null` / `0` | Viền hộp tùy chọn (vd `"#E2E8F0"`, `2`) |
| `pad_x` / `pad_y` | `16` / `8` | Lề ngang & dọc an toàn che kín hoàn toàn viền chữ Trung hai bên (không bị hở mép) |
| `min_gap_px` | `2` | Khe hở tối thiểu giữa 2 hộp dòng kế nhau để thuật toán chống chồng lấn gọt lề sạch 0px đè |
| `max_merge_height_pct` | `0.22` | Trần chiều cao tối đa (22% khung hình) nếu dùng `layout_mode: "block"` |
| `min_cue_gap_sec` | `0.02` | Khoảng hở thời gian tối thiểu giữa 2 câu SRT tránh chồng chữ ở frame chuyển tiếp |
| `text_align` | `"auto"` | `"auto"` (1 dòng căn giữa; khối nhiều dòng căn trái) · `"center"` · `"left"` |
| `wrap` / `auto_expand_width` | `false` / `true` | `wrap: false` giữ gọn **1 dòng duy nhất** (không tự dàn 2 dòng thừa); `auto_expand_width: true` tự mở rộng ngang hộp bo tròn để giữ **cố định 1 cỡ chữ** xuyên suốt mọi câu |
| `translate_preview` | `true` | Tự dịch chữ Trung OCR theo ngữ cảnh cả đoạn rồi trả đúng từng dòng lên ảnh preview |
| `font_family` / `font_size` | `"BeVietnamPro-ExtraBold"` / `36` | **Cỡ chữ cố định (`36px`)** đồng đều giữa tất cả các câu — biên tập chỉnh được riêng trên từng hộp hoặc từng câu trong `edit_spec.json` |
| `min_line_height_pct` | `0.022` | Chặn chữ giao diện điện thoại nhỏ (< 2.2% chiều cao màn hình) |

---

## 5. Phòng Studio Edit chuyên biệt cho Muse AI (`studio-catalog` · `studio-init` · `studio-render`)

Phòng Studio Edit nhận 1 file **`edit_spec.json`** duy nhất và xuất ra **MP4 dọc `1080×1920` thành phẩm** (kèm `_manifest.json` và `_preview.jpg`):
- **Giữ video gốc sạch, không watermark gốc** (tự xóa metadata Douyin).
- **Tự che chữ cháy gốc bằng OCR row-by-row** (đọc từ `ocr_mask.json` hoặc tự quét).
- **6 Persona giọng đọc tiếng Việt giống hệt Su Studio Threads** + đồng bộ thoại khớp mốc giây + Auto-Ducking BGM + SFX + chuẩn âm lượng `-14 LUFS`.

### 5.1. Quy trình biên tập 3 bước chuẩn cho Muse AI (0 req TikHub)

```sh
# Bước 1: Xem danh mục 6 giọng đọc, font, BGM & SFX sẵn có
.venv/bin/python -m douyin.src.cli studio-catalog

# Bước 2: Khởi tạo edit_spec.json từ bundle ready_for_dub/<DY-CODE> (hoặc ready_for_dub/<DY-CODE>/parts/P1)
.venv/bin/python -m douyin.src.cli studio-init DY-AB12CD

# Bước 3: Muse AI biên tập file edit_spec.json (chỉnh câu thoại, chọn giọng, thêm SFX/BGM/banner nếu cần)
# rồi render thành phẩm 1080x1920 & đẩy thẳng lên Telegram cho chủ kênh duyệt:
.venv/bin/python -m douyin.src.cli studio-render DY-AB12CD --send-telegram --note "Bản dựng chốt vòng 1"
```

> **Sửa nhanh theo feedback chủ kênh:** nếu chủ kênh xem trên Telegram bảo *"đổi giọng sang Khứa Tấu Hài, tăng tốc 1.08x, sửa câu 4, thêm banner tiêu đề"*, Muse chỉ sửa đúng vài dòng trong `edit_spec.json` (hoặc truyền cờ nhanh CLI) rồi chạy lại `studio-render` — không phải tải hay chạy lại Tầng 4!

### 5.2. Danh sách 6 giọng đọc giống Threads & Gợi ý chọn giọng theo dòng content

| `voice.mode` (ID) | Tên hiển thị | Engine | Nhịp / Sắc thái | Gợi ý dòng kênh phù hợp |
|---|---|---|---|---|
| `nam_hong_bien` | Thanh Niên Hóng Biến | Edge-TTS (`NamMinh`) | Tự nhiên, nhanh nhẹ (`+2%`) | **Mặc định đa năng**: bán đồ ăn thị trấn (`小李`), cổng trường (`小罗`), shipper (`外卖小哥葛较瘦`) |
| `nu_ke_chuyen` | Chị Đẹp Kể Phốt | Edge-TTS (`HoaiMy`) | Mượt, dễ nghe (`+0%`) | Vlog đồng quê (`邻家雨妹子`), đời sống (`酸奶味的团子`), dọn nhà (`马俐管家`) |
| `khua_tau_hai` | Khứa Tấu Hài Nhây | Edge-TTS (`NamMinh`) | Nhanh hài (`+6%`, `+3Hz`) | Chó quê hài (`乡野小狗狗`), giải trí (`周大签`, `八爪鱼先生`), chế tạo (`手工耿`) |
| `ba_hang_xom` | Bà Hàng Xóm Xéo Xắt | Edge-TTS (`HoaiMy`) | Gắt, dí dỏm (`+4%`, `+3Hz`) | Chấm điểm / bóc phốt / test đồ thật giả (`老爸评测`) |
| `ong_chu_tram_cam` | Ông Chú Bất Lực | Edge-TTS (`NamMinh`) | Trầm, châm biếm (`-4%`, `-3Hz`) | Dọn căn nhà rác siêu kinh dị (`马俐管家`), tình huống dở khóc dở cười |
| `chi_google_speed` | Chị Google Vô Tri | `gTTS` | Hài kiểu meme vô tri | Clip ngắn brain-rot hài, chó mèo, caption ngắn |
| `mix_rule` | Mix Random Có Quy Luật | Mix | Tự đổi giọng mượt giữa các câu | Video có nhiều nhân vật đối thoại (người bán + khách mua / học sinh) |
| `no_tts` | Tắt giọng | — | Chỉ giữ tiếng gốc + BGM + SFX | Clip ASMR nấu ăn / dọn nhà chỉ cần phụ đề + che chữ cháy |

> **Mẹo hay:** có thể gán giọng riêng cho **từng câu thoại** ngay trong `cues[i].voice` (ví dụ câu người kể dùng `nam_hong_bien`, câu khách hàng dùng `ba_hang_xom` hoặc `khua_tau_hai`)!

### 5.3. Toàn bộ schema `edit_spec.json` (chi tiết từng tham số)

```json
{
  "target": "DY-AB12CD",
  "source_video": "douyin/workspace/ready_for_dub/DY-AB12CD/source.mp4",
  "bgm_wav": "douyin/workspace/ready_for_dub/DY-AB12CD/bgm.wav",
  "output": {
    "width": 1080,
    "height": 1920,
    "fps": 30,
    "fit_mode": "preserve",
    "zoom_factor": 1.0,
    "speed": 1.0,
    "strip_metadata": true,
    "color_eq": null
  },
  "clips": [],
  "voice": {
    "mode": "nam_hong_bien",
    "allowed_voices": [],
    "speed": 1.15,
    "max_fit_atempo": 1.45,
    "volume": 1.0,
    "sync_mode": "fit_window"
  },
  "audio": {
    "use_demucs_bgm": true,
    "original_volume": 0.35,
    "ducking_enabled": true,
    "ducking_ratio": 6.0,
    "bgm_track": null,
    "bgm_volume": 0.14,
    "bgm_start_sec": 0.0,
    "normalize_lufs": -14.0,
    "sfx_events": []
  },
  "ocr_mask": {
    "enabled": true,
    "mode": "auto",
    "style": {
      "layout_mode": "row_by_row",
      "bg_color": "#FFFFFF",
      "bg_opacity": 1.0,
      "text_color": "#111827",
      "border_radius_px": 12,
      "pad_x": 8,
      "pad_y": 4,
      "min_gap_px": 2,
      "font_family": "BeVietnamPro-ExtraBold",
      "font_size": null,
      "text_align": "auto"
    },
    "static_boxes": [],
    "per_cue_enabled": true,
    "per_cue_boxes": []
  },
  "subtitles": {
    "enabled": true,
    "style": "pill",
    "bg_color": "#FFFFFF",
    "bg_opacity": 0.96,
    "text_color": "#111827",
    "border_radius_px": 16,
    "font_family": "BeVietnamPro-ExtraBold",
    "font_size": 44,
    "y_pct": 0.78,
    "max_width_pct": 0.86,
    "avoid_duplicate_when_ocr_active": true
  },
  "header_banner": {
    "enabled": false,
    "title": "",
    "badge": "",
    "bg_color": "#FFFFFF",
    "text_color": "#111827",
    "badge_bg_color": "#EF4444",
    "badge_text_color": "#FFFFFF",
    "y_pct": 0.075,
    "border_radius_px": 18,
    "font_family": "BeVietnamPro-Black",
    "font_size": 42
  },
  "watermark": {
    "enabled": false,
    "text": "",
    "position": "top_right",
    "opacity": 0.45
  },
  "cues": [
    {"id": 1, "start": 0.0, "end": 3.2, "text_vi": "Bỏ 500 tệ nấu 66 phần cơm bò kho ra chợ bán!", "voice": null, "sfx": null}
  ]
}
```

#### Giải thích từng nhóm tham số trong `edit_spec.json`
- **`output`**:
  - `fit_mode`: `"preserve"` (giữ nguyên khung gốc 9:16 sạch) · `"cover"` (phóng đầy 1080×1920) · `"contain_blur"` (nền mờ cho video ngang 16:9).
  - `zoom_factor`: `1.0` (nguyên gốc) đến `1.05` (zoom nhẹ 3–5% nếu muốn chống trùng lặp nhẹ).
  - `speed`: `1.0` đến `1.25` (gợi ý `1.05–1.10` cho vlog dài đỡ chậm).
  - `color_eq`: `null` hoặc `{"brightness": 0.02, "contrast": 1.04, "saturation": 1.06}`.
- **`clips`**: `[]` (giữ trọn video gốc) hoặc mảng cắt ghép `[{"start": 2.0, "end": 30.0, "speed": 1.05}, {"start": 35.0, "end": 68.0, "speed": 1.1}]` để bỏ đoạn thừa/khoảng chết.
- **`voice`**:
  - `mode` / `allowed_voices`: 6 persona + `mix_rule` + `no_tts`.
  - `speed`: tốc độ đọc nền (`1.10–1.20` là tự nhiên và cuốn nhất cho TikTok Việt).
  - `sync_mode`: `"fit_window"` *(khuyên dùng — tự nén `atempo` tới `max_fit_atempo: 1.45` khi câu dài hơn khung hình gốc để không bao giờ trôi hình)* · `"sequential"` *(đọc nối tiếp tự nhiên không nén)*.
  - `cache_enabled: true` *(mặc định bật)*: tự động lưu cache từng câu thoại WAV vào `tts_cache/` trong thư mục bundle theo khóa `(nội dung + giọng + tốc độ)`. Khi sửa textbox, cỡ chữ, banner, nhạc nền hoặc chỉ sửa 1 câu thoại rồi chạy lại `studio-render`, các câu không đổi **dùng lại 100% cache (0 request TTS, không dính lỗi 429)**; kèm cơ chế tự retry backoff khi gặp 429. Chỉ truyền `--no-tts-cache` (hoặc `"force_refresh": true`) khi cố tình muốn tổng hợp lại giọng từ đầu.
- **`audio`**:
  - `use_demucs_bgm: true`: ưu tiên dùng `bgm.wav` đã tách sạch tiếng Trung gốc; nếu máy chưa cài Demucs sẽ tự lấy tiếng gốc ở mức `original_volume` (`0.25–0.40`).
  - `ducking_enabled: true`: tự nén nhạc nền & tiếng hiện trường khi giọng Việt cất lên (`ducking_ratio: 6.0`).
  - `bgm_track`: chọn tên từ `studio-catalog` (gợi ý: `wii_shop_chill_story` cho vlog đời sống/nấu ăn, `fluffing_a_duck` / `monkeys_spinning_monkeys` cho clip chó mèo hài, `sneaky_snitch` cho dọn nhà/unbox bất ngờ).
  - `sfx_events`: chèn SFX theo giây từ `assets/sfx/` (ví dụ `[{"at": 0.2, "sfx": "transitions/whoosh", "volume": 0.5}]`), hoặc gắn trực tiếp `sfx` vào từng phần tử trong `cues[]`.
- **`ocr_mask` — Kiến trúc 2 lớp (Hướng A) + Tự tách câu dài theo thời gian (biên tập ghi đè tuyệt đối 100%!):**
  - **Lớp 1 (`blur_chinese_layer`, mặc định bật):** Làm mờ mịn chọn lọc (`boxblur`, mặc định `blur_strength: 14`) CHỈ đúng vùng chữ cháy tiếng Trung trong dải `Y*` đã khớp chéo Whisper (`chinese_blur_spans`) — **tuyệt đối không chạm chữ trên bao bì sản phẩm / biển hiệu phía trên** và không tạo thanh trắng dài che mất sản phẩm.
  - **Lớp 2 (Hộp phụ đề tiếng Việt ôm sát chữ + Tự tách theo thời gian):**
    - `tight_width: true` (mặc định): hộp chữ Việt **LUÔN ôm sát đúng chiều rộng chữ tiếng Việt** của từng nhịp (KHÔNG tối ưu/khóa chiều rộng thành thanh trắng dài hết màn hình!).
    - `split_long_cues: true` (`max_chars_per_cue: 38`, `max_width_pct: 0.86`): câu tiếng Việt dài tự động chia thành 2–3 nhịp ngắn cân đối theo thời gian (giọng TTS vẫn đọc nguyên câu mượt và dùng lại 100% `tts_cache/`!), giữ cố định **cỡ chữ to rõ `42px`** — không bao giờ bị co nhỏ chữ xuống `22px`.
  - **Quy tắc ghi đè tuyệt đối:** mọi giá trị biên tập gửi trong `cues[i].box` luôn thắng tuyệt đối mọi dữ liệu OCR cũ. Đặt `"box": null`, `"box": {"enabled": false}`, `"hide_box": true`, hoặc `"box_enabled": false` sẽ **tắt hẳn 0 hộp** (và tự bỏ qua Lớp 1 blur ở câu đã tắt).
  - **Global Optimization (khuyên dùng cho kênh narrative — có lọc Outlier Consensus + Median/MAD):** bật `--optimize-boxes` (tùy chọn `--box-font-size 42 --box-height 78 --box-y 1440 --box-bg "#FFFFFF" --box-color "#111827" --split-max-chars 38`). Hệ thống tự tìm cụm hộp phụ đề chuẩn (inliers), **loại và tự nắn các hộp Outlier bị phình to/lệch do dính chữ nền**, đồng bộ **cùng cỡ chữ `42px`, cùng độ cao `h`, cùng trục dọc `y` và cùng màu**, còn chiều rộng từng hộp vẫn **ôm sát chữ Việt** (`tight_width: true`). Câu đã tắt giữ nguyên 0 hộp; câu ngoại lệ gắn `"pin_custom": true`.
  - **Chế độ test nhanh (cắt đoạn tùy ý trước khi render full):** dùng `--test-start 0:30 --test-duration 15` (hoặc `--test-end 0:45`, hoặc đặt `"test_slice": {"enabled": true, "start": 30, "duration": 15}` trong `edit_spec.json`). Tool cắt & dựng đúng đoạn đó (tự dời mốc cues + Lớp 1 blur spans + BGM + dùng lại `tts_cache/`), xuất file riêng `_test_*.mp4` không ghi đè `_final.mp4`!
  - Bản gửi Telegram (`--send-telegram` / `preview-send`) tự nén mạnh sang `540×960` (`setsar=1`, truyền đủ `width`, `height`, `duration`) để **giữ chuẩn 100% khung hình 9:16** (file full HD `1080×1920` vẫn giữ nguyên vẹn trên đĩa).
- **`subtitles`**:
  - `style`: `"pill"` (bo tròn nền trắng chữ đen đồng bộ với hộp OCR) · `"stroke"` (chữ trắng viền đen TikTok) · `"box_dark"` (nền tối chữ trắng).
  - `avoid_duplicate_when_ocr_active: true`: nếu câu đó đã hiển thị chữ Việt trong hộp OCR che chữ cháy thì tự không vẽ lặp phụ đề lần 2; đồng thời tự né lên/xuống nếu gặp hộp OCR tĩnh.
- **`header_banner`** *(mặc định tắt để giữ khung gốc sạch)*: bật `enabled: true` (hoặc truyền `--banner "..." --badge "PHẦN 1"`) khi muốn ghim tiêu đề cuốn hút trên đầu video series nhiều phần.
- **`watermark`** *(mặc định tắt)*: tuyệt đối không thêm watermark gốc; chỉ bật nếu chủ kênh muốn gắn tên kênh TikTok của mình (`text: "@tenkenh"`).

#### Cờ tắt nhanh cho `studio-render`
| Cờ CLI | Tác dụng |
|---|---|
| `--spec <path>` | Chỉ định file `edit_spec.json` cụ thể |
| `--out <path>` / `--out-dir <folder>` | Chỉ định file `.mp4` hoặc thư mục gốc lưu video — tự động chia vào `<Kênh TikTok>/<Kênh Douyin>/` (`Thèm Là Ăn`, `Xem Là Cuốn`, `Xóm Bốn Chân`; bản test vào `_tests/`). Cài cố định 1 lần bằng `DOUYIN_OUTPUT_DIR=/duong/dan/folder` trong `douyin/.env` (thêm `--flat-output` nếu muốn lưu phẳng) |
| `--voice <id>` | Đổi nhanh giọng đọc (`nam_hong_bien`, `nu_ke_chuyen`, `khua_tau_hai`, `ba_hang_xom`, `ong_chu_tram_cam`, `chi_google_speed`, `mix_rule`, `no_tts`) |
| `--bgm <track>` | Trộn thêm nhạc từ `assets/bgm/` |
| `--speed <float>` | Chỉnh nhanh tốc độ video (vd `1.08`) |
| `--banner "<tiêu đề>"` / `--badge "<nhãn>"` | Bật nhanh tiêu đề ghim trên đầu & nhãn tập (`PHẦN 1`) |
| `--no-ocr` | Tắt lớp che chữ cháy OCR |
| `--no-tts-cache` | Bỏ qua `tts_cache/` và ép tổng hợp lại giọng đọc từ đầu |
| `--optimize-boxes` | **Global Optimization (Hướng A)**: đồng bộ toàn bộ hộp chữ về cùng cỡ chữ `42px`, độ cao `h`, trục `Y` & màu, giữ **chiều rộng ôm sát chữ Việt** + tự tách câu dài theo thời gian (tùy chọn `--box-font-size`, `--box-height`, `--box-y`, `--box-bg`, `--box-color`) |
| `--split-max-chars <n>` / `--no-split-cues` | Điều chỉnh trần ký tự mỗi nhịp khi tự tách câu Việt dài theo thời gian (mặc định `38`), hoặc tắt tách câu |
| `--blur-strength <4..30>` / `--no-blur-chinese` | Chỉnh độ mờ Lớp 1 che chữ Trung (mặc định `14`), hoặc tắt hẳn Lớp 1 blur |
| `--test-start <mốc>` / `--test-duration <giây>` / `--test-end <mốc>` | **Chế độ test nhanh**: cắt đúng đoạn tùy ý (vd `--test-start 0:25 --test-duration 12`) để kiểm tra textbox/giọng chỉ trong vài giây |
| `--send-telegram` / `--note "..."` | Dựng xong đẩy thẳng video thành phẩm lên Telegram |

---

## 6. Mẹo biên tập thực chiến cho Muse AI

1. **Hook 3 giây đầu thật gắt:** chỉnh lại câu `cues[0].text_vi` ngắn gọn, vào thẳng vấn đề (vd *"Bỏ 500 tệ nấu 66 hộp cơm bò kho ra chợ quê — liệu có gỡ vốn?"*) thay vì dịch dài dòng sát nghĩa.
2. **Viết theo văn nói tiếng Việt, rút gọn 20%:** tiếng Việt đọc dài hơn tiếng Trung ~20%, nên cắt bớt từ thừa trong `cues[].text_vi` để `fit_window` không phải nén tốc độ quá `1.25×` — giọng sẽ tự nhiên như người thật!
3. **Video dài > 2 phút (như `小李`, `盗月社`, `马俐管家`):** chạy `split --auto --target-sec 75` (hoặc cắt theo mốc kịch tính `parts[]`) → chạy `studio-init` & `studio-render` riêng từng phần `P1`, `P2` kèm `--badge "PHẦN 1"`, `--badge "PHẦN 2"`.
4. **Quy trình test nhanh trước khi render full (tiết kiệm 90% thời gian & 0 lỗi 429):** luôn chạy thử 1 đoạn 15 giây có phụ đề trước bằng `studio-render <DY-CODE> --optimize-boxes --test-start 0:20 --test-duration 15 --send-telegram` → kiểm tra `global_optimize` (`inliers_count`, `outliers_healed_cues`, `y`, `h`, `font_size`) trong manifest → thấy đẹp rồi mới bỏ `--test-*` để render full (tận dụng lại 100% `tts_cache/`).
5. **Hết tập mới giữa tuần:** dùng `crawl --older --count 20` trên 1–2 kênh tủ (chỉ 1–2 request = 20–40 tập cũ chất lượng cao).

---

## 7. Sau khi dựng đạt chuẩn & đăng lên TikTok

1. **Chủ động đánh dấu `Đã dựng` trên Dashboard** (chỉ chạy sau khi Muse đã kiểm tra kỹ video thành phẩm, không còn lỗi âm thanh/phụ đề — hệ thống cố tình không tự cập nhật lúc render nháp để tránh sai số):
   ```sh
   .venv/bin/python -m douyin.src.cli mark-rendered DY-AB12CD
   ```
2. Sau khi đăng thật lên TikTok, gắn ID bài đăng vào bảng Douyin trên Supabase:
   ```sh
   .venv/bin/python -m douyin.src.cli mark-published DY-AB12CD "<TIKTOK_VIDEO_ID>"
   ```

---

## 8. Xử lý sự cố nhanh

| Hiện tượng | Nguyên nhân & Cách xử lý |
|---|---|
| `BudgetExceededError` | Chạm `daily_max_requests` hôm nay hoặc `run_max_requests` — kiểm tra bằng `cli.py budget`, chỉ nâng trần qua `--config-json` khi chủ kênh đồng ý. |
| `crawl --older` trả `skipped_exhausted: true` | Kênh đã đào hết toàn bộ video trong kho (`has_more: false`); đổi sang kênh khác hoặc dùng `"reset_cursor": true`. |
| Thiếu `gTTS` khi chọn `chi_google_speed` | Chạy `.venv/bin/pip install gTTS` (nếu chưa cài, studio tự fallback sang `Edge-TTS` để không gãy render). |
| Video gốc không tải được MP4 | Kiểm tra `download <DY-CODE>` — pipeline đã tự thử 4 nguồn (`download_url` → `hybrid/video_data` → `fetch_one_video` app/web → `yt-dlp`). |
| Hộp OCR che chữ cháy lọt chữ nhỏ UI | Tăng nhẹ `min_line_height_pct` (vd `0.028`) trong `ocr_mask.style` hoặc chỉnh trực tiếp `ocr_mask.static_boxes` trong `edit_spec.json`. |
