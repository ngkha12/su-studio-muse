# Hướng Dẫn Dùng Muse AI Điều Khiển Su Studio v3 (Headless Flow A — 100% Ảnh Chụp DOM Thật Từ Threads)

**Kiến trúc Su Studio v3 (Flow A):**
- **Muse AI là Biên Tập Chính**: nhận pool comment raw từ bước `scrape`, chọn 6 comment hay nhất, biên tập `tts_text`, chọn giọng đọc, biểu cảm, SFX, thời lượng từng ảnh trong bài, tốc độ đọc, nhạc nền và khung cảnh Việt Nam.
- **Su Studio là Máy Render Headless Thuần Túy**:
  - **100% ảnh chụp màn hình DOM thật từ Meta Threads Dark Mode** (avatar thật, badge/like thật, bố cục thật — đã loại bỏ hoàn toàn thẻ tự dựng HTML/CSS).
  - Không gọi bất kỳ API AI trung gian nào, không lọc hay sửa ngược chỉ đạo của Muse AI.
  - Animation xếp hàng thẻ `card_stack` (spring mượt, thẻ mới sáng ở trước, thẻ cũ thật lùi ra sau phủ tối), chỉ dùng SFX biểu cảm (bỏ ảnh meme), nhạc nền remix Việt chạy từ đầu track đến hết video (fade out cuối), nền Việt Nam 9:16 nét không làm mờ.

---

## Bước 1: Secrets GitHub Actions (`ngkha12/su-studio-muse`)
- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`
- `THREADS_STATE_JSON` (cookie phiên đăng nhập Threads để cào sâu và chụp DOM thật không bị Login Wall)

---

## Bước 2: Quy Trình 2 Nhịp Flow A (Chỉ 1 Trường JSON `payload` Duy Nhất)

### Nhịp 1 — `mode: "scrape"` (Cào chữ & metadata sâu ~10s, không chụp ảnh thừa)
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
Khi chạy xong, tải `https://github.com/ngkha12/su-studio-muse/releases/download/muse-renders/manifest_<RUN_ID>.json` để đọc:
- `op_post`: `{username, display_name, text, likes_str, likes_count, image_urls, permalink}`
- `author_chain`: chuỗi bài nối của chủ tus (trống khi `skip_author_chain: true`)
- `comments_pool`: toàn bộ bình luận cấp 1 raw kèm `likes_count`, `permalink` (khóa định danh chính xác 100% khi chụp DOM ở nhịp 2!), `image_urls`
- `catalog`: danh sách đầy đủ `voices`, `sfx`, `bgm_tracks`, `bg_categories`, `emotions`

---

### Nhịp 2 — `mode: "storyboard"` (Chụp DOM thật đúng các thẻ Muse chọn & Render MP4)
Su Studio mở `threads_url`, **chụp màn hình DOM thật ngay trong từng nhịp cuộn** cho đúng từng thẻ trong mảng `cards` (khớp ưu tiên `permalink` → `username` + `text` → `username`), rồi áp toàn bộ cấu hình biên tập sâu của Muse AI để render:
```json
{
  "event_type": "muse_produce",
  "client_payload": {
    "payload": {
      "mode": "storyboard",
      "threads_url": "https://www.threads.com/@user/post/...",
      "skip_author_chain": true,
      "bg_category": "saigon_street",
      "bg_dim": 0.24,
      "bgm_track": "em_da_biet_x_khong_sao_ma_em_day_roi_remix",
      "bgm_volume": 0.11,
      "bgm_fade_out_sec": 2.0,
      "voice_speed": "1.2x",
      "transition": "card_stack",
      "transition_duration": 0.42,
      "cards": [
        {
          "type": "op",
          "username": "chu_tus",
          "display_name": "Chủ Tus",
          "permalink": "/@chu_tus/post/...",
          "tts_text": "Text Muse đã chuẩn hóa để TTS đọc mượt...",
          "voice": "nu_ke_chuyen",
          "emotion": "shock",
          "sfx": "omg",
          "image_url": "https://...",
          "image_duration": 3.5,
          "image_screentime": "long"
        },
        {
          "type": "comment",
          "username": "ban_a",
          "display_name": "Bạn A",
          "permalink": "/@ban_a/post/...",
          "text": "Đoạn đầu câu gốc (tùy chọn để khớp nếu không có permalink)",
          "tts_text": "Quay xe khét lẹt vậy trời ơi!",
          "voice": "khua_tau_hai",
          "voice_speed": "1.25x",
          "emotion": "laugh",
          "sfx": "oi_zoi_oi",
          "sfx_volume": 1.0,
          "pause_after": 0.25,
          "image_url": "",
          "image_screentime": "normal"
        }
      ]
    }
  }
}
```

