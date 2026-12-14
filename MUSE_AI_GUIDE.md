# Hướng Dẫn Dùng Muse AI Điều Khiển Su Studio v3 (Máy Render Thuần Túy — 0đ GitHub Actions)

**Kiến trúc Su Studio v3:**
- **Muse AI là Biên Tập Chính**: đọc bài Threads từ pool raw, chọn 6 comment hay nhất, tự chuẩn hóa `tts_text`, chọn giọng đọc, biểu cảm, SFX, nhạc nền và khung cảnh Việt Nam cho từng thẻ.
- **Su Studio là Máy Render Thuần Túy**: không gọi bất kỳ API AI trung gian nào, không tự ý lọc bỏ hay ghi đè quyết định của Muse AI, chỉ cào sâu raw và render MP4 9:16 với animation xếp hàng thẻ (`card_stack`), SFX biểu cảm Việt, nhạc nền remix Việt chạy từ đầu tới cuối (fade out cuối) và nền khung cảnh Việt Nam sắc nét không làm mờ.

---

## Bước 1: Cài Đặt & Đẩy Repo Lên GitHub Actions (0đ)
```bash
cd /Users/nguyennguyenkha/Documents/titkok
./setup_github.sh su-studio-muse --public
```
- Secrets cần có trên GitHub Actions (`ngkha12/su-studio-muse`):
  - `TELEGRAM_BOT_TOKEN`
  - `TELEGRAM_CHAT_ID`
  - `THREADS_STATE_JSON` (nạp từ `storage/auth/threads_state.json` để cào sâu comment không dính login wall)

---

## Bước 2: Quy Trình 2 Nhịp Cho Muse AI (Chỉ 1 Trường JSON `payload` Duy Nhất)

> **Lưu ý GitHub API:** Luôn bọc toàn bộ cấu hình bên trong **1 trường duy nhất `client_payload.payload`** để không bao giờ đụng giới hạn 10 thuộc tính cấp cao của GitHub API.

### Nhịp 1 — Cào pool comment raw sâu (`mode: "scrape"`)
Gọi `POST https://api.github.com/repos/ngkha12/su-studio-muse/dispatches`:
```json
{
  "event_type": "muse_produce",
  "client_payload": {
    "payload": {
      "mode": "scrape",
      "threads_url": "https://www.threads.com/@user/post/...",
      "max_comments": 40,
      "skip_author_chain": true
    }
  }
}
```
Khi workflow chạy xong (~40s), tải `https://github.com/ngkha12/su-studio-muse/releases/download/muse-renders/manifest_<RUN_ID>.json` để đọc:
- `op_post`: bài chủ tus (gồm `username`, `display_name`, `text`, `likes_str`, `likes_count`, `image_urls`)
- `author_chain`: các bài nối của chủ tus (trống nếu `skip_author_chain: true`)
- `comments_pool`: toàn bộ bình luận cấp 1 raw (không lọc AI) kèm `likes_count`, `display_name`, `image_urls`
- `catalog`: danh sách đầy đủ `voices`, `sfx`, `bgm_tracks`, `bg_categories` hợp lệ hiện có trong kho

---

### Nhịp 2 — Muse AI Biên Tập & Gửi Storyboard Để Render (`mode: "storyboard"`)
Su Studio **KHÔNG cào lại Threads** — nhận thẳng mảng `cards` Muse đã biên tập và render MP4 9:16:
```json
{
  "event_type": "muse_produce",
  "client_payload": {
    "payload": {
      "mode": "storyboard",
      "threads_url": "https://www.threads.com/@user/post/...",
      "skip_author_chain": true,
      "bg_category": "saigon_street",
      "bgm_track": "em_da_biet_x_khong_sao_ma_em_day_roi_remix",
      "voice_speed": "1.2x",
      "transition": "card_stack",
      "cards": [
        {
          "type": "op",
          "username": "chu_tus",
          "display_name": "Chủ Tus",
          "tts_text": "Mọi người ơi nghe câu chuyện này mà tỉnh cả người luôn...",
          "voice": "nu_ke_chuyen",
          "emotion": "shock",
          "sfx": "oi_zoi_oi",
          "image_url": "",
          "image_screentime": "normal"
        },
        {
          "type": "comment",
          "username": "ban_a",
          "display_name": "Bạn A",
          "tts_text": "Quay xe khét lẹt vậy trời ơi!",
          "voice": "khua_tau_hai",
          "emotion": "laugh",
          "sfx": "fahhh",
          "image_url": "",
          "image_screentime": "normal"
        },
        {
          "type": "comment",
          "username": "ban_b",
          "display_name": "Bạn B",
          "tts_text": "Đọc xong ảnh tin nhắn mà cạn lời luôn đó.",
          "voice": "chi_google_speed",
          "emotion": "cringe",
          "sfx": "record_scratch",
          "image_url": "https://...",
          "image_screentime": "long"
        }
      ]
    }
  }
}
```

