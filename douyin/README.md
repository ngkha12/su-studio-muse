# Su Studio · Douyin Intelligence & Dubbing Pipeline (TikHub-First)

Subfolder độc lập cho pipeline **TikHub Douyin Billboard (không cần nick/Cookie/Docker) → Supabase (lịch sử 1h/24h/7d) → Telegram duyệt 1 chạm (Video Preview + nút bấm) → Pre-Dubbing 0đ → Muse AI biên tập dubbing round cuối**.

👉 Xem quy trình vận hành chi tiết cho Muse AI tại [MUSE_DOUYIN_GUIDE.md](MUSE_DOUYIN_GUIDE.md).

---

## 1. Database Tầng 2 trên Supabase
Chạy 1 lần [sql/douyin_schema.sql](sql/douyin_schema.sql) trong Supabase SQL Editor (nếu đã chạy trước đó thì **không cần chạy lại** — schema giữ nguyên 100%).

---

## 2. Biến môi trường trên VM của Muse AI (`.env` hoặc vault)

```dotenv
# Tầng 1: TikHub API (chỉ cần đúng 1 key này — KHÔNG cần nick Douyin hay Docker)
TIKHUB_API_KEY=...

# Tầng 2: Supabase (dùng đúng credential Muse hiện có — KHÔNG dùng service_role)
DOUYIN_STORE=supabase
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
MUSE_CONNECTOR_KEY=...
# (hoặc MUSE_EMAIL + MUSE_PASSWORD)

# Tầng 3: Duyệt nhanh & preview Telegram (dùng chung Bot Su Studio)
TELEGRAM_BOT_TOKEN=...
TELEGRAM_CHAT_ID=...

# Tầng 4: Pre-Dubbing 0đ (free tier API, không cần GPU)
GROQ_API_KEY=...
GEMINI_API_KEY=...
DOUYIN_GEMINI_MODEL=gemini-2.5-flash
DOUYIN_EDGE_VOICE=vi-VN-NamMinhNeural
DOUYIN_ENABLE_DEMUCS=true

# Tùy chọn: Lệnh đánh thức Muse AI ngay khi Tầng 4 xong (nhận biến DOUYIN_READY_CODES & DOUYIN_READY_BUNDLES_JSON)
# MUSE_TRIGGER_CMD=
```

---

## 3. Cài đặt 1 lệnh trên VM (không Docker, tự chạy sau restart)

```sh
bash douyin/scripts/setup_vm.sh
```

## 4. Lệnh chạy tay & kiểm tra nhanh

```sh
# Kiểm tra key, số dư ví TikHub và trần ngân sách hôm nay (0đ)
.venv/bin/python -m douyin.src.cli healthcheck
.venv/bin/python -m douyin.src.cli budget

# Tra danh sách mã ngách (tags) của Douyin Billboard
.venv/bin/python -m douyin.src.cli tags

# Chạy thử 1 đợt sáng (24h Low-Fan + Rising -> tải Top 5 -> gửi thẳng MP4 + nút bấm lên Telegram)
.venv/bin/python -m douyin.src.cli run-slot morning

# Ví dụ Muse truyền JSON lấy Top 10 không giới hạn thời lượng
.venv/bin/python -m douyin.src.cli --config-json '{"top_n":10,"page_size":30,"max_duration_sec":null}' crawl --slot morning --send-review

# Đọc nút bấm duyệt trên Telegram và chạy Tầng 4 cho video đã duyệt
.venv/bin/python -m douyin.src.cli run-approved
```

## 5. Kiểm thử tự động

```sh
.venv/bin/python -m unittest discover -s douyin/tests -v
```