---

## Bảng Tham Số Can Thiệp Sâu (Headless 100%)

### 1. Tham số cấp toàn video (`payload`)
- `mode`: `"scrape"` | `"storyboard"`
- `threads_url`: link bài Threads (bắt buộc để chụp DOM thật)
- `skip_author_chain`: `true`/`false` (bỏ thẻ quảng cáo/ghim nối tiếp của chủ bài)
- `bg_category`: `"saigon_street"` | `"hanoi_street"` | `"vn_nature"` | `"random"` (thêm `bg_file`, `bg_dim` mặc định `0.24`, `bg_speed` mặc định `1.0`, `bg_zoom`)
- `bgm_track`: tên nhạc nền Việt (mặc định chạy từ `t=0` tới hết video + fade out cuối); `"none"` = tắt nhạc. Có thể chỉnh `bgm_volume` (`0.0..0.45`, mặc định `0.11`), `bgm_start_sec` (`0.0`), `bgm_fade_out_sec` (`2.0`)
- `voice_speed`: mặc định `"1.2x"` (`"1.0x"`, `"1.15x"`, `"1.2x"`, `"1.35x"`, `"natural"`), `tts_volume` (`0.0..1.5`, mặc định `1.0`), `sfx_volume` (`0.0..1.5`, mặc định `1.0` — cả giọng dub và SFX meme đều tự động EQ + chuẩn hóa âm lượng `-16 LUFS` ngang nhau, phát nối tiếp dứt hẳn trước khi sang comment sau)
- `transition`: `"card_stack"` (mặc định — hỗ trợ alias `"stack"`, `"queue"`) | `"cut"`, `transition_duration` (`0.18..0.90s`, mặc định `0.42s`), `card_y_offset` (`160..780`, mặc định `460`)
- **Phụ đề động 1 hàng nhảy bounce & nhận diện màu nền (`subtitle_*`)**:
  - `subtitle_enabled`: `true` (mặc định) | `false` — phụ đề to 1 hàng ở vùng dưới (`y=1520`), tự tách cụm 2–4 từ không xuống dòng, từng từ nhảy bounce spring & đổi màu đồng bộ mili-giây theo tiếng dub Edge-TTS (`WordBoundary`)
  - `subtitle_palette`: `"auto"` (mặc định — tự lấy mẫu khung nền thực tế tại dải đặt phụ đề, đo độ chói WCAG 2.1 + sắc độ Hue chủ đạo + độ nhiễu để chọn cặp màu tương phản cao nhất không bị chìm), hoặc ghi đè bằng preset: `neon_yellow_dark`, `electric_cyan_warm`, `coral_punch_nature`, `lime_pop_warm`, `sunset_orange_cool`, `mint_neon_dark`, `ink_vermilion_light`
  - `subtitle_base_color`, `subtitle_active_color`, `subtitle_stroke_color`: mã hex tùy chỉnh nếu Muse muốn tự phối màu (vd `"#FFFFFF"`, `"#00F0FF"`, `"#0B0D14"`)
  - `subtitle_font_size` (`46..104`, mặc định `74`), `subtitle_y` (`1220..1720`, mặc định `1520`), `subtitle_max_words` (`2..6`, mặc định `4`), `subtitle_bounce_scale` (`1.05..1.35`, mặc định `1.22`)
- `show_post_images`: `true`/`false`, `post_image_duration` (`2.0s`), `post_image_long_duration` (`4.0s`), `post_image_sfx`
- `max_comments`: số comment tối đa khi `mode: "scrape"` (`40`, hoặc `0` = không giới hạn), `scroll_rounds`, `exclude_sfx`, `custom_caption`, `send_telegram`, `publish_note`