---

## Bảng Tra Cứu Tham Số & Tài Nguyên Cho Muse AI

### 1. Bộ tham số cấp cao trong `payload`
- `mode`: `"storyboard"` (render thẻ có sẵn) hoặc `"scrape"` (cào sâu pool raw)
- `threads_url`: link bài viết Threads
- `cards`: mảng thẻ theo đúng thứ tự xuất hiện (`type`: `"op"` | `"comment"`, `username`, `display_name`, `tts_text`, `display_text` tùy chọn, `voice`, `emotion`, `sfx` có thể trống, `image_url` có thể trống, `image_screentime`: `"normal"` = 2.0s | `"long"` = 4.0s cho ảnh nhiều chữ)
- `skip_author_chain`: `true` / `false` (bỏ thẻ quảng cáo/ghim nối tiếp của chủ tus)
- `bg_category`: `"saigon_street"` | `"hanoi_street"` | `"vn_nature"` | `"random"` (nền Việt Nam 9:16 sắc nét, không làm mờ, chỉ phủ tối nhẹ)
- `bgm_track`: tên bản nhạc nền Việt (chạy từ đầu track tới hết video, fade out cuối; để trống = random nhạc Việt; `"none"` = tắt nhạc)
- `voice_speed`: tốc độ đọc, mặc định `"1.2x"` (hỗ trợ `"1.0x"`, `"1.15x"`, `"1.2x"`, `"1.35x"`, `"natural"`)
- `transition`: `"card_stack"` (animation xếp hàng thẻ mới nổi phía trước, thẻ cũ lùi sau phủ tối mượt có độ nảy) hoặc `"cut"`
- `max_comments`: số comment tối đa khi `mode: "scrape"` (mặc định `40`, đặt `0` để cào toàn bộ)

### 2. 6 Giọng Đọc Miễn Phí (`voice`)
- `nam_hong_bien` — Thanh Niên Hóng Biến
- `nu_ke_chuyen` — Chị Đẹp Kể Phốt
- `chi_google_speed` — Chị Google Vô Tri
- `ba_hang_xom` — Bà Hàng Xóm Xéo Xắt
- `khua_tau_hai` — Khứa Tấu Hài Nhây
- `ong_chu_tram_cam` — Ông Chú Bất Lực
- `no_tts` — Tắt giọng (chỉ SFX)

### 3. Thư Viện SFX Biểu Cảm (`sfx` — chỉ dùng SFX, không ảnh meme)
Hỗ trợ gõ cả tiếng Việt có dấu / không dấu hoặc tên ngắn:
- `omg` (`omg_wow`), `ối zồi ôi` (`oi_zoi_oi`), `slap`, `bonk`, `huh` (`huh_cat`), `fahhh`, `vine_boom`, `bruh`, `trời ơi` (`troi_oi`), `record_scratch`, `drum_sting` (`ba_dum_tss`)
- Bổ sung: `nani`, `oof`, `metal_pipe`, `sheesh`, `airhorn`, `quack`, `emotional_damage`, `sad_violin`, `cricket`, `crow_caw`, `dun_dun_dun`, `what_the_hell`, `laugh_meme`, `wheeze_laugh`, `happy_cat`, `yippee`, `anime_wow`, `lets_go`, `among_us`, `windows_xp_error`, `fart_reverb`, `robert_weide`, `to_be_continued`, `spongebob_fail`
- Chế độ shuffle: `boom_slap_bonk`, `random_meme_sfx`, hoặc để trống `""` nếu thẻ không cần SFX.

### 4. Thư Viện Nhạc Nền Việt (`bgm_track`)
- `em_da_biet_x_khong_sao_ma_em_day_roi_remix` — Em Đã Biết x Không Sao Mà Em Đây Rồi (Zoanh x Rion Remix)
- `roi_em_se_gap_mot_chang_trai_khac_remix` — Rồi Em Sẽ Gặp Một Chàng Trai Khác (Truongnguyen Remix)

### 5. Nhánh Báo Đã Đăng Bài Lên Telegram (`notify_published`)
```json
{
  "event_type": "muse_notify_published",
  "client_payload": {
    "payload": {
      "action": "notify_published",
      "platform": "TikTok",
      "published_url": "https://www.tiktok.com/@.../video/...",
      "threads_url": "https://www.threads.com/@user/post/...",
      "publish_note": "Đã lên sóng lúc 20:00"
    }
  }
}
```
