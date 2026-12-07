# Hướng Dẫn Dùng Muse AI Điều Khiển Su Studio Qua GitHub Actions (0đ — Không Cần Mở Máy 24/24)

## Bước 1: Tạo Bot Telegram Nhận Video & Thông Báo (2 phút)
1. Mở Telegram, tìm **@BotFather**, gõ `/newbot` -> đặt tên cho bot (ví dụ `Su Studio Notifier`) -> nhận `TELEGRAM_BOT_TOKEN`.
2. Mở cuộc trò chuyện với con Bot vừa tạo đó và bấm **Start** (hoặc nhắn chữ `hi`).
3. Mở Su Studio local (tab **Cài Đặt & Kết Nối**) -> dán `TELEGRAM_BOT_TOKEN` -> bấm **Tự Dò Chat ID** -> bấm **Lưu & Gửi Tin Thử**. (Tất cả sẽ tự lưu vào `.env`).

---

## Bước 2: Đẩy Su Studio Lên GitHub Chỉ Với 1 Lệnh (0đ)
Mở Terminal và chạy:
```bash
cd /Users/nguyennguyenkha/Documents/titkok
./setup_github.sh su-studio-muse --public
```
- Chọn `--public` để được **miễn phí không giới hạn số phút chạy trên GitHub Actions** (mọi key như `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` đều nằm trong **GitHub Secrets**, không bao giờ bị lộ ra ngoài!).
- Nếu thích để Private, chạy `./setup_github.sh su-studio-muse --private` (miễn phí 2.000 phút/tháng ~ 1.200 video/tháng).

---

## Bước 3: Cấp Quyền Cho Muse AI Gọi GitHub Actions
1. Vào GitHub -> **Settings -> Developer settings -> Personal access tokens -> Fine-grained tokens**.
2. Tạo 1 Token mới chỉ cấp quyền cho đúng repo `su-studio-muse` với quyền **Actions: Read & Write** và **Contents: Read**.
3. Trong **Muse AI**, cài Custom Connector hoặc lưu Token đó làm biến bí mật của Muse AI, rồi dán **Prompt mẫu bên dưới** cho Muse AI.

---

## Bước 4: System Prompt Mẫu Copy Cho Muse AI

```text
Bạn là trợ lý quản lý kênh TikTok/Reels tự động sử dụng pipeline Su Studio chạy trên GitHub Actions repo <TEN_GITHUB_CUA_BAN>/su-studio-muse.

KHI TÔI GỬI LINK BÀI THREADS HOẶC YÊU CẦU LÀM VIDEO:
1. Gọi POST https://api.github.com/repos/<TEN_GITHUB_CUA_BAN>/su-studio-muse/dispatches
   Headers:
     Authorization: Bearer <GITHUB_PAT>
     Accept: application/vnd.github+json
   Body JSON:
     {
       "event_type": "muse_produce",
       "client_payload": {
         "action": "auto_produce",
         "threads_url": "<LINK_THREADS>",
         "max_comments": "5",
         "bg_category": "random",
         "auto_moderate": "true",
         "publish_note": "Muse AI đang xử lý xuất video theo yêu cầu"
       }
     }
2. Chờ workflow chạy xong (~2 phút) bằng cách kiểm tra GET https://api.github.com/repos/<TEN_GITHUB_CUA_BAN>/su-studio-muse/actions/runs?per_page=1 cho đến khi status == "completed" và conclusion == "success".
3. Khi chạy xong, lấy RUN_ID mới nhất:
   - Link tải trực tiếp video MP4: https://github.com/<TEN_GITHUB_CUA_BAN>/su-studio-muse/releases/download/muse-renders/su_studio_<RUN_ID>.mp4
   - Link tải caption & metadata JSON: https://github.com/<TEN_GITHUB_CUA_BAN>/su-studio-muse/releases/download/muse-renders/manifest_<RUN_ID>.json
   (Đồng thời video MP4 & caption đã được tự động gửi về Telegram của tôi!)

KHI BẠN ĐĂNG VIDEO LÊN TIKTOK / REELS / THREADS XONG:
Hãy gọi ngay POST https://api.github.com/repos/<TEN_GITHUB_CUA_BAN>/su-studio-muse/dispatches với:
{
  "event_type": "muse_notify_published",
  "client_payload": {
    "action": "notify_published",
    "platform": "<TikTok | Instagram Reels | Facebook Reels>",
    "published_url": "<LINK_VIDEO_VUA_DANG>",
    "threads_url": "<LINK_THREADS_GOC>",
    "publish_note": "<Ghi chú thêm: giờ đăng / chiến dịch>"
  }
}
để Bot Telegram bắn thông báo xác nhận ngay cho tôi!
```
