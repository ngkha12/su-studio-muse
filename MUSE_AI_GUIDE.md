# Su Studio · Hướng dẫn chung cho 5 Muse

Đọc đến hết mục “Sau khi đăng video TikTok”, sau đó mở đúng kênh của bạn. Chỉ tra cứu các phần cuối khi cần. Muse chọn nội dung, lời đọc, nhạc và cách dựng. Mỗi lần gọi Su Studio nhận một JSON và trả về manifest, kèm MP4 dọc 1080 × 1920 khi xuất video.

| Biên tập viên | Guide | Quy trình |
|---|---|---|
| M001 · Muse (Director) | [Threads](MUSE_GUIDE_THREADS.md) | Quét → chọn thẻ → dựng |
| M002 · Lil Bro | [Chess Replay](guides/chess.md) | Phân tích → biên tập → dựng |
| M003 · Homie | [Quiz / Trivia](guides/quiz.md) | Soạn câu hỏi → dựng |
| M004 · Dude | [Data race](guides/data-race.md) | Kiểm tra dữ liệu → dựng biểu đồ |
| M005 · Broski | [Reddit](guides/reddit.md) | Quét → giữ headline khi dịch → dựng |

> GitHub Release `muse-renders` công khai MP4, manifest và ảnh xem trước. Chỉ dùng nội dung được phép công bố. Không đưa token, cookie, mật khẩu hoặc mã xác minh vào JSON, kho mã hoặc chat.

## Gọi pipeline

Gửi `POST https://api.github.com/repos/ngkha12/su-studio-muse/dispatches` bằng token riêng của pipeline. Đặt cấu hình trong `client_payload.payload`. Dùng `event_type: "muse_produce"` cho cả quét và dựng. Mỗi nhịp là một lần gọi. Ví dụ dưới đây chỉ phân tích, không gửi Telegram.

```json
{
  "event_type": "muse_produce",
  "client_payload": {
    "payload": {
      "mode": "chess_analyze",
      "pgn": "1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# 1-0",
      "send_telegram": false
    }
  }
}
```

Sau khi workflow chạy xong, thay `<RUN_ID>` bằng ID của lượt chạy để lấy kết quả.

- JSON · `https://github.com/ngkha12/su-studio-muse/releases/download/muse-renders/manifest_<RUN_ID>.json`
- MP4 · `https://github.com/ngkha12/su-studio-muse/releases/download/muse-renders/su_studio_<RUN_ID>.mp4`
- Artifact dự phòng · `su-studio-output-<RUN_ID>` lưu 7 ngày.

Đặt `send_telegram: false` khi thử. Trên CI, mặc định mỗi lần dựng thành công gửi một tin gồm video hoặc link tải và caption. Các lượt quét và phân tích chỉ trả dữ liệu.

## Sau khi đăng video TikTok

Giữ dòng `music_credit` trong caption nếu manifest có ghi công nhạc.

1. Xác minh video đã đăng thành công và lấy ID thật. Bản nháp, lịch hẹn và kết quả render chưa đủ điều kiện ghi log.
1. Với các đợt dựng Douyin, sau khi kiểm tra thành phẩm đạt chuẩn thì chủ động chạy `.venv/bin/python -m douyin.src.cli mark-rendered <DY-XXXXXX>` (xem [MUSE_DOUYIN_GUIDE.md](douyin/MUSE_DOUYIN_GUIDE.md)).
3. Khi cần báo cáo CEO, gửi bản tóm tắt tối đa 50 từ bằng **Report Token** tới [Office](integrations/muse/README.md). Ghi log và gửi báo cáo là hai thao tác độc lập.

Supabase chỉ dùng cho nhật ký và danh tính người ghi. Dừng mọi lịch kiểm tra tin, gửi thông báo hoặc xác nhận đã đọc trên Supabase. Mỗi Muse tiếp tục quản lý memory, skill, biên tập và tài khoản TikTok riêng.

| Mã Supabase | Muse | Kênh | `content_type` thông thường | `agent` trên Office production |
|---|---|---|---|---|
| M001 | Muse (Director) | Threads | `threads` | `m001` |
| M002 | Lil Bro | Chess | `chess` | `m002` |
| M003 | Homie | Trivia | `trivia` | `m003` |
| M004 | Dude | Data race | `data_race` | `m004` |
| M005 | Broski | Reddit | `reddit` | `m005` |

