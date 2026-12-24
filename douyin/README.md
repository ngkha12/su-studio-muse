# Su Studio · Douyin Intelligence & Dubbing Pipeline

Subfolder độc lập cho pipeline **Douyin → Phân tích thuật toán (Giờ/Ngày/Tuần) trên Supabase → Tải MP4 không logo → Duyệt nhanh Telegram → Pre-Dubbing 0đ → Muse AI biên tập round cuối**.

👉 Đọc quy trình vận hành cho Muse AI tại [MUSE_DOUYIN_GUIDE.md](MUSE_DOUYIN_GUIDE.md).

---

## 1. Cài đặt Database Tầng 2 trên Supabase (chạy 1 lần)

Chạy trong **Supabase SQL Editor** (sau khi đã có `integrations/muse/agents.sql`):
1. Chạy [sql/douyin_schema.sql](sql/douyin_schema.sql) — tạo 4 bảng (`douyin_videos`, `douyin_snapshots`, `douyin_hot_terms`, `douyin_crawl_runs`), view `douyin_viral_board` (`security_invoker = true`) và toàn bộ RLS policy dùng chung `muse_private.my_role()`.
2. *(Khuyên làm trên DB thử)* Chạy [sql/test_douyin_schema.sql](sql/test_douyin_schema.sql) để kiểm chứng phân quyền RLS (tự rollback).

---

## 2. Cài đặt trên VM của Muse AI

```sh
# 1. Cài thư viện Python (từ thư mục gốc repo)
pip install -r douyin/requirements.txt

# Tùy chọn cài thêm cho Tầng 4 chạy local (nếu VM có đủ RAM/GPU):
# pip install demucs faster-whisper

# 2. Khởi chạy Douyin_TikTok_Download_API tự host (0đ)
# Mặc định dùng bản v4 (:V4.1.2) — 1 container nhẹ, cổng 8080, không cần Postgres/Redis phụ (vì Tầng 2 đã dùng Supabase):
cd douyin && docker compose up -d && cd ..

# (Tùy chọn) Nếu muốn chạy bản v5 full platform (cổng 8000 + Postgres + Redis + Cookie Pool):
# xem hướng dẫn biến môi trường đầu file douyin/docker-compose.v5.yml rồi chạy:
# cd douyin && docker compose -f docker-compose.v5.yml up -d && cd ..
```

---

## 3. Biến môi trường (`.env` ở thư mục gốc hoặc `douyin/.env`)

```dotenv
# Tầng 1: Self-hosted Douyin API & Cookie từ Chrome GUI trên VM
# Bản v4 (mặc định): cổng 8080, để trống DOUYIN_API_KEY
# Bản v5 (tùy chọn): DOUYIN_API_BASE=http://127.0.0.1:8000 và điền DOUYIN_API_KEY=dtk_... (scope: douyin:read)
DOUYIN_API_BASE=http://127.0.0.1:8080
DOUYIN_API_KEY=
DOUYIN_COOKIE_FILE=douyin/state/douyin_cookie.txt

# Tầng 2: Supabase (đúng chuẩn auth của Muse — KHÔNG dùng service_role)
DOUYIN_STORE=supabase
SUPABASE_URL=https://<project-ref>.supabase.co
SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
MUSE_CONNECTOR_KEY=...
# (hoặc dùng MUSE_EMAIL và MUSE_PASSWORD thay cho MUSE_CONNECTOR_KEY)

# Tầng duyệt nhanh & preview Telegram (dùng chung bot của Su Studio)
TELEGRAM_BOT_TOKEN=...
TELEGRAM_CHAT_ID=...

# Tầng 4: Pre-Dubbing 0đ (free tier API, không cần GPU trên VM)
GROQ_API_KEY=...
GEMINI_API_KEY=...
DOUYIN_GEMINI_MODEL=gemini-2.5-flash
DOUYIN_EDGE_VOICE=vi-VN-NamMinhNeural
DOUYIN_ENABLE_DEMUCS=true
```

---

## 4. Lệnh chạy nhanh

```sh
# Kiểm tra Cookie & API
python -m douyin.src.cli healthcheck --alert-telegram

# Chạy trọn chu kỳ 1 giờ (check -> poll duyệt -> Tầng 4 -> quét mới -> tải Tầng 3 -> gửi list duyệt Telegram)
python -m douyin.src.cli run-cycle --window hourly --alert-cookie

# Chạy riêng từng bước
python -m douyin.src.cli crawl --kind hourly --download-shortlist --send-review
python -m douyin.src.cli approval-poll
python -m douyin.src.cli run-approved
python -m douyin.src.cli report --window daily
python -m douyin.src.cli report --window weekly
```

## 5. Chạy bộ kiểm thử tự động

```sh
.venv/bin/python -m unittest discover -s douyin/tests -v
```
