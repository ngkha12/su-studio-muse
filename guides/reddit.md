# Reddit · M005 · Broski

[Hướng dẫn chung](../MUSE_AI_GUIDE.md) · [Nhật ký TikTok](../integrations/muse/VIDEO_LOGS.md)

Quét bằng [reddit_scrape.json](../examples/reddit_scrape.json), chọn thẻ bằng permalink, dịch rồi dựng bằng [reddit_live.json](../examples/reddit_live.json). Nếu đã có ảnh chụp thật, dùng [reddit.json](../examples/reddit.json). [Tra cứu media, giọng và phụ đề](../MUSE_AI_GUIDE.md#media).

## Giữ headline khi dịch

Đọc riêng `op_post.headline` và `op_post.body` trong manifest sau khi quét.

**Bài có cả tiêu đề và thân bài cần đủ hai phần trong `translation`.** Dòng đầu thay tiêu đề. Phần sau `\n` thay thân bài. Nếu chỉ gửi một dòng dịch phần thân, dòng đó sẽ chiếm vị trí tiêu đề và thân bài bị ẩn.

- **Chỉ dịch thân bài** — chép nguyên headline vào dòng đầu, thêm `\n` rồi viết bản dịch. Đặt `tts_text` riêng nếu không muốn đọc headline tiếng Anh.
- **Dịch cả hai** — viết tiêu đề tiếng Việt ở dòng đầu rồi đến `\n` và thân bài. Muốn chỉ dịch tiêu đề thì chép lại nguyên thân bài sau `\n`.
- **Bài chỉ có headline** — dịch một dòng. Bình luận cũng chỉ cần nội dung dịch.
- **Chỉ dub** — đặt `text_mode: "original"` và viết `tts_text`. Chữ trên bài giữ nguyên.
- **Ảnh chụp** — đặt `text_box` vào phần thân sau khi crop. Đừng phủ lên tiêu đề.

Ví dụ cho bài có headline “Why did you leave?” và có đoạn thân. Giữ nguyên headline, đọc tiếng Việt rồi phát một đoạn liên tục từ video đầu tiên nếu `videos[0]` có ít nhất 8 giây.

```json
{
  "type": "op",
  "text_mode": "replace",
  "translation": "Why did you leave?\nTôi đã làm ở đó 5 năm trước khi quyết định nghỉ.",
  "tts_text": "Tôi đã làm ở đó 5 năm trước khi quyết định nghỉ.",
  "media": [{"type":"video","index":0,"play_mode":"clip","start_time":2,"end_time":8}]
}
```

Nếu video dọc làm thẻ quá cao, Su Studio tạm ẩn trình phát lúc chụp DOM và phát video riêng sau lời đọc.

Đặt thẻ trên vào `cards[]` và thêm `permalink` từ manifest. Để phát trọn video dùng `{"type":"video","index":0,"play_mode":"full"}`. Với screenshot, chỉ định thêm `url` vì không có DOM để tìm video.

**Nhạc riêng cho Threads và Reddit** — toàn bộ kho nhạc `assets/bgm/` đã được equalize đồng đều `-16.0 LUFS` theo chuẩn *Em Đã Biết* (biên tập không cần cân âm lượng từng bài). Đặt `"bgm_track"` với một trong các bản mix tại `assets/bgm/social/`: `wrong_time_remix` (2:00, [Phan Bảo](https://vt.tiktok.com/ZSGshgkD1/) cắt 1:30–3:30), `da_lo_yeu_em_nhieu_1` (1:12, [Đã Lỡ Yêu Em Nhiều](https://vt.tiktok.com/YSJYVpmFQJ/) 0:00–1:12), `da_lo_yeu_em_nhieu_2` (1:06, 1:12–2:18), `de_danh_khi_thuc_giac` (2:00, [Để Dành Khi Thức Giấc](https://vt.tiktok.com/YSJUF65hut/)), hoặc `xuong_rong` (1:10, [Xương Rồng](https://vt.tiktok.com/YSJASVyN9A/)). Dùng `bgm_start_sec: 0` để phát từ đầu đoạn, `bgm_volume` mặc định `0.1` khi có lời đọc, `image_bgm_volume: 0.35` cho chuỗi preview ảnh, và chỉnh `bgm_fade_in_sec` / `bgm_fade_out_sec` để fade đầu-cuối video. Hỗ trợ chèn nhịp dừng `[dừng Xs]` và SFX trực tiếp `[sfx: tên_sfx]` (tùy chọn `, vol=...`, `, wait`) ngay trong `tts_text` (vd `bích phương [sfx: vine_boom] [dừng 1s] khá bảnh`).

<details>
<summary>Kiểm tra hoặc đăng nhập phiên Reddit</summary>

### Nhịp 0 — `mode: "login"` (Kiểm tra / đăng nhập phiên Reddit)

Xem [examples/reddit_login.json](../examples/reddit_login.json):
```json
{
  "source": "reddit",
  "mode": "login",
  "renew": false,
  "send_telegram": false
}
```
- **Trên máy cá nhân:** mở cửa sổ đăng nhập Reddit nếu chưa có phiên hoặc đặt `"renew": true`; lưu cookie Reddit vào `storage/auth/reddit_state.json`.
- **Trên GitHub Actions:** chỉ kiểm tra phiên từ Secret `REDDIT_STATE_JSON` (không thể mở form đăng nhập trên runner).
- **Manifest thành công:** `{"source": "reddit", "mode": "login", "logged_in": true}`.

</details>

### Nhịp 1 — `mode: "scrape"` (Quét bài gốc & bình luận cấp 1)

Xem [examples/reddit_scrape.json](../examples/reddit_scrape.json):
```json
{
  "source": "reddit",
  "mode": "scrape",
  "reddit_url": "https://www.reddit.com/r/AskReddit/comments/1n25w61/how_do_you_manage_the_chaos_of_multiple_reddit/",
  "max_comments": 20,
  "scroll_rounds": 16,
  "send_telegram": false
}
```
- `reddit_url` (bắt buộc): phải thuộc `reddit.com`, `www.reddit.com`, `old.reddit.com` hoặc `m.reddit.com` và khớp đường dẫn `/(r/<sub/>)?comments/<id>/...`.
- `max_comments`: `0..150` (mặc định `40`; `0` = lấy tới 150).
- `scroll_rounds`: `6..40` (mặc định `24`).
- **Manifest trả về:** `op_post`, `comments_pool[]` (mỗi phần tử có `index`, `type`, `username`, `display_name`, `text`, `likes_str`, `likes_count`, `image_urls`, `permalink`), `subreddit`, `total_comments_scraped`, `catalog` (toàn bộ giọng, SFX, BGM, nền, biểu cảm, bảng màu phụ đề).

### Nhịp 2 — `mode: "storyboard"` (Dựng video từ DOM thật hoặc Ảnh chụp thật)

- **Chế độ A — Chụp DOM Reddit thật** (xem [examples/reddit_live.json](../examples/reddit_live.json)):
  - Truyền `source: "reddit"`, `mode: "storyboard"`, `reddit_url`, `scroll_rounds` (`8..45`, mặc định `28`) và mảng `cards[]`.
  - Định danh mỗi thẻ trong `cards[]`: ưu tiên `permalink` từ manifest bước `scrape`; có thể dùng `username` + `match_text` (hoặc `text`) nhưng **phải khớp duy nhất 1 bình luận** (không khớp hoặc trùng nhiều hơn 1 sẽ dừng báo lỗi).
  - Chế độ chữ `text_mode` (đặt chung toàn video hoặc ghi đè trên từng thẻ, mặc định `"auto"`):
    - `"original"`: giữ nguyên chữ gốc trên Reddit.
    - `"replace"`: **bắt buộc** có `translation` (hoặc `display_text`) để thay chữ ngay trong DOM thật nền trắng trước khi chụp (không đăng/sửa bài thật trên Reddit). Với bài gốc (`type: "op"`) có cả tiêu đề và thân bài, dòng đầu trước `\n` là tiêu đề, phần sau `\n` là thân bài.
    - `"auto"`: chỉ thay chữ nếu thẻ có `translation`/`display_text`, không có thì giữ nguyên.
  - Nếu `tts_text` bỏ trống khi `text_mode` thay chữ, Su Studio tự lấy `translation` làm lời đọc; `subtitle_text` mặc định lấy `tts_text`.
- **Chế độ B — Dùng ảnh chụp Reddit thật** (khi bị chặn mạng hoặc dùng ảnh có sẵn, xem [examples/reddit.json](../examples/reddit.json)):
  - Đặt `screenshot` ở cấp video hoặc từng thẻ: nhận tên tệp trong `assets/reddit/` (`.png`, `.jpg`, `.jpeg`, `.webp`) **hoặc** URL HTTPS từ đúng 3 host được phép: `i.redd.it`, `preview.redd.it`, `img.buzzfeed.com` (ảnh tối đa 20 triệu pixel).
  - **Bắt buộc** trên mỗi thẻ: `username` (tự bỏ tiền tố `u/` nếu có) và `text` gốc.
  - `crop` (tùy chọn): `[left, top, right, bottom]` theo pixel trên ảnh gốc để cắt 1 thẻ.
  - `text_box` (bắt buộc khi `text_mode` là `replace` hoặc `auto` có `translation`): `[left, top, right, bottom]` theo pixel **sau khi `crop`**, phải nằm trên nền sáng đồng màu (RGB tối thiểu `210` tại góc trên trái `(left, top)`).
  - `font_size` (tùy chọn, tối đa `160`): cỡ chữ khởi điểm khi vẽ đè bản dịch; Su Studio tự thu nhỏ để vừa khung, nếu không vừa sẽ dừng báo lỗi để Muse rút ngắn hoặc tách thẻ.
  - Tùy chọn thêm trên thẻ ảnh chụp: `subreddit`, `likes_count`, `likes_str`.

- **Lưu ý giới hạn chiều cao thẻ:** thẻ quá cao (khi quy đổi về chiều rộng `< 610px` trong giới hạn `max_height`) sẽ báo lỗi — chia bài dài thành nhiều thẻ cùng `permalink` với từng đoạn ngắn.