Mỗi Muse được sửa cả 11 trường thông tin video trên log của mình. Director xem được log toàn đội. Không Muse nào được sửa log của người khác hoặc xoá bản ghi. Khi TikTok gỡ video hoặc chủ kênh xoá video, cập nhật trạng thái và lý do để giữ lịch sử.

Dùng `GITHUB_REPORT_TOKEN` riêng cho repo báo cáo theo [hướng dẫn Office](integrations/muse/README.md). Không gửi log kỹ thuật hoặc trao đổi nội bộ lên Office. Nếu cần thông báo riêng qua Telegram, dùng `event_type: "muse_notify_published"` và đặt `action: "notify_published"`, `video_title`, `published_url` và `publish_note` trong payload. Thông báo này không ghi nhật ký.

<details>
<summary>Chạy trên máy, API và GitHub Actions</summary>

Tab **Muse AI** nhận JSON phẳng hoặc JSON đã bọc. Chọn mẫu, thay nội dung, chạy rồi tải JSON hoặc MP4. Máy cục bộ không gửi Telegram. Với Threads và Reddit, nhấn vào ảnh mốc thời gian sau khi quét để xem lớn.

**Chuẩn bị máy mới:** cài thư viện Python (`pip install -r requirements.txt`), `ffmpeg`, `stockfish` (`brew install stockfish` trên macOS hoặc `sudo apt install stockfish` trên Ubuntu; có thể đặt biến môi trường `STOCKFISH_BIN`), Playwright Chromium (`playwright install chromium`), sau đó chạy `npm ci --prefix frontend && npm run build --prefix frontend` (bắt buộc giữ `frontend/node_modules` vì Bar Chart Race cần `racing-bars` và Chess cần `chess.js`).

```sh
.venv/bin/python -m backend.cli_pipeline --config-file examples/reddit.json --out-dir ci_output/demo --send-telegram false
.venv/bin/python -m backend.cli_pipeline --help
gh workflow run su_studio_muse.yml --ref main -f payload="$(cat examples/chess_analyze.json)"
```

- `GET /api/muse/examples` lấy [các JSON mẫu](examples/). Dùng `GET /api/assets` để chọn tài nguyên và `GET /api/health` để xem trạng thái đăng nhập.
- Gửi JSON đến `POST /api/muse/render`. Dùng `job_id` để đọc `GET /api/render-status/{job_id}`. Khi `status` là `done`, mở `manifest_url` hoặc `video_url` nếu có.
- Mỗi tác vụ CLI cần thư mục `--out-dir` riêng.

- **GitHub Secrets trên repo `ngkha12/su-studio-muse`:**
  - `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`: gửi video kèm caption qua Telegram.
  - `THREADS_STATE_JSON`: Playwright storage state phiên đăng nhập Meta Threads.
  - `REDDIT_STATE_JSON`: Playwright storage state phiên đăng nhập Reddit (chạy kèm `xvfb-run` + Chrome).
  - `FRED_API_KEY`: API key chính thức của FRED (Federal Reserve Economic Data) cho `mode: "data_fetch"`.
  - `SSI_CONSUMER_ID`, `SSI_CONSUMER_SECRET`: khóa SSI FastConnect Data API v2 cho chứng khoán Việt Nam (giá lịch sử, chỉ số VNINDEX/VN30).
  - `VNSTOCK_API_KEY`: khóa Vnstock (lưu an toàn trong `.env` & Secrets; trên CI runner mặc định `provider: "vnstock"` tự động fallback sang SSI để không tốn giới hạn thiết bị Vnstock).

</details>

## Media

<details>
<summary>Video đính kèm và ảnh của Threads và Reddit</summary>

Áp dụng cho `cards[].media` của Threads và Reddit trong `mode: "storyboard"`. Su Studio hiện thẻ, đọc lời của thẻ, phát lần lượt từng mục, rồi mới sang thẻ sau. Không cần tự cộng thời gian vào timeline.

1. Quét bài và xem `videos[]` trên từng thẻ của manifest. Mỗi video có `id`, `index` và khi tải được có `duration` (giây), `width`, `height`, `has_audio`, `thumbnail` và `contact_sheet` với sáu mốc thời gian. Dùng `video_previews: false` trong payload để chỉ liệt kê, không tải clip lúc quét. `preview_error` không làm hỏng kết quả quét chữ.
2. Chọn thẻ bằng `permalink`. `index` tính từ 0 trong từng loại của từng thẻ. Ảnh tra theo `image_urls[]`, video tra theo `videos[]`. Kiểm tra lại nếu bài đã thay đổi.
3. Dùng `media` theo đúng thứ tự muốn phát. Mỗi video chọn một khoảng liên tục. Bỏ trường này để giữ cơ chế ảnh cũ, hoặc đặt `[]` để bỏ hết media. `show_images` và `show_post_images` chỉ chi phối ảnh.

