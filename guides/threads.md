# Threads · M001 · Muse (Director)

[Hướng dẫn chung](../MUSE_AI_GUIDE.md) · [Nhật ký TikTok](../integrations/muse/VIDEO_LOGS.md)

Quét bằng [threads_scrape.json](../examples/threads_scrape.json), chọn thẻ bằng permalink rồi dựng bằng [threads_video.json](../examples/threads_video.json). Su Studio chụp giao diện Threads thật. [Tra cứu media, giọng, phụ đề và hiệu ứng](../MUSE_AI_GUIDE.md#media).

### Nhịp 1 — `mode: "scrape"` (Cào chữ & metadata, không chụp thừa)

```json
{
  "event_type": "muse_produce",
  "client_payload": {
    "payload": {
      "mode": "scrape",
      "threads_url": "https://www.threads.com/@user/post/...",
      "max_comments": 40,
      "scroll_rounds": 24,
      "skip_author_chain": true,
      "send_telegram": false
    }
  }
}
```
- `max_comments`: `0..150` (mặc định `40`; `0` = không giới hạn).
- `scroll_rounds`: `6..40` (mặc định `24`).
- **Manifest trả về:** `op_post`, `author_chain[]`, `comments_pool[]` (kèm `permalink` để khớp 100% ở Nhịp 2), `all_scraped_comments`, `catalog` (`voices`, `sfx`, `bgm_tracks`, `bg_categories`, `emotions`, `transitions`, `subtitle_palettes`).

### Nhịp 2 — `mode: "storyboard"` (Khuyến nghị) & Nhánh `auto_produce`

- Với `mode: "storyboard"`: bắt buộc `threads_url` và mảng `cards[]` theo đúng thứ tự xuất hiện trong video.
- Với nhánh `auto_produce` (bỏ `mode` và không truyền `cards[]`): dùng `threads_url` kèm các bộ lọc `max_comments` (`1..30`, mặc định `6`), `comment_usernames` / `usernames` / `selected_usernames`, `include_usernames` / `pin_usernames`, `exclude_usernames`, `fallback_to_auto_comments` (`false`), `op_override` (object ghi đè OP), `comment_overrides` / `overrides` / `card_overrides` (dict theo username hoặc mảng object có `username`).

## Nhạc nền, ducking ảnh preview, nhịp dừng dub & kết mượt

### Nhạc riêng cho Threads và Reddit (`assets/bgm/social/`)
- `wrong_time_remix` — bản mix của [Phan Bảo](https://vt.tiktok.com/ZSGshgkD1/) cắt sẵn từ 1:30 đến 3:30 (2:00).
- `da_lo_yeu_em_nhieu_1` — bản mix [Đã Lỡ Yêu Em Nhiều](https://vt.tiktok.com/YSJYVpmFQJ/) phần 1, cắt sẵn từ 0:00 đến 1:12 (1:12).
- `da_lo_yeu_em_nhieu_2` — bản mix [Đã Lỡ Yêu Em Nhiều](https://vt.tiktok.com/YSJYVpmFQJ/) phần 2, cắt sẵn từ 1:12 đến 2:18 (1:06).
- `de_danh_khi_thuc_giac` — bản mix [Để Dành Khi Thức Giấc](https://vt.tiktok.com/YSJUF65hut/), cắt sẵn 0:00–2:00 (2:00).
- `xuong_rong` — bản mix [Xương Rồng](https://vt.tiktok.com/YSJASVyN9A/), trọn bản gốc (1:10).

Đặt `"bgm_track"` theo tên bài (ví dụ `"wrong_time_remix"`, `"da_lo_yeu_em_nhieu_1"`, `"da_lo_yeu_em_nhieu_2"`, `"de_danh_khi_thuc_giac"`, `"xuong_rong"`), dùng `bgm_start_sec: 0` để phát từ đầu đoạn, `bgm_volume: 0.1` khi có lời đọc.

### Fade in / Fade out BGM đầu và cuối video
- `bgm_fade_in_sec`: số giây fade-in ở đầu video (`0–10`, mặc định `0.8`, đặt `0` để tắt).
- `bgm_fade_out_sec`: số giây fade-out ở cuối video (`0–10`, mặc định `2.0`, đặt `0` để tắt).

### Ducking BGM thủ công theo sự kiện cho chuỗi preview ảnh
- Trên mỗi thẻ trong `cards[]` (hoặc `op_override` / `comment_overrides`), chỉ cần truyền `image_bgm_volume` (alias `preview_bgm_volume`, từ `0` đến `0.45`) để hạ nhạc cho **cả chuỗi ảnh preview** của thẻ đó.
- Tool tự bắt điểm bắt đầu ảnh đầu tiên và kết thúc ảnh cuối cùng của chuỗi, tự fade vào/ra mượt và **giữ nguyên luồng video không delay**.
- Đoạn preview ngắn không cần ducking thì bỏ qua không truyền. Nếu dùng `cards[].media[]`, vẫn có thể đặt `bgm_volume` riêng trên từng mục ảnh (hoặc để trống để kế thừa `image_bgm_volume` của thẻ).

### Chèn điểm dừng & SFX ngay trong 1 đoạn dub (`[dừng Xs]`, `[sfx: tên]`)
- **Dừng theo giây:** chèn trực tiếp `[dừng 1s]`, `[dừng 1.5s]` (cũng hỗ trợ `[dung ...]`, `[nghỉ ...]`, `[pause ...]`, phạm vi `0.05–10s`) vào đúng vị trí muốn ngắt nhịp trong `tts_text` của thẻ, `image_tts_text` / `image_tts_texts` ảnh preview, hoặc `media[].tts_text`.
  - Ví dụ dub 1 ảnh: `"bích phương [dừng 1s] khá bảnh"` -> đọc `"bích phương"`, dừng đúng 1 giây rồi đọc `"khá bảnh"`.
- **Chèn SFX trực tiếp trong dub (không cần tách sự kiện workaround):** dùng `[sfx: <tên_sfx>]` (tên lấy từ `catalog.sfx` hoặc alias tiếng Việt như `vine_boom`, `bruh`, `bonk`, `pop`, `oi_zoi_oi`, `record_scratch`, `drum_sting`...).
  - Mặc định SFX phát chồng đúng ngay mốc đó để có thể tự phối với `[dừng Xs]`, ví dụ: `"bích phương [sfx: vine_boom] [dừng 1s] khá bảnh"`.
  - Tùy chọn thêm trong thẻ: `, vol=0.8` để chỉnh âm lượng riêng (`0–1.5`), hoặc `, wait` (hoặc `[sfx_wait: ...]`) để giọng đọc tự chờ hết SFX rồi mới đọc tiếp, ví dụ: `"tưởng gì [sfx: drum_sting, wait] ai dè [sfx: bruh, vol=0.9]"`.
  - Nếu SFX nằm ở cuối đoạn dub, thẻ/ảnh tự kéo đủ thời lượng để SFX chạy hết không bị cắt cụt.
- Phụ đề tự động ẩn mọi thẻ `[dừng ...]` và `[sfx: ...]`, đồng thời tự ngắt dòng tại khoảng dừng để không làm lộ vế sau trước khi đọc.

### Chế độ khung thẻ bài viết (`card_mode`: `auto` | `full` | `crop`)
- `card_mode` (đặt ở cấp video hoặc ghi đè riêng trên từng thẻ trong `cards[]`):
  - `"auto"` (**mặc định**): tự động dùng **`full`** (cắt trọn bài tới hết cụm tim/reply, khung giãn theo nội dung, không cắt cụt) cho mọi thẻ thông thường; chỉ dùng **`crop`** (cắt lửng ở `1060px`) khi ngay sau thẻ có đoạn preview ảnh/video.
  - `"full"`: luôn cắt trọn bài (đủ cụm tim/reply, khung giãn theo nội dung và tự co tỷ lệ vừa vùng an toàn nếu bài siêu dài — không bao giờ cắt cụt), kể cả khi thẻ có preview.
  - `"crop"`: ép cắt lửng (chỉ nên dùng trước preview).

### Motion-out mượt cho thẻ cuối, media preview & chế độ Video Loop
- Ở chế độ mặc định `card_stack`, thẻ cuối video có motion-out mượt kiểu Apple/Sonner (thẻ phía sau phủ tối đặc 100% không xuyên nền); **mọi media preview (ảnh và video clip)** dùng chung bóng 2 tầng + viền bắt sáng đồng bộ thẻ Threads với motion vào/ra gọn, dứt khoát (`~0.20s`, không nảy rườm rà; video clip vẫn hỗ trợ `"transition": "cut"`).
- **Chế độ Video Loop (`video_loop`: `true` | `false`, mặc định `false`, alias `seamless_loop`):** khi bật `"video_loop": true`, tool tự crossfade mượt `~0.80s` cuối cảnh nền video về đúng khung hình mở đầu (`t = 0`) để khi TikTok tự phát lặp lại không bị giật/nhảy cảnh (kết hợp sẵn với motion-out thẻ cuối & BGM fade-in/fade-out). Clip đính kèm bật `loop: true` cũng tự động fade nhẹ đầu/cuối tiếng gốc để không bị cụt âm thanh.

## Đọc bài rồi phát video / ảnh preview

Thay URL và permalink bằng dữ liệu thật từ lượt quét. Ví dụ dưới đây dùng nhạc `wrong_time_remix`, fade in/out đầu-cuối, dub có nhịp dừng `[dừng 1s]` + `[sfx: vine_boom]` ngay trong dub ảnh preview kèm ducking BGM, và phát clip video từ bình luận. Bỏ mục `media` nếu thẻ không có media.

```json
{
  "source": "threads", "mode": "storyboard",
  "threads_url": "https://www.threads.com/@user/post/ABC",
  "bgm_track": "wrong_time_remix", "bgm_volume": 0.1,
  "bgm_fade_in_sec": 1.0, "bgm_fade_out_sec": 2.0,
  "send_telegram": false,
  "cards": [
    {"type":"op","permalink":"/@user/post/ABC","tts_text":"Xem kỹ hai tấm ảnh này nhé.",
     "include_scraped_images":true,"image_bgm_volume":0.04,
     "image_tts_texts":["bích phương [sfx: vine_boom] [dừng 1s] khá bảnh",""]},
    {"type":"comment","permalink":"/@reply/post/DEF","tts_text":"Đây là góc quay thứ hai.",
     "media":[{"type":"video","index":0,"play_mode":"clip","start_time":2,"end_time":6}]}
  ]
}
```

Đối chiếu `videos[].contact_sheet` trước khi cắt. Dùng `original_volume: 0` nếu cần tắt tiếng gốc. Với video chỉ có hình, tự viết `tts_text` trên thẻ để giới thiệu.
