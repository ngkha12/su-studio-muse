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

## Đọc bài rồi phát video

**Nhạc riêng cho Threads và Reddit** — đặt `"bgm_track": "phan_bao_remix"` trong payload. Bản mix của [Phan Bảo](https://vt.tiktok.com/ZSGshgkD1/) đã cắt sẵn từ 1:30 đến 3:30. Dùng `bgm_start_sec: 0` để phát từ đầu đoạn, `bgm_volume: 0.1` khi có lời đọc, và chỉnh `bgm_fade_in_sec` / `bgm_fade_out_sec` (giây) để fade in/out nhạc ở đầu và cuối video.

**Ducking BGM thủ công cho chuỗi preview ảnh** — trên mỗi thẻ trong `cards[]` (hoặc `op_override` / `comment_overrides`), chỉ cần truyền `image_bgm_volume` (alias `preview_bgm_volume`, từ `0` đến `0.45`) để hạ nhạc cho **cả chuỗi ảnh preview** của thẻ đó; tool tự bắt điểm đầu/cuối chuỗi preview, tự fade vào/ra mượt và giữ nguyên luồng video không delay. Với đoạn preview ngắn không cần ducking thì bỏ qua không truyền trường này. Thẻ cuối video trong chế độ `card_stack` tự động có motion-out mượt thay vì hard cut.

Thay URL và permalink bằng dữ liệu thật từ lượt quét. Ví dụ dưới đây phát toàn bộ video đầu tiên sau lời đọc của bài chính. Sau đó đọc bình luận và phát giây 2–6 của video đầu tiên **thuộc bình luận đó**. Bỏ mục media nếu thẻ không có video.

```json
{
  "source": "threads", "mode": "storyboard",
  "threads_url": "https://www.threads.com/@user/post/ABC",
  "send_telegram": false,
  "cards": [
    {"type":"op","permalink":"/@user/post/ABC","tts_text":"Xem kỹ đoạn này nhé.",
     "media":[{"type":"video","index":0,"play_mode":"full"}]},
    {"type":"comment","permalink":"/@reply/post/DEF","tts_text":"Đây là góc quay thứ hai.",
     "media":[{"type":"video","index":0,"play_mode":"clip","start_time":2,"end_time":6}]}
  ]
}
```

Đối chiếu `videos[].contact_sheet` trước khi cắt. Dùng `original_volume: 0` nếu cần tắt tiếng gốc. Với video chỉ có hình, tự viết `tts_text` trên thẻ để giới thiệu.