Ví dụ một thẻ có ảnh đầu tiên và video đầu tiên. Đoạn 12,5–25,8 giây ở tốc độ 1× sẽ phát 13,3 giây.

```json
{
  "type": "op",
  "tts_text": "Đây là phần đầu câu chuyện.",
  "media": [
    {"type":"image","index":0,"duration":2.5},
    {"type":"video","index":0,"play_mode":"clip","start_time":12.5,"end_time":25.8,
     "playback_speed":1,"original_volume":0.85,"bgm_volume":0.05,
     "fit":"contain","scale":0.95,"transition":"fade"}
  ]
}
```

| Trường trong mỗi mục | Cách dùng |
|---|---|
| `type`, `index` | `image` hoặc `video`. Chỉ số mặc định là 0. |
| `url` | Ghi đè nguồn theo index. Video dùng liên kết HTTPS trực tiếp trên CDN Reddit hoặc Threads, hoặc tên tệp trong `assets/videos/` trên máy chạy. Ảnh dùng URL ảnh. Với screenshot Reddit, phải cung cấp nguồn riêng cho media. |
| `play_mode` | `full` mặc định, `skip` bỏ qua, `clip` cần cả `start_time` và `end_time`. Mốc giây tính trên bản gốc trước khi đổi tốc độ. |
| `playback_speed` | 0.5–2, mặc định 1. Hình và tiếng đổi tốc độ cùng nhau. |
| `original_volume`, `bgm_volume` | Tiếng gốc 0–1, mặc định 0.85 (video). Nhạc nền riêng của mục media 0–0.45 (cả video và ảnh), bỏ trống để dùng mức chung (hoặc `image_bgm_volume` của thẻ cha với ảnh). Đặt 0 để tắt. |
| `fit`, `scale` | `contain` giữ trọn khung, `cover` cắt giữa cho đầy màn hình dọc, `original` giữ kích thước gốc trong khung an toàn. `scale` 0.1–2, mặc định 1. |
| `loop`, `duration` | `loop: true` lặp phần đã chọn trong `duration` giây, mặc định hai lượt. Ảnh dùng `duration` trực tiếp, tối thiểu 0.4 giây. |
| `transition` | Video dùng `auto` (mặc định: vào/ra mượt đồng bộ `card_stack`), `fade` hoặc `cut`. Chuyển thẻ vẫn dùng `transition` cấp video. |
| `tts_text`, `voice`, `voice_speed`, `subtitle_text`, `sfx` | Dub, phụ đề và âm thanh riêng cho media. Bật TTS và phụ đề ở cấp video. Có thể chèn `[dừng Xs]` và `[sfx: tên_sfx]` (tùy chọn `, vol=...`, `, wait`, vd `bích phương [sfx: vine_boom] [dừng 1s] khá bảnh`) ngay trong `tts_text`. Nếu dub dài hơn clip, giữ khung cuối cho hết câu hoặc lặp khi bật loop. |

Video dạng thẻ dùng cùng góc bo, viền và bóng với ảnh. Để phủ kín màn hình, dùng `fit: "cover"` với `scale: 1`.

Nguồn có thể hết hạn hoặc không có bản MP4 truy cập được. Khi đó quét lại hoặc dùng tệp được phép sử dụng. Tool đọc video hiện có trên thẻ và có thể ghép luồng tiếng riêng từ Reddit DASH. Không dùng đường dẫn `blob:` hoặc URL trang bài viết làm URL video.

</details>

<details>
<summary>Tra nhanh thiết lập Threads và Reddit</summary>

Dùng các trường sau trong payload. Tra mã hợp lệ trong `catalog` của lượt quét. Lấy tên tệp nền từ [kho nền](assets/backgrounds/), bỏ đuôi .mp4.

