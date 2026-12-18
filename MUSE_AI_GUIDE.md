# Su Studio cho Muse AI

Muse AI là biên tập viên. Muse chọn nội dung, viết bản dịch, lời đọc và nhận xét về số liệu, rồi truyền một JSON. Su Studio xuất MP4 dọc 1080 × 1920 ở 30 fps và manifest. Không tự dịch hay tự chọn bình luận thay Muse.

## Chạy thử

Mở tab **Muse AI** để sửa JSON, nghe thử nhạc phim, xuất video và tải manifest. Tab này luôn tắt gửi Telegram. Tab **Phòng Dựng Video** giữ quy trình Threads. Với máy mới, cài thư viện Python, FFmpeg, Playwright Chromium, sau đó chạy `npm ci --prefix frontend` và `npm run build --prefix frontend`. Bar chart race và Chess Replay dùng gói npm đã cài nên cần giữ `frontend/node_modules`.

Mỗi tệp mẫu là một payload hoàn chỉnh. Chạy CLI từ thư mục gốc hoặc đặt nội dung tệp vào `client_payload.payload` của sự kiện `muse_produce`. Với GitHub Actions thủ công, dán trực tiếp vào ô `payload`. Luôn dùng thư mục kết quả riêng cho từng tác vụ.

```sh
.venv/bin/python -m backend.cli_pipeline --config-file examples/reddit_login.json --out-dir ci_output/login
.venv/bin/python -m backend.cli_pipeline --config-file examples/reddit_scrape.json --out-dir ci_output/pool
.venv/bin/python -m backend.cli_pipeline --config-file examples/reddit_live.json --out-dir ci_output/reddit
.venv/bin/python -m backend.cli_pipeline --config-file examples/browser_story.json --out-dir ci_output/race
.venv/bin/python -m backend.cli_pipeline --config-file examples/race_absolute.json --out-dir ci_output/top20
.venv/bin/python -m backend.cli_pipeline --config-file examples/chess_analyze.json --out-dir ci_output/chess_analyze
.venv/bin/python -m backend.cli_pipeline --config-file examples/chess_replay.json --out-dir ci_output/chess_replay
.venv/bin/python -m backend.cli_pipeline --config-file examples/chess_brilliant.json --out-dir ci_output/chess_brilliant
.venv/bin/python -m backend.cli_pipeline --config-file examples/quiz.json --out-dir ci_output/quiz
```

## Chess Replay và Quiz / Trivia

Hai chế độ xuất video dọc tối đa 180 giây. Muse viết `title`, chọn `bgm_track` (ví dụ `interloper`, `impact_prelude`, `five_armies`, `cinematic` ngẫu nhiên hoặc `none`), `bgm_volume` và `sfx_volume` từ 0 đến 1. Đặt cả hai âm lượng về 0 để xuất bản không tiếng. Hai chế độ này dùng nhạc và hiệu ứng, lời bình hiển thị bằng chữ. Tùy chọn `custom_caption`, `source_url` và `send_telegram` giống các mẫu khác. Kết quả trên GitHub Release của kho công khai ai cũng có thể tải, kể cả manifest chứa kịch bản.

### Chess Replay (Quy trình 2 nhịp cho biên tập viên)

Giống Threads và Reddit, Chess Replay hỗ trợ **2 nhịp** để Muse AI đọc kết quả phân tích Stockfish trước rồi mới tự quyết định nhịp dựng, lời bình và điểm dừng đồng hồ đếm ngược.

#### Nhịp 1 — `mode: "chess_analyze"` (Phân tích Stockfish & khai cuộc, không xuất MP4)

Dùng [chess_analyze.json](examples/chess_analyze.json) với `mode: "chess_analyze"` (hoặc `mode: "chess_replay"` kèm `"action": "analyze"`). Su Studio chạy `chess.js`, sách khai cuộc và Stockfish rồi chỉ xuất `manifest.json` (trên GitHub Actions tải từ `manifest_<RUN_ID>.json` trên Release, không gửi Telegram).