### 2. Tham số can thiệp sâu từng thẻ (`cards[]`)
- Định danh chụp DOM thật: `type` (`"op"` | `"comment"` | `"author_chain"`), `username`, `display_name`, `permalink` (khuyến nghị truyền từ `manifest` bước `scrape` để khớp 100%), `text`/`match_text`
- Giọng & nhịp đọc riêng thẻ: `tts_text`, `voice`, `voice_speed` (tốc độ riêng thẻ), `pause_after` (giây nghỉ sau thẻ), `min_duration` (thời lượng tối thiểu của thẻ)
- Phụ đề động riêng thẻ (Muse AI biên tập trực tiếp): `subtitle_text` (câu phụ đề riêng cho thẻ — để trống tự lấy `tts_text`), `show_subtitle` (`true`/`false`), `subtitle_active_color` (mã hex highlight nhấn mạnh riêng thẻ đó)
- Biểu cảm & SFX: `emotion`, `sfx` (để trống `""` = không SFX), `sfx_volume` (âm lượng riêng thẻ)
- Can thiệp sâu ảnh trong bài/comment:
  - `show_images`: `true`/`false` (tắt/bật ảnh riêng cho thẻ đó)
  - `image_url` / `image_urls`: link ảnh muốn hiển thị (hoặc đặt `include_scraped_images: true` để tự lấy ảnh đính kèm cào được từ DOM thẻ đó)
  - `image_duration` (alias `image_sec` / `image_seconds`): **số giây cụ thể** ảnh hiển thị (vd `3.5`, `5.0`, `1.8` — ưu tiên cao nhất!)
  - `image_durations`: mảng số giây riêng từng ảnh nếu thẻ có nhiều ảnh (vd `[2.5, 4.5]`)
  - `image_screentime`: `"normal"` (`2.0s`) hoặc `"long"` (`4.0s`, dùng khi không đặt `image_duration` bằng số cụ thể)
  - `image_sfx`: SFX riêng khi bật ảnh đính kèm của thẻ
  - `image_tts_text` (alias `image_dub`, `preview_dub`) hoặc mảng `image_tts_texts` / `image_dubs`: **tiếng dub tùy chọn** đọc khi ảnh preview hiện lên (để trống = ảnh hiện im lặng; có dub thì ảnh tự kéo dài đủ để đọc hết câu + chạy phụ đề động, không cắt ngang hay chồng sang thẻ sau)
  - `image_voice`, `image_voice_speed`, `image_subtitle_text` / `image_subtitle_texts`: tùy chọn giọng đọc, tốc độ và câu phụ đề riêng cho ảnh preview (trống = tự dùng giọng/tốc độ của thẻ cha)

### 3. 6 Giọng Đọc (`voice`), Kho SFX Biểu Cảm & 2 Track Nhạc Nền Việt
- **6 Giọng**: `nam_hong_bien`, `nu_ke_chuyen`, `chi_google_speed`, `ba_hang_xom`, `khua_tau_hai`, `ong_chu_tram_cam`, `no_tts`
- **SFX meme Việt Nam** (gõ có dấu hoặc không dấu đều khớp): `ối zồi ôi` (`oi_zoi_oi`), `trời ơi` (`troi_oi`), `cái gì dậy` (`cai_gi_day`), `cái quần què` (`cai_quan_que`), `còn cái nịt` (`con_cai_nit`), `ảo thật đấy` (`ao_that_day`), `trời ơi khoan` (`troi_oi_khoan_haha`), `chết chị linda` (`chet_chi_linda`)
- **SFX biểu cảm quốc tế**: `omg`, `slap`, `bonk`, `huh`, `fahhh`, `vine_boom`, `bruh`, `record_scratch`, `drum_sting`, `nani`, `oof`, `metal_pipe`, `sheesh`, `airhorn`, `quack`, `emotional_damage`, `sad_violin`, `cricket`, `crow_caw`, `dun_dun_dun`, `what_the_hell`, `laugh_meme`, `wheeze_laugh`, `happy_cat`, `yippee`, `anime_wow`, `lets_go`, `among_us`, `windows_xp_error`, `fart_reverb`, `robert_weide`, `to_be_continued`, `spongebob_fail`, `boom_slap_bonk`
- **2 Track nhạc Việt (`bgm_track`)**:
  - `em_da_biet_x_khong_sao_ma_em_day_roi_remix` — Em Đã Biết x Không Sao Mà Em Đây Rồi (Zoanh x Rion Remix)
  - `roi_em_se_gap_mot_chang_trai_khac_remix` — Rồi Em Sẽ Gặp Một Chàng Trai Khác (Truongnguyen Remix)