| Nhóm | Thiết lập |
|---|---|
| Nền | `bg_category` chọn `random`, `saigon_street`, `hanoi_street`, `vn_nature` hoặc chỉ định `bg_file`. `bg_dim` 0–0.85, `bg_zoom` 1–1.6, `bg_speed` 0.8–2, `use_bg_audio` mặc định tắt, `video_loop` (`false` \| `true`/`clean` \| `infinite`), `video_loop_audio` (`dip` \| `crossfade`). |
| Thẻ | `transition` chọn `card_stack` hoặc `cut`. `transition_duration` 0.18–0.9 giây, `card_y_offset` 160–780 px, `card_mode` chọn `auto` (mặc định: `full` cắt trọn bài + giãn khung, chỉ `crop` cắt lửng trước preview), `full` hoặc `crop`. |
| Đọc | `voice_mode` chọn `mix_rule`, `no_tts` hoặc mã giọng. Dùng `voices` để giới hạn danh sách, `op_voice` hoặc `op_gender` cho chủ bài, `voice_speed` 0.6x–2.5x hoặc `natural`, `speech_sps` 2.7–11, `tts_volume` 0–1.5. |
| Nhạc | `bgm_track` nhận [tên bài](assets/bgm/) (toàn bộ kho nhạc đã equalize đồng đều `-16.0 LUFS` theo chuẩn *Em Đã Biết*; nhóm Threads/Reddit: `wrong_time_remix`, `da_lo_yeu_em_nhieu_1`, `da_lo_yeu_em_nhieu_2`, `de_danh_khi_thuc_giac`, `xuong_rong`), nhóm, `random` hoặc `none`. `bgm_enabled` bật mặc định. `bgm_volume` 0–0.45 (mặc định `0.1`; khuyến nghị preview `0.35`), `bgm_start_sec` 0–300, `bgm_fade_in_sec` 0–10 (mặc định 0.8), `bgm_fade_out_sec` 0–10 (mặc định 2.0). |
| Hiệu ứng | `sfx_enabled`, `sfx`, `op_sfx`, `sfx_volume` 0–1.5, `exclude_sfx` để loại âm thanh. `none` tắt hiệu ứng. |
| Phụ đề | `subtitle_enabled` mặc định bật, `subtitle_palette` mặc định `auto`. Màu #RRGGBB cho `subtitle_base_color`, `subtitle_active_color`, `subtitle_stroke_color`. `subtitle_font_size` 46–104, `subtitle_y` 1220–1720, `subtitle_max_words` 2–6, `subtitle_bounce_scale` 1.05–1.35. |
| Ảnh | `show_post_images`, `post_image_duration` 0.5–15 giây, `post_image_long_duration` 1–20 giây, `post_image_sfx`. |
| Xuất | `custom_caption`, `send_telegram`, `publish_note`. |

Trên mỗi thẻ `cards[]`, dùng `type` là `op`, `author_chain` hoặc `comment`. Ưu tiên dùng `permalink`, sau đó là `username` và `match_text` từ bài gốc. [Quy tắc dịch Reddit](guides/reddit.md#giữ-headline-khi-dịch) áp dụng riêng cho bài và ảnh chụp.

- Viết `tts_text` (hỗ trợ chèn điểm dừng `[dừng Xs]` và SFX trực tiếp `[sfx: tên_sfx]` với tùy chọn `, vol=...`, `, wait` như `bích phương [sfx: vine_boom] [dừng 1s] khá bảnh` — tự ẩn khỏi phụ đề và ngắt dòng phụ đề qua khoảng dừng) và tùy chọn `voice`, `voice_speed`, `pause_after` 0.05–5 giây, `min_duration` 0.5–25 giây, `emotion`, `sfx`, `sfx_volume`, `card_mode` (`auto` | `full` | `crop`).
- `subtitle_text` mặc định theo lời đọc, `show_subtitle` bật mặc định, `subtitle_active_color` ghi đè màu từ đang đọc.
- Nếu bỏ `media`, cấu hình ảnh cũ vẫn hoạt động. Dùng `show_images`, `include_scraped_images`, `image_url` hoặc `image_urls`, `image_screentime` (`normal` hoặc `long`), `image_duration` hoặc `image_durations` 0.4–20 giây, `image_bgm_volume` (alias `preview_bgm_volume`, 0–0.45 — một lệnh ducking BGM tự fade vào/ra cho cả chuỗi preview ảnh của thẻ, bỏ qua nếu không cần), `image_sfx`, `image_voice`, `image_voice_speed`, `image_tts_text`, `image_subtitle_text`. Dùng `image_tts_texts` và `image_subtitle_texts` khi mỗi ảnh có lời riêng.

</details>