- `moves[]`: danh sách từng lượt (`ply` đếm từ 1) kèm `san`, `uci`, `fen`, `before`, `label`, `sacrifice`, `opening`, `best_move`, `best_score`, `played_score`.
- `suggested_pauses[]`: danh sách gợi ý các nước đáng chú ý (`brilliant`, `great`, thí quân, chiếu hết, sai lầm lớn) để biên tập viên tham khảo. **Su Studio tuyệt đối không tự bật đồng hồ đếm ngược** khi xuất video.

#### Nhịp 2 — `mode: "chess_replay"` (Biên tập & xuất MP4 9:16)

Dùng [chess_replay.json](examples/chess_replay.json) hoặc [chess_brilliant.json](examples/chess_brilliant.json) với `mode` là `chess_replay`. Bộ kết xuất dùng chess.js và phát lại biến chính của ván cờ tiêu chuẩn. Chọn một trong hai cách nhập.

- Dán chuỗi `pgn`. Với thế cờ tùy chỉnh, đặt SetUp và FEN trong phần đầu PGN. Tên người chơi lấy từ White và Black hoặc ghi đè bằng `white` và `black`.
- Dùng `moves` dạng `["e4","e5","Nf3"]` theo ký hiệu SAN. Có thể thêm `fen` để bắt đầu giữa ván. Nước đi sai sẽ làm tác vụ dừng.

Đặt `orientation` bằng `white` hoặc `black`. Các màu `light_square`, `dark_square`, `accent` dùng dạng `#RRGGBB`. Chỉnh giây mở đầu, mỗi lượt và giữ cuối bằng `intro_seconds`, `move_seconds`, `hold_end`. Mỗi bên đi một lần tính là **một lượt (`ply`)**, đếm từ 1, tối đa 300 lượt. Ví dụ `"timings": {"3": 2.5}` giữ lượt thứ ba trong 2,5 giây, `"notes": {"3": "Tượng nhắm vào f7."}` thêm nhận xét.

**Đồng hồ đếm ngược kêu gọi dừng video (`pauses`, 100% do biên tập viên chỉ định)**:
- Truyền `"pauses"` đánh số theo `ply` (từ 1 đến hết ván cờ) để chèn pha dừng **ngay trước khi nước đi `ply` được thực hiện**. Nếu bỏ trống hoặc không truyền `pauses`, video sẽ không chèn bất kỳ đồng hồ nào kể cả khi có nước `brilliant`.
- Mỗi mục trong `pauses` nhận object `{ "seconds": 4, "cta": "DỪNG VIDEO · SUY NGHĨ", "prompt": "Dừng video và tìm nước thí hậu thiên tài cho Trắng!", "show_countdown": true, "accent": "#FFB84D" }` (hoặc viết tắt thành một chuỗi `prompt`, mặc định `4` giây).
- Trong suốt pha dừng, bàn cờ giữ nguyên thế trước nước đi, không lộ ký hiệu nước đi sắp diễn ra, hiện vòng đồng hồ đếm ngược + thanh tiến độ + tiếng tick, rồi ngay khi hết giờ quân cờ mới di chuyển và bật biểu tượng đánh giá (`!! Brilliant`, v.v.).

Manifest ghi SAN, FEN sau mỗi lượt và các khung hình `pause_start`, `start`, `land`, `end` ở 30 fps. Muse viết lời bình trong `notes` và có thể dùng đánh giá tự động dưới đây.

#### Stockfish và khai cuộc

Trên macOS chạy `brew install stockfish`, trên Ubuntu dùng `sudo apt install stockfish`. Có thể đặt biến môi trường `STOCKFISH_BIN` trỏ đến tệp thực thi. GitHub Actions tự cài khi chạy Chess Replay. Stockfish chạy trên máy dựng video, không gửi PGN đến dịch vụ khác.

- `analysis_enabled` mặc định bật. Đặt `false` để bỏ phân tích Stockfish, vẫn tra khai cuộc và dùng nhãn thủ công. `stockfish_depth` mặc định 14, cho phép 8–16. Mỗi thế giới hạn 500.000 nút tìm kiếm, độ sâu thực tế ghi vào manifest.
- `show_opening` và `show_badges` bật mặc định. Khi quân cờ đến ô đích, video hiện biểu tượng, tên nhãn và cập nhật khai cuộc. Bộ tra cứu ngoại tuyến dùng [dữ liệu CC0 của Lichess](https://github.com/lichess-org/chess-openings), khớp theo thế cờ để nhận ra các thứ tự nước đi khác nhau. Tên và mã ECO gần nhất được giữ lại khi rời sách. Nếu chưa từng khớp thì không hiển thị tên.
- `move_labels` cho phép biên tập lại theo lượt, ví dụ `{"3":"great","7":"best"}`. Giá trị hợp lệ gồm `book`, `brilliant`, `great`, `best`, `excellent`, `good`, `inaccuracy`, `mistake`, `blunder`, `miss`, `forced`. Nhãn tự động ban đầu vẫn có trong `auto_label` khi Muse ghi đè.
- Manifest lưu `engine`, `opening` và từng lượt trong `timeline` với `label`, `book_move`, `opening`, `best_move` dạng UCI, `best_score` và `played_score` theo góc nhìn bên vừa đi. `cp` tính bằng 1/100 tốt, `mate` dương là bên vừa đi có đường chiếu hết và âm là đối thủ có đường chiếu hết.

Su Studio tự phân loại dựa trên hai phương án Stockfish ưu tiên và điểm sau nước đi. Nhãn có thể khác [Game Review của Chess.com](https://support.chess.com/en/articles/8572705-how-are-moves-classified-what-is-a-blunder-or-brilliant-etc) và thay đổi theo phiên bản engine hoặc độ sâu. Một nước trong sách có thể bị gắn lỗi nếu đánh mất lợi thế đáng kể. Brilliant tìm nước tốt hoặc gần tốt nhất có thí quân, ước tính mất ít nhất hai tốt sau chuỗi bắt lại trên ô đích, vẫn giữ thế cờ và không có phương án thứ hai thắng rõ. Quy tắc này có thể bỏ sót các đòn thí quân gián tiếp. Thử [mẫu thí hậu](examples/chess_brilliant.json) để xem `Qe8+` và [mẫu khai cuộc](examples/chess_replay.json) để xem `1.e4` cùng mã B00.

### Quiz / Trivia

Dùng [quiz.json](examples/quiz.json) với `mode` là `quiz` hoặc `trivia`. Mỗi phần tử trong `questions` có câu hỏi `question`, 2–5 chuỗi `options` khác nhau và chữ cái in hoa `answer` tương ứng A–E. Khi hết giờ, video tô sáng đáp án, phát âm báo và hiện `explanation` nếu có. Thứ tự do Muse đặt, tối đa 40 câu.

`think_seconds` (1–30 giây) và `reveal_seconds` (0,4–30 giây) đặt chung hoặc ghi đè trên từng câu. `background` và `accent` nhận màu `#RRGGBB`. Manifest ghi khung bắt đầu, hiện đáp án và kết thúc trong `timeline`. Mốc `end` là khung đầu tiên sau phân đoạn.

## Reddit

### 1. Đăng nhập và kiểm tra phiên

```json
{
  "event_type": "muse_produce",
  "client_payload": {
    "payload": {"mode":"login","source":"reddit","send_telegram":false}
  }
}
```

- **Máy cá nhân** dùng cửa sổ đăng nhập Reddit. Chọn **Cài Đặt & Kết Nối → Đăng nhập Reddit** hoặc chạy [mẫu login](examples/reddit_login.json). Khi đã có phiên, Muse kiểm tra lại trên Reddit. Đặt `renew: true` để mở lại cửa sổ. Sau khi xác thực, Su Studio chỉ lưu cookie Reddit trong `storage/auth/reddit_state.json`. Nút xoá phiên chỉ xoá bản trên máy.
- **GitHub Actions** dùng GitHub Secret `REDDIT_STATE_JSON` dạng Playwright storage state đã đăng nhập. Chế độ login trên runner chỉ kiểm tra phiên. Khi hết hạn cần làm mới trên máy. Không đưa mật khẩu, cookie hay mã xác minh vào payload, git, manifest hoặc release. Không gửi trạng thái xác thực qua chat.
- Manifest thành công chỉ có `{"source":"reddit","mode":"login","logged_in":true}`. Reddit có thể chặn truy cập trên một số mạng hoặc runner ngay cả khi có phiên hợp lệ.

### 2. Chọn bài và dịch ngay trong giao diện Reddit

1. Chạy [reddit_scrape.json](examples/reddit_scrape.json) với `reddit_url` dạng `https://www.reddit.com/r/.../comments/id/.../`. Lấy `op_post` và `comments_pool` từ manifest. Bộ quét chỉ lấy cấp một. `max_comments` và `scroll_rounds` giới hạn kết quả và số lần cuộn.
2. Muse chọn thẻ theo đúng thứ tự video như [reddit_live.json](examples/reddit_live.json). Dùng `permalink` từ manifest cho comment. Có thể dùng `username` và `match_text` nếu khớp duy nhất. Không khớp thì dừng để tránh gán bản dịch cho nhầm tài khoản.
3. Chọn `text_mode` toàn video hoặc từng thẻ. `original` giữ nguyên, `replace` bắt buộc có `translation`, `auto` chỉ thay khi có bản dịch. `display_text` cũng được chấp nhận. Su Studio chỉnh chữ cục bộ trong DOM thật trước khi chụp. Trên bài có cả tiêu đề và nội dung, dòng đầu là tiêu đề, phần sau dấu xuống dòng là thân bài. Không tạo giao diện Reddit bằng HTML và không đăng hay sửa bài trên Reddit.
4. `tts_text` là lời đọc, mặc định theo chữ hiển thị. `subtitle_text` là câu phụ đề, mặc định theo lời đọc. Phụ đề động mặc định bật. Toàn bộ `subtitle_*`, `show_subtitle`, giọng đọc từng thẻ, SFX, ảnh đính kèm, chuyển cảnh, nền và nhạc dùng cùng tham số với Threads bên dưới. Nếu bài quá dài, chia thành nhiều thẻ có cùng permalink và bản dịch ngắn theo đoạn.

**Dùng ảnh chụp thật** khi không truy cập được trang. Xem [reddit.json](examples/reddit.json), dùng [ảnh r/AskReddit do BuzzFeed đăng](https://www.buzzfeed.com/daves4/funny-internet-responses-jan-2023). Đặt `screenshot` ở cấp video hoặc thẻ, dùng tên ảnh trong `assets/reddit/` hoặc URL HTTPS trên i.redd.it, preview.redd.it hay img.buzzfeed.com. Cần `username` và `text` gốc. `crop` cắt một thẻ theo pixel ảnh gốc. `text_box` tính từ góc trên trái sau cắt, dạng `[trái, trên, phải, dưới]`, chỉ bao phần chữ trên nền sáng đồng màu. Su Studio lấy màu từ góc trên trái vùng chữ và co cỡ chữ từ `font_size` để vừa chỗ. Nếu không vừa, Su Studio báo lỗi. Manifest từng thẻ ghi `reddit_dom` hoặc `reddit_screenshot`, câu gốc, chữ đã hiển thị và thời gian.

## Data story · Bar chart race

- [Mẫu phần trăm](examples/browser_story.json) dùng số liệu lượt truy cập [W3Schools](https://www.w3schools.com/browsers/default.asp) giai đoạn 2009–2015. Phạm vi chỉ bao gồm website này. Các biểu tượng từ [browser-logos](https://github.com/alrra/browser-logos).
- [Mẫu số tuyệt đối](examples/race_absolute.json) có 24 ứng viên cạnh tranh 20 vị trí. Dữ liệu tìm kiếm là giả lập để thử co giãn trục. Thay bằng số đã kiểm chứng và sửa nguồn trước khi đăng.
- `mode: "data_story"` chạy [RacingBars 0.5.1](https://github.com/hatemhosny/racing-bars) với đồng hồ điều khiển theo từng khung hình. Các mốc hiển thị đúng số gốc đã làm tròn, chuyển động giữa hai mốc là nội suy. Manifest ghi mốc thời gian, cấu hình, nhạc thực dùng và credit.

| Nhóm | Tham số Muse điều khiển |
|---|---|
| Nội dung | `title`, `scope`, `source_label`, `source_url`, `custom_caption`. Nên ghi rõ tập dữ liệu, khu vực, mẫu và đơn vị. |
| Số liệu | `data_mode` là `percent` (0–100, nhập 63.3 cho 63,3%) hoặc `absolute` (số không âm). `unit` là đơn vị, `decimals` từ 0 đến 4, `compact` rút gọn số lớn. |
| Mốc | `periods` gồm 2–200 ngày, tháng hoặc năm tăng dần dạng YYYY-MM-DD, YYYY-MM hoặc YYYY. `date_labels` đổi nhãn. `notes` gắn nhận xét theo mốc, giữ tới nhận xét tiếp theo. Đặt chuỗi rỗng để xoá. |
| Ứng viên | `series` gồm 2–100 phần tử. Mỗi phần tử có `name` duy nhất, `color` dạng #RRGGBB, `values` đủ một số cho mỗi mốc. `icon` tuỳ chọn, là tên tệp PNG bỏ đuôi trong `assets/browser-logos/`. |
| Xếp hạng | `top_n` từ 1 đến 24, mặc định 20, tự giới hạn theo số ứng viên. Từ 10 hàng trở lên tự thu gọn tiêu đề và đổi cỡ nhãn. `scale_mode: "auto"` phóng to, thu nhỏ trục theo từng mốc. `fixed` giữ cùng thang đo toàn video. |
| Biên tập | `show_values`, `show_grid`, `show_rank`, `show_icons`, `highlight` là danh sách tên cần nổi bật. |
| Nhịp | `duration` từ 4 đến 180 giây, gồm `hold_end` (0–15 giây). `period_seconds` ghi đè duration với số giây riêng từng mốc (0,2–60), cộng hold_end. `transition_fraction` từ 0,15 đến 1 cho phần thời gian chuyển động trong một mốc. |
| Giao diện | `theme` nhận màu phẳng `background`, `text`, `accent`, `muted`, `grid`, cỡ chữ `label_size` 22–55, độ dày `bar_ratio` 0,35–1 và bán kính `radius` 0–32. |
| Âm thanh | `bgm_track` mặc định `cinematic` chọn ngẫu nhiên trong ba bài bên dưới. Cũng có thể chỉ định một bài, tên nhạc khác trong kho, hoặc `none`. Dùng `bgm_start_sec`, `bgm_volume`, `bgm_fade_out_sec` như Threads. |

### Nhạc phim

Ba bản thu của Kevin MacLeod tại [incompetech.com](https://incompetech.com/) theo [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Các tệp gốc đặt trong `assets/bgm/cinematic/`. Video dùng trích đoạn, chỉnh âm lượng và fade. Khi xuất bản, giữ dòng `music_credit` đã ghép vào caption.

| bgm_track | Bản nhạc | Sắc thái |
|---|---|---|
| `five_armies` | [Five Armies](https://incompetech.com/music/royalty-free/index.html?isrc=USUAN1100875) | Dàn nhạc, cao trào |
| `impact_prelude` | [Impact Prelude](https://incompetech.com/music/royalty-free/index.html?isrc=USUAN1100617) | Khám phá, tiết tấu đều |
| `interloper` | [Interloper](https://incompetech.com/music/royalty-free/index.html?isrc=USUAN1100401) | Hồi hộp, tăng tốc |

---

# Quy trình Threads hiện có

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
