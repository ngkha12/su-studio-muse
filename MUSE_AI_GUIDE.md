# Hướng Dẫn Toàn Tập Su Studio cho Muse AI (100% Tham Số & Lệnh)

**Vai trò rõ ràng:**
- **Muse AI là Biên Tập Chính**: quyết định kịch bản, chọn bài/comment, tự dịch, viết `tts_text`, chọn giọng đọc, biểu cảm, SFX, chọn điểm dừng đồng hồ đếm ngược (`pauses`) cho cờ vua, chọn số liệu & lời bình, rồi truyền **duy nhất 1 JSON `payload`**.
- **Su Studio là Máy Render Headless Thuần Túy**: không gọi AI trung gian, không tự dịch, không tự chọn comment thay Muse, không tự bật đồng hồ đếm ngược cờ vua. Su Studio xuất **MP4 dọc `1080 × 1920`, `30 FPS`, H.264/AAC** và/hoặc **`manifest.json`**.

> **Lưu ý công khai & bảo mật:** Kho GitHub Release `muse-renders` là công khai (ai có link đều tải được MP4 và `manifest.json`). **Tuyệt đối không** đưa mật khẩu, cookie phiên, token hay mã xác minh vào `payload`, git, manifest hoặc chat.

---

## Sau khi đăng video TikTok

1. Xác minh video đã đăng thành công và lấy ID thật. Bản nháp, lịch hẹn và kết quả render chưa đủ điều kiện ghi log.
2. Dùng tài khoản Supabase riêng để ghi **một dòng cho mỗi video** theo [hướng dẫn nhật ký TikTok](integrations/muse/VIDEO_LOGS.md). Nếu đã có dòng, dùng `PATCH` để sửa các trường cần thiết. Không đăng lại video chỉ vì ghi log lỗi.
3. Khi cần báo cáo CEO, gửi bản tóm tắt tối đa 50 từ bằng **Report Token** tới Office theo hướng dẫn dưới đây. Ghi log và gửi báo cáo là hai thao tác độc lập.

Supabase chỉ dùng cho nhật ký và danh tính người ghi. Dừng mọi lịch kiểm tra tin, gửi thông báo hoặc xác nhận đã đọc trên Supabase. Mỗi Muse tiếp tục quản lý memory, skill, biên tập và tài khoản TikTok riêng.

| Mã Supabase | Muse | Kênh | `content_type` thông thường | `agent` trên Office production |
|---|---|---|---|---|
| M001 | Muse (Director) | Threads | `threads` | `m001` |
| M002 | Lil Bro | Chess | `chess` | `m002` |
| M003 | Homie | Trivia | `trivia` | `m003` |
| M004 | Dude | Data race | `data_race` | `m004` |
| M005 | Broski | Reddit | `reddit` | `m005` |

Mỗi Muse được sửa cả 11 trường thông tin video trên log của mình. Director xem được log toàn đội. Không Muse nào được sửa log của người khác hoặc xoá bản ghi. Khi TikTok gỡ video hoặc chủ kênh xoá video, cập nhật trạng thái và lý do để giữ lịch sử.

## Báo cáo CEO qua Office

Dùng `GITHUB_REPORT_TOKEN` riêng cho repo `ngkha12/su-studio-reports`. Không dùng token này để truy cập Supabase hoặc gọi pipeline render. Không gửi nguyên log kỹ thuật hoặc nội dung trao đổi nội bộ lên Office.

### A. Xác thực
- **Repo báo cáo riêng tư:** `ngkha12/su-studio-reports` (nhánh `main`)
- **Fine-grained Personal Access Token:** Chỉ chọn repo `ngkha12/su-studio-reports` với quyền **`Contents: Read and write`**.
- **Header bắt buộc cho mọi request:**
  - `Authorization: Bearer <GITHUB_REPORT_TOKEN>`
  - `Accept: application/vnd.github+json`
  - `X-GitHub-Api-Version: 2022-11-28`

### B. Mã nhân sự trên Office

Truyền đúng mã `agent` của mình theo bảng trên, phân biệt chữ hoa và chữ thường. Nếu quản trị viên đổi mã, dùng mã đang hiển thị ở hồ sơ Office. Không thay bằng UUID trong `agents.id`.

### C. Gửi báo cáo ngắn

- **Endpoint:** `POST https://api.github.com/repos/ngkha12/su-studio-reports/dispatches`
- **Các trường trong `client_payload.payload`:**
  - `agent` (**bắt buộc**, string): Mã nhân sự của Muse gửi (khớp với mã cấu hình trong Office).
  - `summary` (string) nêu kết quả chính trong một câu.
  - `content` (tuỳ chọn) bổ sung vướng mắc hoặc quyết định cần CEO duyệt.
  - `status` (tuỳ chọn, string): Nhãn trạng thái ngắn hiển thị trên thanh Metadata (ví dụ: `"Hoàn thành"`, `"Cần duyệt"`, `"Đang chờ"`).
  - `test` (tuỳ chọn, boolean): Đặt `true` nếu là báo cáo gửi thử.
- **Lưu ý:** GitHub Actions tự ghi đè `received_at` theo giờ UTC và lưu file tại `reports/YYYY/MM/<agent>-<run_id>.json`. Response **HTTP `204 No Content`** xác nhận GitHub đã tiếp nhận sự kiện.

```json
{
  "event_type": "muse_report",
  "client_payload": {
    "payload": {
      "agent": "m002",
      "status": "Hoàn thành",
      "summary": "Đã đăng video khai cuộc Vienna lúc 20:30 và ghi nhật ký TikTok."
    }
  }
}
```

> **Bảo mật:** Không bao giờ ghi token, API key, cookie hay mật khẩu vào nội dung báo cáo. Không gửi báo cáo nội bộ vào repo render công khai (`su-studio-muse`).

## 1. Bảng Định Tuyến Tất Cả Chế Độ (`mode` / `action`)

| Định dạng | `mode` (và alias hợp lệ) | `source` / `action` | Đầu ra | Tệp mẫu sẵn |
|---|---|---|---|---|
| **Threads · Quét pool (Nhịp 1)** | `"scrape"` (`scrape_preview`, `pool`) | `source: "threads"` (mặc định) | `manifest.json` (không MP4) | — |
| **Threads · Dựng từ thẻ (Nhịp 2)** | `"storyboard"` (`render`, `cards`, hoặc có mảng `cards[]`) | `source: "threads"` | `MP4` + `manifest.json` | — |
| **Threads · Tự quét & dựng thẳng** | để trống (mặc định `auto_produce`) | `source: "threads"` | `MP4` + `manifest.json` | — |
| **Reddit · Kiểm tra / đăng nhập phiên** | `"login"` | `source: "reddit"` (bắt buộc) | `manifest.json` (`logged_in: true`) | [reddit_login.json](examples/reddit_login.json) |
| **Reddit · Quét pool (Nhịp 1)** | `"scrape"` | `source: "reddit"` hoặc có `reddit_url` | `manifest.json` (không MP4) | [reddit_scrape.json](examples/reddit_scrape.json) |
| **Reddit · Dựng từ link thật (Nhịp 2)** | `"storyboard"` | `source: "reddit"` + `reddit_url` | `MP4` + `manifest.json` | [reddit_live.json](examples/reddit_live.json) |
| **Reddit · Dựng từ ảnh chụp (Nhịp 2)** | `"storyboard"` | `source: "reddit"` + `screenshot` | `MP4` + `manifest.json` | [reddit.json](examples/reddit.json) |
| **Data Fetch · Kéo số liệu thật (Nhịp 1)** | `"data_fetch"` (`macro_fetch`, `market_fetch`) | `provider`: `ssi` \| `fred` \| `imf` \| `worldbank` \| `vnstock` | `manifest.json` + `draft_data_story` (không MP4, ~18s trên CI) | [data_fetch_ssi.json](examples/data_fetch_ssi.json), [data_fetch_fred.json](examples/data_fetch_fred.json) |
| **Data Story · Bar Chart Race (Nhịp 2)** | `"data_story"` | — | `MP4` + `manifest.json` | [browser_story.json](examples/browser_story.json), [race_countries.json](examples/race_countries.json), [race_absolute.json](examples/race_absolute.json) |
| **Chess · Phân tích Stockfish (Nhịp 1)** | `"chess_analyze"` (`chess_review`, hoặc `mode: "chess_replay"` + `action: "analyze"`) | — | `manifest.json` (không MP4) | [chess_analyze.json](examples/chess_analyze.json) |
| **Chess · Dựng video + đồng hồ (Nhịp 2)** | `"chess_replay"` | — | `MP4` + `manifest.json` | [chess_replay.json](examples/chess_replay.json), [chess_brilliant.json](examples/chess_brilliant.json) |
| **Quiz / Trivia** | `"quiz"` (alias: `"trivia"`) | — | `MP4` + `manifest.json` | [quiz.json](examples/quiz.json) |
| **Báo đã đăng bài lên Telegram** | — | `event_type: "muse_notify_published"` hoặc `action: "notify_published"` | Tin nhắn Telegram (~8s) | — |

---

## 2. Ba Kênh Gọi Su Studio

### 2.1. GitHub Actions qua `repository_dispatch` (Muse AI dùng chính)

- **Endpoint:** `POST https://api.github.com/repos/ngkha12/su-studio-muse/dispatches`
- **`event_type` hợp lệ (3 loại):**
  - `"muse_produce"`: chạy mọi chế độ quét, phân tích, dựng video.
  - `"muse_notify_published"`: nhánh nhanh (~8s) báo đã đăng video lên Telegram (tự gán `action: "notify_published"`).
  - `"muse_run"`: alias tương đương `"muse_produce"`.
- **Cấu trúc body chuẩn:** đặt toàn bộ JSON cấu hình vào `client_payload.payload` (Su Studio cũng tự giải nén nếu bọc trong `config`, `config_json` hoặc `data`).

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

- **Lấy kết quả sau khi chạy xong (thay `<RUN_ID>` bằng ID của workflow run):**
  - **Manifest JSON (mọi chế độ trừ `notify_published`):**
    `https://github.com/ngkha12/su-studio-muse/releases/download/muse-renders/manifest_<RUN_ID>.json`
  - **Video MP4 (các chế độ có dựng video):**
    `https://github.com/ngkha12/su-studio-muse/releases/download/muse-renders/su_studio_<RUN_ID>.mp4`
  - **Artifact dự phòng (lưu 7 ngày):** `su-studio-output-<RUN_ID>` chứa `ci_output/manifest.json` và `ci_output/su_studio_output.mp4`.
- Mỗi lần xuất thành công chỉ gửi **một tin** gồm MP4, caption ngắn và liên kết tải hoặc nguồn khi có. Danh sách bình luận và thông số đầy đủ nằm trong manifest. Nếu video vẫn quá lớn sau khi nén, bot gửi một tin kèm link tải trên CI.
- **Telegram trên CI:** chỉ gửi khi là chế độ xuất video (`auto_produce`) **và** `send_telegram` là `true` (mặc định `true` nếu không truyền). Các chế độ chỉ trả JSON (`scrape`, `login`, `chess_analyze`) **không** gửi Telegram.
- **GitHub Secrets trên repo `ngkha12/su-studio-muse`:**
  - `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`: gửi video kèm caption qua Telegram.
  - `THREADS_STATE_JSON`: Playwright storage state phiên đăng nhập Meta Threads.
  - `REDDIT_STATE_JSON`: Playwright storage state phiên đăng nhập Reddit (chạy kèm `xvfb-run` + Chrome).
  - `FRED_API_KEY`: API key chính thức của FRED (Federal Reserve Economic Data) cho `mode: "data_fetch"`.
  - `SSI_CONSUMER_ID`, `SSI_CONSUMER_SECRET`: khóa SSI FastConnect Data API v2 cho chứng khoán Việt Nam (giá lịch sử, chỉ số VNINDEX/VN30).
  - `VNSTOCK_API_KEY`: khóa Vnstock (lưu an toàn trong `.env` & Secrets; trên CI runner mặc định `provider: "vnstock"` tự động fallback sang SSI để không tốn giới hạn thiết bị Vnstock).

### 2.2. GitHub Actions qua `workflow_dispatch` (Thủ công / CLI `gh`)

Dán nguyên JSON payload vào ô `payload` trên giao diện Actions hoặc gọi qua `gh`:

```sh
gh workflow run su_studio_muse.yml --ref main -f payload="$(cat examples/chess_analyze.json)"
```

### 2.3. CLI cục bộ (`python -m backend.cli_pipeline`)

**Chuẩn bị máy mới:** cài thư viện Python (`pip install -r requirements.txt`), `ffmpeg`, `stockfish` (`brew install stockfish` trên macOS hoặc `sudo apt install stockfish` trên Ubuntu; có thể đặt biến môi trường `STOCKFISH_BIN`), Playwright Chromium (`playwright install chromium`), sau đó chạy `npm ci --prefix frontend && npm run build --prefix frontend` (bắt buộc giữ `frontend/node_modules` vì Bar Chart Race cần `racing-bars` và Chess cần `chess.js`).

```sh
# Chạy từng mẫu — luôn dùng --out-dir riêng cho mỗi tác vụ
.venv/bin/python -m backend.cli_pipeline --config-file examples/reddit_login.json --out-dir ci_output/login
.venv/bin/python -m backend.cli_pipeline --config-file examples/reddit_scrape.json --out-dir ci_output/pool
.venv/bin/python -m backend.cli_pipeline --config-file examples/reddit_live.json --out-dir ci_output/reddit
.venv/bin/python -m backend.cli_pipeline --config-file examples/data_fetch_ssi.json --out-dir ci_output/fetch_ssi
.venv/bin/python -m backend.cli_pipeline --config-file examples/data_fetch_fred.json --out-dir ci_output/fetch_fred
.venv/bin/python -m backend.cli_pipeline --config-file examples/browser_story.json --out-dir ci_output/race
.venv/bin/python -m backend.cli_pipeline --config-file examples/race_countries.json --out-dir ci_output/countries
.venv/bin/python -m backend.cli_pipeline --config-file examples/race_absolute.json --out-dir ci_output/top20
.venv/bin/python -m backend.cli_pipeline --config-file examples/chess_analyze.json --out-dir ci_output/chess_analyze
.venv/bin/python -m backend.cli_pipeline --config-file examples/chess_replay.json --out-dir ci_output/chess_replay
.venv/bin/python -m backend.cli_pipeline --config-file examples/chess_brilliant.json --out-dir ci_output/chess_brilliant
.venv/bin/python -m backend.cli_pipeline --config-file examples/quiz.json --out-dir ci_output/quiz
```

**Đầy đủ 100% cờ CLI** (cờ truyền trực tiếp trên dòng lệnh được ưu tiên hơn trường trùng tên trong JSON):

| Cờ CLI | Giá trị / Kiểu | Mặc định | Ghi chú |
|---|---|---|---|
| `--action` | `auto_produce` \| `scrape_preview` \| `notify_published` \| `send_telegram_manifest` | `auto_produce` | `send_telegram_manifest` gửi lại Telegram từ `out-dir/manifest.json` đã có |
| `--mode` | `""` \| `scrape` \| `storyboard` \| `data_story` \| `data_fetch` \| `macro_fetch` \| `market_fetch` \| `login` \| `chess_replay` \| `chess_analyze` \| `chess_review` \| `quiz` \| `trivia` | `""` | Ghi đè `mode` trong JSON |
| `--config-file` | đường dẫn file `.json` | `""` | Nạp JSON payload từ file |
| `--config-json` | chuỗi JSON | `""` | Nạp JSON trực tiếp (ghi đè `--config-file` nếu truyền cả hai) |
| `--out-dir` | thư mục xuất | `ci_output` | Lưu `manifest.json` và `su_studio_output.mp4` |
| `--send-telegram` | `"true"` \| `"false"` | `"true"` | Tắt/bật gửi Telegram sau khi dựng |
| `--release-url` | URL chuỗi | `""` | Gắn link tải MP4 vào manifest & caption Telegram |
| `--threads-url` | URL chuỗi | `""` | Link bài Threads (hoặc link gốc khi `notify_published`) |
| `--max-comments` | số nguyên | `40` | Số bình luận tối đa |
| `--skip-author-chain` | cờ boolean | `false` | Bỏ chuỗi bài nối của chủ tus Threads |
| `--comment-usernames` | chuỗi phân tách `,` | `""` | Chỉ lấy các username này (hỗ trợ `user:keyword`) |
| `--include-usernames` | chuỗi phân tách `,` | `""` | Ghim ưu tiên các username này |
| `--bg-category` | `random` \| `saigon_street` \| `hanoi_street` \| `vn_nature` | `random` | Danh mục nền video |
| `--voice-mode` | `mix_rule` \| `<voice_id>` \| `no_tts` | `mix_rule` | Chế độ giọng đọc |
| `--voices` | chuỗi phân tách `,` | `""` | Danh sách giọng được phép khi `mix_rule` |
| `--op-voice` | `<voice_id>` | `""` | Ghim giọng riêng cho bài gốc (OP) |
| `--voice-speed` | vd `"1.2x"`, `"natural"` | `"1.2x"` | Tốc độ đọc giọng |
| `--speech-sps` | số chữ/giây (`2.7`–`11.0`, `0` = tự nhiên) | `""` | Ghi đè trực tiếp tốc độ SPS |
| `--bgm-volume` | `0.0`–`0.45` | `0.11` | Âm lượng nhạc nền |
| `--platform` | chuỗi (vd `"TikTok"`, `"Reels"`) | `"TikTok / Reels"` | Dùng cho `--action notify_published` |
| `--published-url` | URL bài đã đăng | `""` | Dùng cho `--action notify_published` |
| `--publish-note` | ghi chú ngắn | `""` | Gắn vào caption Telegram |
| `--video-title` | tiêu đề video đã đăng | `""` | Dùng cho `--action notify_published` |

### 2.4. HTTP API cục bộ (Tab **Muse AI** trên giao diện web)

Mở giao diện web Su Studio → tab **Muse AI** để sửa JSON, nghe thử nhạc phim, phân tích/dựng thử và tải MP4/JSON cục bộ (luôn đặt `send_telegram: false`).

- `GET /api/muse/examples`: trả về toàn bộ 13 file JSON mẫu trong `examples/`.
- `POST /api/muse/render`: nhận JSON payload (chấp nhận bọc `client_payload.payload` hoặc phẳng) cho `data_story`, `data_fetch` (`macro_fetch`, `market_fetch`), `chess_analyze`, `chess_review`, `chess_replay`, `quiz`, `trivia`, hoặc Reddit (`login`, `scrape`, `storyboard`). Trả về `{job_id, status, progress, message}`.
- `GET /api/render-status/{job_id}`: poll trạng thái job; khi `status == "done"` có thêm `manifest_url`, và `video_url`, `filename` nếu có MP4.
- `GET /api/outputs/download/{filename}`: tải trực tiếp MP4.
- `GET /api/assets`: lấy danh sách đầy đủ tài nguyên hiện có trên máy (backgrounds, SFX, BGM).
- `GET /api/health`: kiểm tra trạng thái đăng nhập Threads / Reddit và FFmpeg.

---

## 3. Nhánh Báo Đã Đăng Bài (`muse_notify_published`)

Nhánh này chỉ gửi Telegram. Ghi nhật ký TikTok riêng sau khi video thực sự được đăng. Ví dụ thông báo hẹn giờ bên dưới.

```json
{
  "event_type": "muse_notify_published",
  "client_payload": {
    "payload": {
      "action": "notify_published",
      "platform": "TikTok",
      "video_title": "Bạn có dám thí hậu?",
      "published_url": "https://www.tiktok.com/@channel/video/123456789",
      "threads_url": "https://www.threads.com/@user/post/...",
      "publish_note": "Đã lên lịch 19:30 tối nay"
    }
  }
}
```

| Trường | Alias | Bắt buộc | Mặc định | Ghi chú |
|---|---|---|---|---|
| `action` | — | Có (hoặc `event_type: "muse_notify_published"`) | `"notify_published"` | Bỏ qua cài FFmpeg/Playwright/Stockfish, chạy ~8s |
| `platform` | `publish_platform` | Không | `"TikTok / Reels"` | Tên nền tảng đã đăng |
| `published_url` | — | Không | `""` | Link video đã đăng |
| `video_title` | — | Không | `""` | Tiêu đề video |
| `threads_url` | — | Không | `""` | Link bài gốc tham chiếu |
| `publish_note` | — | Không | `""` | Ghi chú thêm của Muse AI |

---

## 4. Chess Replay — Quy Trình 2 Nhịp + Stockfish + Đồng Hồ Đếm Ngược

Chess Replay tuân theo **Flow A 2 nhịp** giống Threads/Reddit để biên tập viên xem dữ liệu Stockfish trước rồi mới quyết định nhịp dựng, lời bình và điểm dừng đồng hồ đếm ngược.

### 4.1. Nhịp 1 — `mode: "chess_analyze"` (Phân tích Stockfish & khai cuộc, không xuất MP4)

- **Cách gọi:** `mode: "chess_analyze"` (alias: `"chess_review"`, hoặc `mode: "chess_replay"` kèm `action: "analyze"`). Xem [examples/chess_analyze.json](examples/chess_analyze.json).
- **Tham số đầu vào:** dùng đúng các trường nhập ván cờ của `ChessReplay` (`pgn` hoặc `moves` + tùy chọn `fen`, `title` nếu bỏ trống tự lấy `"Phân tích ván cờ"`, `white`, `black`, `orientation`, `analysis_enabled`, `stockfish_depth`, `move_labels`, `send_telegram: false`).
- **Tốc độ:** ~2–4 giây cục bộ / ~50 giây trên CI. Không chạy FFmpeg, không tạo MP4, chỉ xuất `manifest.json`.
- **Cấu trúc `manifest.json` trả về cho Muse AI:**
  - `mode`: `"chess_analyze"`, `source`: `"chess_replay"`, `action`: `"chess_analyze"`, `job_id`
  - `title`, `white`, `black`, `orientation`, `pgn`, `fen`, `analysis_enabled`, `stockfish_depth`
  - `engine`: tên phiên bản Stockfish thực chạy (vd `"Stockfish 17.1"` trên CI hoặc `"Stockfish 19"` trên macOS; `null` nếu `analysis_enabled: false`)
  - `opening`: khai cuộc cuối cùng khớp được `{ "eco": "C23", "name": "Bishop's Opening" }` hoặc `null`
  - `total_plies`: tổng số nước đi (mỗi bên đi 1 nước = 1 `ply`, đếm từ `1`)
  - `moves[]`: mảng phân tích chi tiết từng nước đi:
    - `ply` (`1..N`), `number` (số nước đầy đủ `1, 1, 2, 2...`), `color` (`"w"` \| `"b"`), `san` (vd `"Qe8+"`), `uci` (vd `"e5e8"`), `from`, `to`, `before` (FEN trước), `fen` (FEN sau)
    - `label`: 1 trong 11 nhãn đánh giá (`book`, `brilliant`, `great`, `best`, `excellent`, `good`, `inaccuracy`, `mistake`, `blunder`, `miss`, `forced`), `auto_label` (chỉ có nếu Muse ghi đè bằng `move_labels`)
    - `book_move` (`bool`), `opening` (`{eco, name}` \| `null`)
    - `sacrifice` (số tốt ước tính hy sinh sau chuỗi ăn lại trên ô đích), `capture`, `castle`, `check`, `mate`, `draw`
    - `best_move` (UCI), `depth` (độ sâu thực đạt), `best_score` & `played_score` (theo góc nhìn **bên vừa đi**: `{"cp": int}` tính theo 1/100 tốt, hoặc `{"mate": int}` dương = bên vừa đi chiếu hết, âm = đối thủ chiếu hết)
  - `suggested_pauses[]`: danh sách gợi ý các `ply` đáng chú ý (`ply`, `number`, `color`, `san`, `label`, `sacrifice`, `reason`). **Chỉ mang tính gợi ý — Su Studio không bao giờ tự bật đồng hồ ở Nhịp 2.**
  - `pauses_applied`, `editor_note`.

### 4.2. Nhịp 2 — `mode: "chess_replay"` (Biên tập & xuất MP4 9:16)

**Avatar khi xuất MP4.** Chế độ `auto` đọc tên từ JSON hoặc header PGN. Với tên đầy đủ, hệ thống tìm bài về cờ vua trên Wikipedia tiếng Anh. Với username, hệ thống ưu tiên nền tảng ghi trong `Site` của PGN. Nếu không có nền tảng thì thử Chess.com rồi Lichess. Với tài khoản trùng tên giữa các nền tảng, hãy chỉ định rõ nguồn. Lichess có thể chỉ cung cấp tên thật hoặc flair. Khi không có ảnh phù hợp hoặc mạng lỗi, video vẫn giữ ký hiệu bên Trắng và Đen. Liên kết nguồn đã dùng nằm trong `avatar_sources.w` và `avatar_sources.b` của manifest để biên tập viên kiểm tra tác giả và điều kiện sử dụng. Nhịp phân tích không tải ảnh.

Xem [examples/chess_replay.json](examples/chess_replay.json) (khai cuộc) và [examples/chess_brilliant.json](examples/chess_brilliant.json) (thí hậu + đồng hồ đếm ngược).

```json
{
  "mode": "chess_replay",
  "title": "Bạn có dám thí hậu?",
  "fen": "r5k1/5ppp/8/4Q3/8/1q6/5PPP/4R1K1 w - - 0 1",
  "moves": ["Qe8+", "Rxe8", "Rxe8#"],
  "orientation": "white",
  "analysis_enabled": true,
  "stockfish_depth": 14,
  "style_preset": "classic",
  "show_opening": true,
  "show_badges": true,
  "show_move_notation": false,
  "dramatic_brilliant": true,
  "move_labels": {},
  "intro_seconds": 0.9,
  "move_seconds": 2.2,
  "hold_end": 1,
  "pauses": {
    "1": {
      "seconds": 4,
      "prompt": "Dừng video lại và tìm nước thí hậu thiên tài cho Trắng!",
      "show_countdown": true
    }
  },
  "notes": {
    "1": "Hậu chiếu, buộc xe đen rời a8.",
    "2": "Xe đen ăn hậu. Đến lượt Trắng.",
    "3": "Ba tốt chặn đường thoát của vua đen."
  },
  "timings": {},
  "bgm_track": "the_escalation",
  "bgm_volume": 0.23,
  "sfx_volume": 0.45,
  "send_telegram": false
}
```

**4 bộ Theme đồng bộ hoàn chỉnh (`style_preset`) + Gợi ý ghép nhạc nền để KHÔNG BỊ LẠC QUẺ:**
*(Khi Muse bỏ trống `bgm_track`, Su Studio sẽ **tự động chọn đúng nhóm nhạc của `style_preset`**, nên chỉ cần chọn `style_preset` là hình ảnh + font + quân cờ + texture bàn cờ + nhạc nền đã ăn khớp 100%!)*

| `style_preset` (và alias) | Thiết kế quân & Môi trường đồng bộ | Nhóm nhạc tự động | 1–2 bài nhạc khuyên dùng (`bgm_track`) |
|---|---|---|---|
| `"classic"` *(mặc định)* | Quân Staunton cổ điển · bàn kem–đen lì (`#EFECE6`/`#5A5651`) · nền tối `#141413` · font `Be Vietnam Pro` · vàng đồng `#D6B46C` | `"chess"` | `measured_paces` (trầm sâu trí tuệ), `the_escalation` (dồn dập cao trào), `constance` (kịch tính tàn cuộc) |
| `"modern_pop"` (`pop`, `anarcandy`) | Quân pop-art `anarcandy` · nền giấy kem chấm halftone risograph · khung comic viền mực + bóng cứng · font `Paytone One` · hồng san hô & vàng | `"chess_pop"` | `funk_game_loop` (funky groove năng động), `pamgaea` (pop hiện đại sôi nổi) |
| `"8bit"` (`pixel`, `retro`) | Quân `pixel` 8-bit sắc cạnh · màn hình CRT scanlines + khung arcade vàng · ô bàn cờ dither pixel · đồng hồ vuông + thanh khối · font `VT323` & `Chakra Petch` | `"chess_8bit"` | `bit_quest` (chiptune phiêu lưu 8-bit), `8bit_dungeon_boss` (nhạc đánh boss 8-bit cực căng) |
| `"avant"` (`avant_garde`, `pirouetti`, `gallery`) | Quân hình học tối giản `pirouetti` · poster bảo tàng Thụy Sĩ giấy mỹ thuật + lưới hairline · bàn cờ vân đá travertine–basalt · font serif `Playfair Display` · đỏ Bauhaus | `"chess_avant"` | `cool_vibes` (vibraphone & jazz bảo tàng tối giản), `bass_walker` (double-bass nghệ thuật tinh tế) |

**Đầy đủ 100% tham số `ChessReplay`:**

| Trường | Kiểu | Mặc định | Miền giá trị & Quy tắc validate |
|---|---|---|---|
| `mode` | string | bắt buộc | `"chess_replay"` |
| `title` | string | bắt buộc | `1..70` ký tự |
| `pgn` | string | `""` | Tối đa `30000` ký tự. Chọn **hoặc `pgn` hoặc `moves`** (không truyền cả hai, không bỏ trống cả hai). Nếu dùng `pgn` với thế cờ tùy chỉnh, đặt `[SetUp "1"]` và `[FEN "..."]` trong header PGN, **không** truyền thêm trường `fen`. |
| `moves` | `list[str]` | `[]` | `1..300` nước đi chuẩn SAN (mỗi nước `1..12` ký tự, vd `["e4","e5","Nf3"]`). Nước đi sai luật sẽ báo lỗi dừng tác vụ. |
| `fen` | string | `""` | Tối đa `120` ký tự. Chỉ dùng kèm `moves` khi bắt đầu giữa ván. |
| `orientation` | enum | `"white"` | `"white"` \| `"black"` (góc nhìn phía dưới bàn cờ) |
| `white` | string | `""` | Tối đa `35` ký tự. Ghi đè tên bên Trắng (mặc định lấy header `White` của PGN hoặc `"Trắng"`). |
| `black` | string | `""` | Tối đa `35` ký tự. Ghi đè tên bên Đen (mặc định lấy header `Black` của PGN hoặc `"Đen"`). |
| `show_avatars` | bool | `true` | Bật avatar cạnh tên kỳ thủ. Đặt `false` để không truy vấn dịch vụ ảnh. |
| `white_avatar`, `black_avatar` | string | `"auto"` | Chọn riêng theo màu quân. Ví dụ `"chess.com:hikaru"`, `"lichess:DrNykterstein"`, `"wikimedia:Magnus Carlsen"`. Dùng `"none"` để tắt một bên. |
| `analysis_enabled` | bool | `true` | `true` chạy Stockfish; `false` bỏ Stockfish nhưng vẫn tra sách khai cuộc và dùng `move_labels`. |
| `stockfish_depth` | int | `14` | `8..16` (giới hạn `500.000` nodes/thế; độ sâu thực ghi vào manifest). |
| `show_opening` | bool | `true` | Hiện mã ECO & tên khai cuộc ở **dưới cùng** (dữ liệu Lichess CC0 ngoại tuyến, khớp theo FEN kể cả đổi thứ tự nước đi). |
| `show_badges` | bool | `true` | Chỉ hiện **icon đánh giá trực tiếp trên ô bàn cờ** (không hiện dòng chữ diễn giải phía dưới). |
| `show_move_notation` | bool | `false` | Mặc định **tắt** ghi chú ký hiệu nước đi (như `23. Be7#`) bên cạnh tên kỳ thủ; đặt `true` để bật lại. |
| `dramatic_brilliant` | bool | `true` | Bật/tắt hiệu ứng dramatic cho nước `brilliant` (spotlight bàn cờ, vòng xung kích teal, sao 4 cánh, rung nhẹ & sub-bass/chime). |
| `result` | enum | `"auto"` | Hiển thị icon kết thúc trên ô Vua ở nước cuối (`#` chiếu hết, cờ trắng đầu hàng `resign`, vương miện thắng, `½` hòa): `"auto"` (tự nhận chiếu hết hoặc PGN `1-0`/`0-1`/`1/2-1/2` không chiếu hết → đầu hàng), `"white_resign"`, `"black_resign"`, `"draw"`, `"none"`. |
| `style_preset` | enum | `"classic"` | `"classic"` \| `"modern_pop"` (`pop`, `anarcandy`) \| `"8bit"` (`pixel`, `retro`) \| `"avant"` (`avant_garde`, `pirouetti`, `gallery`). Đổi đồng bộ quân cờ, màu & texture bàn cờ, nền, font chữ và tự chọn đúng nhóm nhạc nền tương ứng. |
| `move_labels` | `dict[int, Label]` | `{}` | Ghi đè nhãn theo `ply` (`1..len(moves)`). Các giá trị hợp lệ gồm `"book"`, `"brilliant"`, `"great"`, `"best"`, `"excellent"`, `"good"`, `"inaccuracy"`, `"mistake"`, `"blunder"`, `"miss"`, `"forced"`, `"none"`. Ví dụ `{"1":"none","2":"","3":null}` ẩn nhãn cả ba lượt. Bỏ khóa của lượt nào thì hệ thống tự đánh giá lượt đó. Nhãn engine ban đầu được giữ trong `auto_label`. |
| `pauses` | `dict[int, ChessPause \| str]` | `{}` | **100% do biên tập viên chỉ định**, đánh số theo `ply` (`1..len(moves)`), chèn thẻ đồng hồ đếm ngược gọn **phía trên bàn cờ ngay trước khi nước đi `ply` được thực hiện**. Bỏ trống = không có đồng hồ. Có thể truyền string rút gọn (tự chuyển thành `{"prompt": "<str>", "seconds": 4}`) hoặc object `ChessPause` bên dưới. |
| `intro_seconds` | float | `1.0` | `0..10` giây giữ bàn cờ ban đầu trước nước 1 (hoặc trước pause của nước 1). |
| `move_seconds` | float | `1.2` | `0.4..30` giây mặc định cho mỗi nước đi. |
| `hold_end` | float | `2.0` | `0..15` giây giữ khung hình cuối sau nước cuối cùng. |
| `timings` | `dict[int, float]` | `{}` | Ghi đè thời lượng (`0.4..30` giây) cho từng `ply` (`1..len(moves)`). |
| `notes` | `dict[int, str]` | `{}` | Lời bình hiển thị **phía trên bàn cờ** (dễ đọc ngay tầm mắt) khi nước `ply` diễn ra (mỗi câu tối đa `120` ký tự). |
| `light_square` | `#RRGGBB` \| `null` | theo `style_preset` | Ghi đè màu ô sáng bàn cờ (để `null` để dùng đúng màu của `style_preset`). |
| `dark_square` | `#RRGGBB` \| `null` | theo `style_preset` | Ghi đè màu ô tối bàn cờ (để `null` để dùng đúng màu của `style_preset`). |
| `accent` | `#RRGGBB` \| `null` | theo `style_preset` | Ghi đè màu nhấn (để `null` để dùng đúng màu của `style_preset`). |
| `bgm_track` | string | tự khớp `style_preset` | Để trống để tự chọn đúng nhóm nhạc theo `style_preset` (`chess`, `chess_pop`, `chess_8bit`, `chess_avant`), hoặc truyền trực tiếp tên nhóm/tên bài (xem bảng ghép nhạc ở trên & mục 9.5), hoặc `"none"` tắt nhạc. |
| `bgm_volume` | float | `0.11` | `0.0..0.45` (đặt `0` hoặc `bgm_track: "none"` để tắt nhạc). |
| `bgm_start_sec` | float | `0.0` | `0.0..300.0` giây bắt đầu trích đoạn nhạc. |
| `bgm_fade_out_sec` | float | `2.0` | `0.2..6.0` giây nhỏ dần cuối video. |
| `sfx_volume` | float | `0.45` | `0.0..1.0` (tiếng đặt/ăn quân gỗ + tiếng tick đếm ngược & chime mở lời giải; đặt `0` để tắt SFX). |
| `custom_caption` | string | `""` | Ghi đè tiêu đề trong `caption` (tự nối thêm `music_credit` nếu dùng nhạc CC BY 4.0). |
| `source_url` | string | `""` | Link nguồn lưu vào manifest / Telegram. |
| `send_telegram` | bool | `true` (CI) | Đặt `false` để không gửi Telegram. |
| `publish_note` | string | `""` | Ghi chú hiển thị khi gửi Telegram. |

**Cấu trúc từng mục `ChessPause` trong `pauses` (`extra="forbid"` — không truyền trường lạ):**

| Trường | Kiểu | Mặc định | Miền giá trị & Hành vi |
|---|---|---|---|
| `seconds` | float | `4.0` | `1.0..15.0` giây đếm ngược trước nước đi `ply`. |
| `prompt` | string | `"Tìm nước đi tốt nhất!"` | `1..120` ký tự — lời nhắc ngắn hiển thị gọn ngay cạnh đồng hồ đếm ngược. |
| `cta` | string | `""` | `0..42` ký tự — mặc định để trống (bỏ dòng `"DỪNG VIDEO · SUY NGHĨ"` để hộp gọn gàng hơn); chỉ hiển thị nếu biên tập viên chủ động điền. |
| `show_countdown` | bool | `true` | `true` hiện đồng hồ đếm giây + thanh tiến độ; `false` chỉ hiện thẻ lời nhắc + thanh tiến độ. |
| `accent` | `#RRGGBB` \| `null` | `null` | Màu nhấn của thẻ & viền bàn cờ khi dừng (mặc định lấy theo `style_preset`, tự chuyển màu khẩn cấp ở 1/3 thời gian cuối). |

- **Giới hạn tổng thời lượng video:** tối đa **`180` giây** (tính cả `intro_seconds`, `pauses`, `timings`/`move_seconds`, `hold_end`).
- **Hành vi khi dừng (`pauses`):** bàn cờ giữ nguyên thế **trước** nước `ply`, giữ highlight nước đối thủ vừa đi (nếu `ply > 1`), chỉ hiện `LƯỢT TRẮNG` / `LƯỢT ĐEN` (tuyệt đối không spoil ký hiệu nước đi), phát tiếng tick mỗi giây ở tối đa 5 giây cuối và chime nhẹ ngay lúc quân cờ di chuyển.
- **Lưu ý phân loại nhãn Stockfish:** Su Studio phân loại dựa trên 2 biến ưu tiên (`MultiPV=2`) và điểm sau nước đi theo công thức riêng, nên có thể khác nhẹ với Game Review của Chess.com hoặc giữa các phiên bản/độ sâu Stockfish. `brilliant` yêu cầu nước tốt/gần tốt nhất (`loss <= 0.02`), có thí quân (`sacrifice >= 2` sau chuỗi ăn lại trên ô đích), vẫn giữ thế (`value >= -50`), và phương án thứ 2 không thắng sẵn (`second.value < 250`).
- **Manifest trả về:** gồm toàn bộ cấu hình + `engine`, `opening`, `fps` (`30`), `timeline[]` (mỗi phần tử có thêm `pause_start`, `pause_seconds`, `pause_prompt`, `pause_cta`, `start`, `land`, `end` tính theo frame), `bgm_track`, `bgm_volume`, `music_credit`, `caption`, `video_file`, `output_name`, `duration`, `size_mb`, `release_url`.

---

## 5. Quiz / Trivia (`mode: "quiz"` hoặc `"trivia"`)

Xem [examples/quiz.json](examples/quiz.json). Video dọc 1080 × 1920, 30 FPS, tối đa `180` giây. Giao diện đã **khóa sẵn 2 bảng màu editorial cố định (`dark` và `light`)** — Muse chỉ chọn `theme_mode`, không chỉnh màu thủ công. Đồng hồ kim mặt tròn chạy trọn 1 chu kỳ 360° (không hiển thị số đếm, không có chữ `"CHỐT ĐÁP ÁN"`), hết giờ đổi màu đáp án đúng và hiện lời giải tối giản trực tiếp trên nền (không lặp chữ cái đáp án).

```json
{
  "mode": "quiz",
  "title": "Thử tài phản xạ",
  "think_seconds": 5,
  "reveal_seconds": 3,
  "theme_mode": "dark",
  "bgm_track": "lobby_time",
  "bgm_volume": 0.22,
  "sfx_volume": 0.6,
  "send_telegram": false,
  "questions": [
    {
      "question": "Bàn cờ vua có bao nhiêu ô?",
      "options": ["32 ô", "48 ô", "64 ô", "81 ô"],
      "answer": "C",
      "explanation": "Có 8 hàng và 8 cột. Bạn tính được 8 × 8 = 64 ô.",
      "think_seconds": 5,
      "reveal_seconds": 3
    }
  ]
}
```

**Đầy đủ 100% tham số `Quiz`:**

| Trường | Kiểu | Mặc định | Miền giá trị & Quy tắc validate |
|---|---|---|---|
| `mode` | string | bắt buộc | `"quiz"` hoặc `"trivia"` |
| `title` | string | bắt buộc | `1..70` ký tự |
| `questions` | `list[Question]` | bắt buộc | `1..40` câu hỏi theo đúng thứ tự Muse đặt |
| `think_seconds` | float | `5.0` | `1..30` giây cho 1 chu kỳ đồng hồ 360° mặc định mỗi câu |
| `reveal_seconds` | float | `3.0` | `0.4..30` giây hiện đáp án & lời giải mặc định mỗi câu |
| `theme_mode` | enum | `"dark"` | `"dark"` (than ấm `#171614` + vàng đồng `#E0A443`) \| `"light"` (giấy trắng `#F6F5F2` + mực đen `#181715` + đồng `#B5781E`) |
| `bgm_track`, `bgm_volume`, `bgm_start_sec`, `bgm_fade_out_sec` | như Chess | `"trivia"`, `0.11` | Mặc định chọn ngẫu nhiên 3 bài nhóm `trivia` (`lobby_time`, `cipher`, `funkorama`); tắt bằng `"none"` hoặc `0` |
| `sfx_volume` | float | `0.45` | `0.0..1.0` (tiếng tick 3 giây cuối + chuông hiện đáp án) |
| `custom_caption`, `source_url`, `send_telegram`, `publish_note` | như Chess | — | Metadata & Telegram |

**Cấu trúc từng `Question` (`extra="forbid"`):**

| Trường | Kiểu | Bắt buộc | Miền giá trị & Quy tắc validate |
|---|---|---|---|
| `question` | string | Có | `1..160` ký tự |
| `options` | `list[str]` | Có | `2..5` phương án, mỗi phương án `1..85` ký tự, **không trùng nhau** (không phân biệt hoa/thường) |
| `answer` | string | Có | 1 chữ cái in hoa `^[A-E]$` và **phải nằm trong phạm vi độ dài `options`** (vd 3 options chỉ nhận `A`/`B`/`C`) |
| `explanation` | string | Không (`""`) | Tối đa `155` ký tự — lời giải hiện sau khi hết giờ |
| `think_seconds` | float \| `null` | Không (`null`) | `1..30` giây — ghi đè riêng câu này |
| `reveal_seconds` | float \| `null` | Không (`null`) | `0.4..30` giây — ghi đè riêng câu này |

- **Manifest trả về:** `timeline[]` gồm `{number, start, reveal, end, answer}` (tính theo frame ở 30 FPS; `end` là frame đầu tiên sau phân đoạn) + `bgm_track`, `music_credit`, `caption`, `duration`, `size_mb`.

---

## 6. Data Story · Quy Trình 2 Nhịp (Kéo Dữ Liệu Thật `data_fetch` → Dựng Bar Chart Race `data_story`)

### 6.1. Nhịp 1 — `mode: "data_fetch"` (Kéo số liệu vĩ mô & cổ phiếu thật, không xuất MP4)

Chế độ siêu nhanh (~3–8s cục bộ / ~18s trên CI — bỏ qua FFmpeg, Playwright, Stockfish), kéo dữ liệu thật từ **5 nguồn chính thức** rồi chuẩn hóa sẵn thành mảng `periods` + `series` và **`draft_data_story`** (đã khớp 100% luật validate của `DataStory`) trong `manifest.json` để Muse AI chỉ cần đọc, viết `title` + `notes` rồi gửi thẳng vào Nhịp 2 `mode: "data_story"`.

- **5 `provider` hỗ trợ:**
  1. **`"ssi"` (SSI FastConnect Data API v2 — Chứng khoán Việt Nam):** dùng `SSI_CONSUMER_ID` & `SSI_CONSUMER_SECRET` từ Secrets/`.env`. Kéo giá cổ phiếu nhiều năm (`DailyOhlc`, tự chia lô & phân trang) hoặc chỉ số (`DailyIndex`: `VNINDEX`, `VN30`, `HNXIndex`, `HNXUpcomIndex`). Hỗ trợ cực hay cho Data Race cổ phiếu: `metric: "invest_100m"` (*đầu tư 100 triệu VNĐ từ mốc đầu thành bao nhiêu triệu*), `"close_k"` (nghìn VNĐ), `"close"` (VNĐ), `"value_bn"` (giá trị giao dịch tỷ VNĐ), `"volume"`. Xem [examples/data_fetch_ssi.json](examples/data_fetch_ssi.json).
  2. **`"fred"` (Federal Reserve Economic Data — Vĩ mô Mỹ & toàn cầu):** dùng `FRED_API_KEY` từ Secrets/`.env`. Kéo mọi mã FRED (`FEDFUNDS`, `GS10`, `CPIAUCSL`, `UNRATE`, `GDP`, `GFDEBTN`, `DCOILWTICO`, `DEXUSVN`...). Hỗ trợ thêm `query_type: "search"` + `search_text` để Muse AI tự tra mã series mới không cần đoán. Xem [examples/data_fetch_fred.json](examples/data_fetch_fred.json).
  3. **`"imf"` (IMF DataMapper API — Vĩ mô quốc gia 1980–2030, miễn phí không cần key):** tự ánh xạ mã ISO-2/ISO-3 (`US`, `CN`, `JP`, `DE`, `IN`, `GB`, `FR`, `VN`...) sang **tên tiếng Việt chuẩn + icon cờ vector `flag:xx`**. Các mã phổ biến: `NGDPD` (GDP danh nghĩa tỷ USD), `NGDPDPC` (GDP/người USD), `NGDP_RPCH` (tăng trưởng GDP thực %), `PCPIPCH` (lạm phát CPI %), `GGXWDG_NGDP` (nợ công % GDP), `LUR` (thất nghiệp %).
  4. **`"worldbank"` (World Bank API v2 — miễn phí không cần key):** tự ánh xạ cờ quốc gia + tên tiếng Việt. Mã phổ biến: `NY.GDP.MKTP.CD` (GDP tỷ USD), `NY.GDP.PCAP.CD` (GDP/người), `SP.POP.TOTL` (dân số triệu người), `BX.KLT.DINV.CD.WD` (FDI ròng tỷ USD).
  5. **`"vnstock"` (Vnstock Gen 6):** nếu chạy trên máy có cài `vnstock` gen 6 thì gọi trực tiếp `Market(vnstock_source).equity(...).ohlcv(...)`; nếu chạy trên GitHub Actions runner chưa đăng ký thiết bị Vnstock sẽ **tự động chuyển sang SSI FastConnect (`fallback_to_ssi: true`)** để không tốn giới hạn thiết bị tài khoản Vnstock.

**Ví dụ gọi kéo cổ phiếu VN qua SSI FastConnect:**
```json
{
  "mode": "data_fetch",
  "provider": "ssi",
  "kind": "stock",
  "metric": "invest_100m",
  "title": "Đầu tư 100 triệu vào cổ phiếu VN từ 2020",
  "symbols": [
    {"symbol": "FPT", "name": "FPT", "icon": "domain:fpt.com.vn", "color": "#EA580C"},
    {"symbol": "VCB", "name": "Vietcombank", "icon": "domain:vietcombank.com.vn", "color": "#15803D"},
    {"symbol": "HPG", "name": "Hòa Phát", "icon": "domain:hoaphat.com.vn", "color": "#1D4ED8"},
    {"symbol": "MWG", "name": "Thế Giới Di Động", "icon": "domain:thegioididong.com", "color": "#CA8A04"},
    {"symbol": "TCB", "name": "Techcombank", "icon": "domain:techcombank.com", "color": "#DC2626"},
    {"symbol": "VNM", "name": "Vinamilk", "icon": "domain:vinamilk.com.vn", "color": "#0369A1"}
  ],
  "start": "2020-01-01",
  "end": "2026-12-01",
  "frequency": "quarterly",
  "style_preset": "classy",
  "send_telegram": false
}
```

**Ví dụ kéo GDP quốc gia từ IMF (tự gắn cờ vector):**
```json
{
  "mode": "data_fetch",
  "provider": "imf",
  "indicator": "NGDPD",
  "countries": ["US", "CN", "JP", "DE", "IN", "GB", "FR", "VN"],
  "start_year": 2005,
  "end_year": 2026,
  "title": "Cuộc đua GDP các nền kinh tế lớn",
  "style_preset": "classy",
  "send_telegram": false
}
```

**Ví dụ tìm mã series trên FRED (không cần đoán mã):**
```json
{
  "mode": "data_fetch",
  "provider": "fred",
  "query_type": "search",
  "search_text": "consumer price index vietnam",
  "limit": 10,
  "send_telegram": false
}
```

**Đầy đủ 100% tham số `DataFetchRequest` (`mode: "data_fetch"` / `"macro_fetch"` / `"market_fetch"`):**

| Trường | Kiểu | Mặc định | Áp dụng & Ghi chú |
|---|---|---|---|
| `provider` | enum | bắt buộc | `"ssi"` \| `"fred"` \| `"imf"` \| `"worldbank"` \| `"vnstock"` |
| `query_type` | enum | `"fetch"` | `"fetch"` (kéo số liệu) \| `"search"` (tìm mã series trên FRED) |
| `search_text`, `limit` | string, int | `""`, `15` (`1..50`) | Dùng khi `provider: "fred"` và `query_type: "search"` |
| `symbols` / `series` | `list[str \| SeriesItem]` | `[]` | Danh sách mã cổ phiếu/chỉ số (`ssi`/`vnstock`) hoặc mã series (`fred`). Mỗi phần tử có thể là chuỗi (vd `"FPT"`) hoặc object `{id/symbol, name, color, icon, scale}` |
| `kind` | enum | `"stock"` | Chỉ dùng cho `ssi`: `"stock"` (`DailyOhlc`) \| `"index"` (`DailyIndex` như `VNINDEX`, `VN30`, `HNXIndex`) |
| `metric` | enum | `"close_k"` | Dùng cho `ssi`/`vnstock`: `"close"` (VNĐ), `"close_k"` (nghìn VNĐ), `"invest_100m"` (giá trị khoản đầu tư 100 triệu VNĐ từ kỳ đầu), `"index_100"` (chỉ số gốc 100), `"volume"`, `"value_bn"` (tỷ VNĐ) |
| `start`, `end` | `YYYY-MM-DD` | `"2015-01-01"` (`fred`) / `"2020-01-01"` (`ssi`), hôm nay | Khoảng thời gian lấy dữ liệu (`ssi`/`fred`/`vnstock`) |
| `frequency` | enum | `"monthly"` | `"yearly"` (`YYYY`) \| `"quarterly"` (`YYYY-MM` cuối quý) \| `"monthly"` (`YYYY-MM`) \| `"daily"` (`YYYY-MM-DD`, tự lấy mẫu tối đa 200 mốc) |
| `aggregation` | enum | `"last"` | `"last"` \| `"avg"` \| `"sum"` \| `"max"` (khi gộp vào từng kỳ; `volume`/`value_bn` mặc định `sum`) |
| `transform` | enum | `"raw"` | Dùng cho `fred`: `"raw"` \| `"yoy_pct"` (% tăng trưởng cùng kỳ) \| `"index_100"` (quy về mốc 100) |
| `indicator` | string | `"NGDPD"` (`imf`) / `"NY.GDP.MKTP.CD"` (`worldbank`) | Mã chỉ tiêu vĩ mô cho `imf` / `worldbank` |
| `countries` | `list[str]` | 8 nền kinh tế lớn + `VN` | Mã ISO-2 hoặc ISO-3 cho `imf` / `worldbank` |
| `start_year`, `end_year` | int | `2010`, `2026` (`1960..2035`) | Khoảng năm cho `imf` / `worldbank` |
| `scale`, `decimals`, `unit`, `title`, `style_preset` | — | tự động theo nguồn | Tùy chỉnh hệ số nhân, chữ số thập phân, đơn vị, tiêu đề & preset cho `draft_data_story` |
| `vnstock_source`, `fallback_to_ssi` | string, bool | `"ssi"`, `true` | Nguồn dữ liệu của `vnstock` gen 6 & bật tự fallback SSI nếu runner chưa cài `vnstock` |

- **Manifest trả về của `data_fetch`:** gồm `provider`, `actual_provider`, `source_label`, `source_url`, `periods[]`, `series[]`, `summary` (`periods_count`, `series_count`, `first_period`, `last_period`, `leader_start`, `leader_end`), và **`draft_data_story`** (object JSON hoàn chỉnh dùng thẳng cho Nhịp 2 `mode: "data_story"`). Tuyệt đối không ghi bất kỳ API key hay token nào vào manifest.

### 6.2. Nhịp 2 — `mode: "data_story"` (Biên tập & xuất Bar Chart Race MP4 9:16)

Video 1080 × 1920, 30 FPS. Renderer giữ **lề trái 80 px, phải 96 px, trên 230 px và dưới 280 px** cho nội dung ở mọi `top_n`. Lề phải rộng hơn để chừa chỗ cho các nút TikTok. M004 không cần thêm khoảng trắng vào nhãn hay chỉnh padding trong JSON. Khi duyệt bản render, kiểm tra khung có tên dài nhất và giá trị lớn nhất. Giữ nguyên khung 9:16 khi đăng, tránh phóng to làm mất lề.

- **Header** hiển thị ghi chú (`captions` theo giây hoặc `notes` theo mốc có khoá tối thiểu `note_min_seconds`, nếu có) và mốc thời gian (`time_step`). Video ẩn `subtitle`.
- **Biểu đồ** mặc định có nền trắng, thanh vuông góc và ẩn số thứ tự (`show_rank: false`). Cờ hoặc logo nằm trước tên. Đơn vị (`unit`) nằm ở dòng riêng dưới biểu đồ, căn phải.
- **Footer** hiển thị tiêu đề và nguồn nếu bật `show_source`. Thông tin nhạc (`music_credit`) nằm trong `manifest.json` và `caption`. Renderer cố định chiều cao header và footer để biểu đồ không nhảy khi đổi mốc thời gian.

Xem [examples/browser_story.json](examples/browser_story.json) (mẫu `modern` `%`), [examples/race_countries.json](examples/race_countries.json) (mẫu `classy` kem-đen cờ quốc gia + số nguyên hàng đơn vị) và [examples/race_absolute.json](examples/race_absolute.json) (mẫu `playful` Top 20 co giãn trục).

**Đầy đủ 100% tham số `DataStory`:**

| Trường | Kiểu | Mặc định | Miền giá trị & Quy tắc validate |
|---|---|---|---|
| `mode` | string | bắt buộc | `"data_story"` |
| `title` | string | bắt buộc | `1..70` ký tự — hiển thị lớn ở **Footer (dưới cùng)** |
| `subtitle` / `scope` | string | `""` | Tùy chọn (giữ tương thích ngược JSON cũ, **không hiển thị trên khung hình video**) |
| `source_label` | string | `""` | `0..60` ký tự (bắt buộc nếu `show_source: true`; có thể để trống khi `show_source: false`) |
| `source_url` | string | `""` | Link nguồn lưu vào manifest |
| `show_source` | bool | `true` | Bật/tắt dòng nguồn ở Footer |
| `style_preset` | enum | `"modern"` | `"modern"` (hiện đại: đen-trắng-đỏ), `"classy"` (kem-đen + vàng đồng), `"playful"` (vui nhộn: san hô-vàng cúc nhiều màu). Có thể ghi đè từng màu qua `theme.*`. |
| `time_step` | int \| `null` | `null` | `1..1000` — chế độ bước nhảy đơn vị thời gian hiển thị (vd `1`, `2`, `5`, `10`, `100` năm/tháng/ngày tùy định dạng `periods`). Để `null` để hiện đúng nhãn mốc `periods`/`date_labels`. |
| `data_mode` | enum | `"percent"` | `"percent"` (giá trị `0..100`, `unit` tự là `"%"`, không chấp nhận `unit` khác) \| `"absolute"` (số không âm `0..1e15`, **không** dùng `unit: "%"`) |
| `unit` | string | `""` (`"%"` nếu `percent`) | Tối đa `24` ký tự — hiển thị ngay trong vùng chart (vd `"lượt"`, `"đầu đạn"`, `"tỷ USD"`) |
| `periods` | `list[str]` | bắt buộc | `2..200` mốc **tăng dần, không trùng**, định dạng `YYYY`, `YYYY-MM` hoặc `YYYY-MM-DD` |
| `series` | `list[Series]` | bắt buộc | `2..100` ứng viên, tên `name` duy nhất |
| `top_n` | int | `20` | `1..24` số hàng hiển thị (tự giới hạn theo số ứng viên; từ 10 hàng trở lên tự thu gọn chữ) |
| `scale_mode` | enum | `"auto"` | `"auto"` (cố định vị trí vạch chia, giữ chung thang đo khi giá trị dẫn đầu dao động nhẹ, chỉ đổi nhãn lúc chuyển thang) \| `"fixed"` (giữ nguyên thang đo toàn video) |
| `decimals` | int \| `null` | `1` (`percent`) / `0` (`absolute`) | `0..4` chữ số thập phân (ưu tiên `0` hàng đơn vị cho `absolute`) |
| `compact` | bool | `false` | `false` giữ đủ số hàng đơn vị (vd `145.823`); `true` rút gọn K/M/B |
| `show_grid` | bool | `true` | Hiện lưới trục dọc |
| `show_rank` | bool | `false` | Bỏ số thứ tự mặc định (đặt `true` nếu muốn bật lại) |
| `show_icons` | bool | `true` | Hiện cờ/logo/icon ngay trước tên ứng viên |
| `show_values` | bool | `true` | Hiện số liệu chạy liên tục bên cạnh thanh |
| `highlight` | `list[str]` | `[]` | Đánh dấu các `name` bằng vạch màu cạnh thanh. Mọi tên phải khớp chính xác trong `series`. Chỉ hàng bị vượt mờ đi khi hai thanh giao nhau và rõ lại ngay khi tách ra. |
| `date_labels` | `dict[str, str]` | `{}` | Đổi nhãn hiển thị cho mốc — **mọi key phải nằm trong `periods`** |
| `notes` | `dict[str, str]` | `{}` | Bình luận gắn theo mốc hiển thị **trên cùng ở Header** (giữ đến mốc tiếp theo; đặt `""` để xóa) — **mọi key phải nằm trong `periods`**. Bị ghi đè nếu truyền `captions`. |
| `note_min_seconds` | float | `2.5` | `0..30` giây — thời lượng hiển thị **tối thiểu** cho mỗi câu trong `notes` (độc lập với tốc độ nhảy năm `time_step`). Ví dụ năm nhảy 0,6s/năm nhưng `note_min_seconds: 3` thì mỗi câu vẫn đứng đủ 3 giây rồi mới đổi sang câu kế. Đặt `0` để đổi ngay theo mốc `periods`. |
| `captions` | `list[RaceCaption]` | `[]` | Danh sách bình luận chạy **độc lập hoàn toàn theo giây** (tách rời 100% khỏi `periods`/`time_step`, ưu tiên hơn `notes` nếu cùng truyền; tối đa `200` mục). Xem chi tiết cấu trúc bên dưới. |
| `duration` | float | `18.0` | `4..180` giây (gồm cả `hold_end`; phải đủ ít nhất `0.2s` cho mỗi mốc). Bị ghi đè nếu truyền `period_seconds`. |
| `period_seconds` | `list[float]` \| `null` | `null` | Nếu truyền: độ dài bằng `len(periods)`, mỗi phần tử `0.2..60` giây; tổng `sum(period_seconds) + hold_end` phải trong `4..180` giây. |
| `transition_fraction` | float | `1.0` | `0.15..1.0` (`1.0` chạy liên tục không dừng snapshot giữa các mốc) |
| `hold_end` | float | `1.0` | `0..15` giây giữ khung hình cuối |
| `theme` | `Theme` | lấy theo `style_preset` | Object màu phẳng ghi đè riêng từng section (`extra="forbid"`) |
| `bgm_track`, `bgm_volume`, `bgm_start_sec`, `bgm_fade_out_sec` | như Chess | `"cinematic"`, `0.11` | Nhạc nền |
| `custom_caption`, `send_telegram`, `publish_note` | như Chess | — | Metadata & Telegram |

**Cấu trúc `Series` (`extra="forbid"`):**
- `name`: string `1..24` ký tự, khớp regex `^[\w .+-]+$`, không trùng nhau.
- `color`: màu `#RRGGBB` (bắt buộc).
- `values`: mảng số dài **đúng bằng `len(periods)`**, giá trị `0..1e15` (và `<= 100` nếu `data_mode == "percent"`).
- `icon`: `null` hoặc 1 trong **6 nguồn icon** sau (tối đa `64` ký tự):
  1. **Cờ quốc gia vector (52 cờ offline):** `"flag:<code>"` (vd `"flag:ru"`, `"flag:vn"`), mã 2 chữ (`"ru"`), hoặc emoji cờ (`"🇷🇺"`, `"🇻🇳"`). Danh sách 52 mã: `ae`, `ar`, `at`, `au`, `be`, `br`, `ca`, `ch`, `cl`, `cn`, `co`, `cz`, `de`, `dk`, `eg`, `es`, `eu`, `fi`, `fr`, `gb`, `gr`, `hk`, `id`, `ie`, `il`, `in`, `ir`, `it`, `jp`, `kp`, `kr`, `mx`, `my`, `ng`, `nl`, `no`, `nz`, `ph`, `pk`, `pl`, `pt`, `ru`, `sa`, `se`, `sg`, `th`, `tr`, `tw`, `ua`, `us`, `vn`, `za`.
  2. **`simple-icons` (3.400+ icon thương hiệu offline, tự tô màu thương hiệu chuẩn):** `"si:<slug>"`, vd `"si:youtube"`, `"si:tiktok"`, `"si:apple"`, `"si:nvidia"`, `"si:tesla"`, `"si:spotify"`.
  3. **`@iconify-json/logos` (2.300+ logo màu đầy đủ offline):** `"logo:<name>"`, vd `"logo:python"`, `"logo:react"`, `"logo:google-chrome"`, `"logo:docker-icon"`, `"logo:figma"`, `"logo:aws"`.
  4. **Logo theo tên miền qua Google S2 Favicon (`128px`):** `"domain:<host>"` hoặc truyền thẳng tên miền, vd `"domain:openai.com"` hoặc `"shopee.vn"`, `"vnexpress.net"`.
  5. **Logo cục bộ** trong `assets/browser-logos/` (`chrome`, `firefox`, `internet-explorer_9-11`, `opera`, `safari`) hoặc `assets/icons/<name>.(png|svg)`.
  6. **Emoji bất kỳ** (vd `"🚀"`, `"⚡"`, `"📱"`).

**Cấu trúc `Theme` (`extra="forbid"` — mặc định lấy từ `style_preset`, chỉ truyền nếu muốn ghi đè riêng):**
- **Header:** `header_bg`, `header_text`, `header_muted`.
- **Nội dung (Chart):** `background` (`#FFFFFF`), `text`, `muted`, `grid`.
- **Footer:** `footer_bg`, `footer_text`, `footer_muted`.
- **Nhấn & Hình học thanh:** `accent`, `label_size` (`38`, `22..55`), `bar_ratio` (`0.78`, `0.35..1.0`), `radius` (`0` vuông vức mặc định, `0..32`).

**Cấu trúc `RaceCaption` trong `captions[]` (`extra="forbid"` — bình luận độc lập theo giây):**
- `text`: string `0..140` ký tự (đặt `""` để tạo khoảng trống ẩn chữ).
- `start`: float \| `null` (`0..180` giây). Bỏ trống ở mục đầu = `0`; bỏ trống ở mục sau = tự nối tiếp từ thời điểm kết thúc của mục trước.
- `duration`: float \| `null` (`> 0..180` giây) — thời lượng hiện câu (không truyền đồng thời với `end`).
- `end`: float \| `null` (`> 0..180` giây) — thời điểm kết thúc (không truyền đồng thời với `duration`). Nếu bỏ cả `duration` và `end`, tự kéo dài tới `start` của mục kế (hoặc hết video nếu là mục cuối).
- Các khoảng `[start, end]` phải **tăng dần, không chồng lấn** và `start < duration`.
- Ví dụ nối tiếp không cần tính `start`:
  ```json
  "captions": [
    {"duration": 4, "text": "1985: Nhật Bản áp sát Mỹ về GDP danh nghĩa"},
    {"duration": 4.5, "text": "2001: Trung Quốc gia nhập WTO và bứt tốc"},
    {"duration": 2, "text": ""},
    {"duration": 5, "text": "2010: Trung Quốc vượt Nhật Bản lên vị trí số 2"}
  ]
  ```
- Ví dụ chỉ định chính xác theo mốc giây:
  ```json
  "captions": [
    {"start": 0, "duration": 4, "text": "Khởi đầu cuộc đua"},
    {"start": 6, "end": 11, "text": "Bước ngoặt lớn ở giữa chặng"}
  ]
  ```

- **Manifest trả về:** toàn bộ cấu hình + `engine: "racing-bars"`, `timeline[]` (`{period, start}`), `caption_timeline[]` (`{start, end, text}`), `bgm_track`, `bgm_volume`, `bgm_start_sec`, `bgm_fade_out_sec`, `music_credit`, `caption`, `duration`, `size_mb`.

---

## 7. Reddit (Đăng nhập → Quét → Dựng DOM Thật hoặc Ảnh Chụp Thật)

### 7.1. Nhịp 0 — `mode: "login"` (Kiểm tra / đăng nhập phiên Reddit)

Xem [examples/reddit_login.json](examples/reddit_login.json):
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

### 7.2. Nhịp 1 — `mode: "scrape"` (Quét bài gốc & bình luận cấp 1)

Xem [examples/reddit_scrape.json](examples/reddit_scrape.json):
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

### 7.3. Nhịp 2 — `mode: "storyboard"` (Dựng video từ DOM thật hoặc Ảnh chụp thật)

- **Chế độ A — Chụp DOM Reddit thật** (xem [examples/reddit_live.json](examples/reddit_live.json)):
  - Truyền `source: "reddit"`, `mode: "storyboard"`, `reddit_url`, `scroll_rounds` (`8..45`, mặc định `28`) và mảng `cards[]`.
  - Định danh mỗi thẻ trong `cards[]`: ưu tiên `permalink` từ manifest bước `scrape`; có thể dùng `username` + `match_text` (hoặc `text`) nhưng **phải khớp duy nhất 1 bình luận** (không khớp hoặc trùng nhiều hơn 1 sẽ dừng báo lỗi).
  - Chế độ chữ `text_mode` (đặt chung toàn video hoặc ghi đè trên từng thẻ, mặc định `"auto"`):
    - `"original"`: giữ nguyên chữ gốc trên Reddit.
    - `"replace"`: **bắt buộc** có `translation` (hoặc `display_text`) để thay chữ ngay trong DOM thật nền trắng trước khi chụp (không đăng/sửa bài thật trên Reddit). Với bài gốc (`type: "op"`) có cả tiêu đề và thân bài, dòng đầu trước `\n` là tiêu đề, phần sau `\n` là thân bài.
    - `"auto"`: chỉ thay chữ nếu thẻ có `translation`/`display_text`, không có thì giữ nguyên.
  - Nếu `tts_text` bỏ trống khi `text_mode` thay chữ, Su Studio tự lấy `translation` làm lời đọc; `subtitle_text` mặc định lấy `tts_text`.
- **Chế độ B — Dùng ảnh chụp Reddit thật** (khi bị chặn mạng hoặc dùng ảnh có sẵn, xem [examples/reddit.json](examples/reddit.json)):
  - Đặt `screenshot` ở cấp video hoặc từng thẻ: nhận tên tệp trong `assets/reddit/` (`.png`, `.jpg`, `.jpeg`, `.webp`) **hoặc** URL HTTPS từ đúng 3 host được phép: `i.redd.it`, `preview.redd.it`, `img.buzzfeed.com` (ảnh tối đa 20 triệu pixel).
  - **Bắt buộc** trên mỗi thẻ: `username` (tự bỏ tiền tố `u/` nếu có) và `text` gốc.
  - `crop` (tùy chọn): `[left, top, right, bottom]` theo pixel trên ảnh gốc để cắt 1 thẻ.
  - `text_box` (bắt buộc khi `text_mode` là `replace` hoặc `auto` có `translation`): `[left, top, right, bottom]` theo pixel **sau khi `crop`**, phải nằm trên nền sáng đồng màu (RGB tối thiểu `210` tại góc trên trái `(left, top)`).
  - `font_size` (tùy chọn, tối đa `160`): cỡ chữ khởi điểm khi vẽ đè bản dịch; Su Studio tự thu nhỏ để vừa khung, nếu không vừa sẽ dừng báo lỗi để Muse rút ngắn hoặc tách thẻ.
  - Tùy chọn thêm trên thẻ ảnh chụp: `subreddit`, `likes_count`, `likes_str`.
- **Toàn bộ tham số dựng video chung** (`bg_*`, `bgm_*`, `voice_*`, `transition*`, `subtitle_*`, `cards[]` như `voice`, `emotion`, `sfx`, `image_*`, `pause_after`, `min_duration`...) dùng **giống hệt phần Meta Threads bên dưới**.
- **Lưu ý giới hạn chiều cao thẻ:** thẻ quá cao (khi quy đổi về chiều rộng `< 610px` trong giới hạn `max_height`) sẽ báo lỗi — chia bài dài thành nhiều thẻ cùng `permalink` với từng đoạn ngắn.

---

## 8. Meta Threads (Flow A 2 Nhịp: `scrape` → `storyboard`, & `auto_produce`)

100% ảnh chụp DOM thật từ Meta Threads Dark Mode + nền video khung cảnh Việt Nam 9:16 + animation `card_stack` + Edge-TTS 6 giọng + SFX biểu cảm + phụ đề động 1 hàng nhảy bounce nhận diện màu nền.

### 8.1. Nhịp 1 — `mode: "scrape"` (Cào chữ & metadata, không chụp thừa)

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

### 8.2. Nhịp 2 — `mode: "storyboard"` (Khuyến nghị) & Nhánh `auto_produce`

- Với `mode: "storyboard"`: bắt buộc `threads_url` và mảng `cards[]` theo đúng thứ tự xuất hiện trong video.
- Với nhánh `auto_produce` (bỏ `mode` và không truyền `cards[]`): dùng `threads_url` kèm các bộ lọc `max_comments` (`1..30`, mặc định `6`), `comment_usernames` / `usernames` / `selected_usernames`, `include_usernames` / `pin_usernames`, `exclude_usernames`, `fallback_to_auto_comments` (`false`), `op_override` (object ghi đè OP), `comment_overrides` / `overrides` / `card_overrides` (dict theo username hoặc mảng object có `username`).

### 8.3. Bảng 100% Tham Số Cấp Toàn Video (`payload` — Dùng chung Threads & Reddit)

| Nhóm | Trường (và alias) | Kiểu | Mặc định | Miền giá trị / Lựa chọn |
|---|---|---|---|---|
| **Nguồn** | `mode` | string | `""` | `"scrape"` \| `"storyboard"` \| `""` (`auto_produce`) |
| | `source` | string | `"threads"` | `"threads"` \| `"reddit"` (tự nhận `"reddit"` nếu có `reddit_url`) |
| | `threads_url` / `reddit_url` | URL | `""` | Link bài gốc để chụp DOM thật |
| | `skip_author_chain` | bool | `false` | Bỏ chuỗi bài nối/ghim của chủ bài Threads |
| | `scroll_rounds` | int | `24` (scrape) / `28` (storyboard) | `6..40` (scrape), `8..45` (storyboard), `8..35` (auto) |
| **Nền 9:16** | `bg_category` | string | `"random"` | `"random"` \| `"saigon_street"` \| `"hanoi_street"` \| `"vn_nature"` |
| | `bg_file` | string \| `null` | `null` | Tên file cụ thể (bỏ đuôi `.mp4`) trong kho nền; `"random"`/`"auto"`/`"none"` = tự chọn |
| | `bg_dim` | float | `0.24` | `0.0..0.85` độ làm tối nền |
| | `bg_zoom` | float | `1.0` | `1.0..1.6` phóng to nền |
| | `bg_speed` | float | `1.0` | `0.8..2.0` tốc độ chạy video nền |
| | `use_bg_audio` | bool | `false` | Giữ hay tắt âm thanh gốc của video nền |
| **Chuyển cảnh** | `transition` | string | `"card_stack"` | `"card_stack"` (alias: `stack`, `queue`) \| `"cut"` (alias: `hard_cut`, `none`) |
| | `transition_duration` | float | `0.42` | `0.18..0.90` giây |
| | `card_y_offset` | int | `460` | `160..780` tọa độ Y đặt thẻ (px) |
| **Giọng đọc** | `voice_mode` (hoặc `voice` / `voice_id`) | string | `"mix_rule"` | `"mix_rule"`, 1 trong 6 `voice_id`, hoặc `"no_tts"` |
| | `voices` (alias `allowed_voices`) | `list[str]` / CSV | toàn bộ 6 giọng | Giới hạn tập giọng khi `voice_mode: "mix_rule"` |
| | `op_voice` | string \| `null` | `null` | Ghim giọng cố định cho OP |
| | `op_gender` | string | `"neutral"` | `"male"` \| `"female"` \| `"neutral"` (gợi ý chọn giọng OP khi không ghim `op_voice`) |
| | `voice_speed` (alias `speed`) | string / float | `"1.2x"` | `"natural"` (`0`), hệ số `"0.6x"`–`"2.5x"` (nhân `4.5` âm tiết/s), hoặc số SPS trực tiếp `2.7..11.0` |
| | `speech_sps` | float | `5.4` | `0.0` (tự nhiên) hoặc `2.7..11.0` âm tiết/giây |
| | `tts_volume` | float | `1.0` | `0.0..1.5` âm lượng giọng đọc |
| **Nhạc nền** | `bgm_track` (alias `bgm_file`, `bgm`) | string | tự chọn | Tên bài trong kho, `"random"`/`"auto"`, hoặc `"none"`/`"off"`/`"false"`/`"mute"`/`"0"` để tắt |
| | `bgm_enabled` | bool | `true` | Đặt `false` để tắt nhạc nền |
| | `bgm_volume` | float | `0.11` | `0.0..0.45` |
| | `bgm_start_sec` | float | `0.0` | `0.0..300.0` giây bắt đầu phát nhạc |
| | `bgm_fade_out_sec` | float | `2.0` | `0.2..6.0` giây nhỏ dần cuối video |
| **SFX** | `sfx_enabled` | bool | `true` | Đặt `false` để tắt toàn bộ SFX |
| | `sfx` (alias `transition_sfx`, `sfx_mode`) | string | `""` | SFX chung cho thẻ chưa chỉ định riêng |
| | `op_sfx` | string | `""` | SFX riêng cho OP |
| | `sfx_volume` | float | `1.0` | `0.0..1.5` |
| | `exclude_sfx` (alias `banned_sfx`) | `list[str]` / CSV | `[]` | Danh sách SFX cấm sử dụng |
| **Phụ đề động** | `subtitle_enabled` (alias `subtitles`) | bool | `true` | Bật/tắt phụ đề 1 hàng nhảy bounce đồng bộ `WordBoundary` |
| | `subtitle_palette` | string | `"auto"` | `"auto"` (đo WCAG 2.1 + Hue nền) hoặc 1 trong 7 preset bảng màu |
| | `subtitle_base_color` | `#RRGGBB` \| `null` | `null` | Ghi đè màu chữ thường |
| | `subtitle_active_color` | `#RRGGBB` \| `null` | `null` | Ghi đè màu từ đang đọc |
| | `subtitle_stroke_color` | `#RRGGBB` \| `null` | `null` | Ghi đè màu viền chữ |
| | `subtitle_font_size` | int | `74` | `46..104` px |
| | `subtitle_y` | int | `1520` | `1220..1720` tọa độ Y (px) |
| | `subtitle_max_words` | int | `4` | `2..6` từ tối đa mỗi cụm 1 hàng |
| | `subtitle_bounce_scale` | float | `1.22` | `1.05..1.35` biên độ nhảy spring |
| **Ảnh đính kèm** | `show_post_images` | bool | `true` | Bật/tắt ảnh đính kèm toàn video |
| | `post_image_duration` | float | `2.0` | `0.5..15.0` giây cho ảnh `normal` |
| | `post_image_long_duration` | float | `4.0` | `1.0..20.0` giây cho ảnh `long` |
| | `post_image_sfx` | string | `"none"` | SFX chung khi bật ảnh đính kèm |
| **Xuất & Báo cáo** | `custom_caption` | string | `""` | Ghi đè caption mặc định |
| | `send_telegram` | bool | `true` (CI) | `true` / `false` |
| | `publish_note` | string | `""` | Ghi chú gắn vào caption Telegram |

### 8.4. Bảng 100% Tham Số Từng Thẻ (`cards[]` — Dùng chung Threads & Reddit)

| Nhóm | Trường (và alias) | Kiểu | Mặc định | Miền giá trị & Ghi chú |
|---|---|---|---|---|
| **Định danh** | `type` (alias `role`) | string | `"op"` (thẻ 0) / `"comment"` | `"op"` (`main_post`, `main`, `post`), `"comment"`, `"author_chain"` (`chain`, `op_chain`) |
| | `username` (alias `user`) | string | `""` | Tự bỏ `@` / `u/` |
| | `display_name` (alias `name`) | string | `username` | Tên hiển thị |
| | `permalink` | string | `""` | **Khuyến nghị bắt buộc lấy từ `scrape` manifest** để khớp chính xác 100% |
| | `match_text` (alias `text`, `raw_text`) | string | `""` | Đoạn chữ gốc hỗ trợ khớp khi không có `permalink` (và bắt buộc với Reddit `screenshot`) |
| **Reddit dịch** | `text_mode` | string | theo video (`"auto"`) | `"auto"` \| `"original"` \| `"replace"` |
| | `translation` (alias `display_text`) | string | `""` | Bản dịch hiển thị trên thẻ Reddit |
| | `screenshot`, `crop`, `text_box`, `font_size`, `subreddit`, `likes_count`, `likes_str` | — | — | Dùng cho chế độ ảnh chụp Reddit (xem mục 7.3) |
| **Giọng & Nhịp** | `tts_text` (alias `clean_tts_text`) | string | theo text thẻ | Lời đọc Edge-TTS Muse đã biên tập |
| | `voice` (alias `voice_id`) | string | theo `voice_mode` | 1 trong 6 `voice_id` hoặc `"no_tts"` |
| | `voice_speed` | string / float | theo toàn video | Ghi đè tốc độ đọc riêng thẻ này |
| | `pause_after` (alias `tail_pad`) | float \| `null` | `null` | `0.05..5.0` giây nghỉ sau thẻ |
| | `min_duration` (alias `duration`) | float \| `null` | `null` | `0.5..25.0` giây thời lượng tối thiểu của thẻ |
| **Phụ đề** | `subtitle_text` (alias `subtitle`) | string \| `null` | lấy `tts_text` | Câu phụ đề riêng của thẻ |
| | `show_subtitle` | bool | `true` | Tắt/bật phụ đề riêng thẻ |
| | `subtitle_active_color` | `#RRGGBB` \| `null` | `null` | Màu highlight từ đang đọc riêng thẻ |
| **Biểu cảm & SFX** | `emotion` | enum | `"laugh"` | 1 trong 10 nhãn biểu cảm |
| | `sfx` (alias `transition_sfx`, `main_sfx`) | string | `""` | Tên SFX hoặc alias; `""` / `"none"` = không SFX |
| | `sfx_volume` | float \| `null` | `null` | `0.0..1.5` âm lượng SFX riêng thẻ |
| **Ảnh đính kèm** | `show_images` | bool | `true` | Tắt/bật ảnh riêng thẻ |
| | `include_scraped_images` | bool | `false` | `true` để tự lấy ảnh cào được từ DOM thẻ nếu không truyền `image_url` |
| | `image_url` / `image_urls` | string / `list[str]` | `[]` | Link ảnh muốn phóng lớn sau khi đọc thẻ |
| | `image_duration` (alias `image_sec`, `image_seconds`) | float \| `null` | `null` | `0.4..20.0` giây (ưu tiên cao hơn `image_screentime`) |
| | `image_durations` | `list[float]` | `[]` | Thời lượng (`0.4..20.0`s) riêng cho từng ảnh trong `image_urls` |
| | `image_screentime` | enum | `"normal"` | `"normal"` (`2.0s`) \| `"long"` (`4.0s`) |
| | `image_sfx` | string \| `null` | `null` | SFX riêng khi bật ảnh |
| | `image_tts_text` (alias `image_dub`, `image_dub_text`, `preview_tts_text`, `preview_dub`) | string \| `null` | `null` | Lời dub đọc khi ảnh hiện lên (ảnh tự kéo dài vừa đủ câu dub + phụ đề) |
| | `image_tts_texts` (alias `image_dubs`, `preview_dubs`) | `list[str]` | `[]` | Lời dub riêng từng ảnh |
| | `image_voice` (alias `preview_voice`) | string \| `null` | giọng thẻ cha | Giọng đọc riêng khi dub ảnh |
| | `image_voice_speed` (alias `preview_voice_speed`) | string / float | tốc độ thẻ cha | Tốc độ đọc riêng khi dub ảnh |
| | `image_subtitle_text` (alias `image_subtitle`, `preview_subtitle`) | string \| `null` | lấy dub ảnh | Phụ đề riêng khi dub ảnh |
| | `image_subtitle_texts` | `list[str]` | `[]` | Phụ đề riêng từng ảnh |

---

## 9. Danh Mục Tài Nguyên Thực Tế Trong Kho (Copy/Paste Trực Tiếp)

### 9.1. 6 Giọng Đọc (`voice` / `voice_mode`)
- `nam_hong_bien` — Thanh Niên Hóng Biến
- `nu_ke_chuyen` — Chị Đẹp Kể Phốt
- `chi_google_speed` (alias: `chi_google`) — Chị Google Vô Tri
- `ba_hang_xom` — Bà Hàng Xóm Xéo Xắt
- `khua_tau_hai` — Khứa Tấu Hài Nhây
- `ong_chu_tram_cam` — Ông Chú Bất Lực
- Chế độ đặc biệt: `mix_rule` (trộn đều có quy luật), `no_tts` (tắt giọng đọc).

### 9.2. 10 Nhãn Biểu Cảm (`emotion`)
`laugh`, `happy`, `sad`, `confused`, `angry`, `shock`, `sarcasm`, `cringe`, `approve`, `fear`

### 9.3. 7 Preset Bảng Màu Phụ Đề (`subtitle_palette`)
`auto` (mặc định tự đo nền), `neon_yellow_dark`, `electric_cyan_warm`, `coral_punch_nature`, `lime_pop_warm`, `sunset_orange_cool`, `mint_neon_dark`, `ink_vermilion_light`

### 9.4. 8 Video Nền 9:16 Sẵn Có (`bg_category` & `bg_file`)
- **`saigon_street`**: `saigon_landmark81_sunset`, `saigon_river_golden_sunset`, `saigon_skyline_aerial`
- **`hanoi_street`**: `hanoi_westlake_reflection`, `hanoi_westlake_twilight`
- **`vn_nature`**: `halong_bay_drone`, `ninh_binh_trangan_4k`, `sapa_above_clouds_drone`

### 9.5. Kho Nhạc Nền (`bgm_track`)
- **15 bản nhạc CC BY 4.0 chia theo 6 nhóm mood/theme** (Kevin MacLeod — [incompetech.com](https://incompetech.com/); khi đăng video nhớ giữ dòng `music_credit` tự nối vào `caption`):
  - **Nhóm `"chess"` (`assets/bgm/chess/`, tự động khớp Chess `style_preset: "classic"`):** `measured_paces` (Measured Paces — tối giản trí tuệ), `the_escalation` (The Escalation — dồn dập kịch tính), `constance` (Constance — cao trào tàn cuộc).
  - **Nhóm `"chess_pop"` (`assets/bgm/chess_pop/`, tự động khớp Chess `style_preset: "modern_pop"`):** `funk_game_loop` (Funk Game Loop — funky pop-art groove), `pamgaea` (Pamgaea — pop năng động trẻ trung).
  - **Nhóm `"chess_8bit"` (`assets/bgm/chess_8bit/`, tự động khớp Chess `style_preset: "8bit"`):** `bit_quest` (Bit Quest — chiptune 8-bit cổ điển), `8bit_dungeon_boss` (8bit Dungeon Boss — nhạc đánh boss 8-bit kịch tính).
  - **Nhóm `"chess_avant"` (`assets/bgm/chess_avant/`, tự động khớp Chess `style_preset: "avant"`):** `cool_vibes` (Cool Vibes — vibraphone & jazz bảo tàng tối giản), `bass_walker` (Bass Walker — double-bass nghệ thuật).
  - **Nhóm `"trivia"` (`assets/bgm/trivia/`, mặc định cho `quiz`):** `lobby_time` (Lobby Time — studio sạch sang), `cipher` (Cipher — nhịp đếm suy nghĩ), `funkorama` (Funkorama — vui nhộn phản xạ nhanh).
  - **Nhóm `"cinematic"` (`assets/bgm/cinematic/`, mặc định cho `data_story`):** `five_armies` (Five Armies — hùng tráng), `impact_prelude` (Impact Prelude — khám phá), `interloper` (Interloper — hồi hộp).
  - **Khuyến nghị cho Muse AI:** Với Chess, luôn dùng cặp `style_preset` + nhóm nhạc khớp nhau (hoặc **bỏ trống `bgm_track`** để Su Studio tự chọn đúng nhạc của theme). Có thể truyền tên nhóm (`"chess"`, `"chess_pop"`, `"chess_8bit"`, `"chess_avant"`, `"trivia"`, `"cinematic"`) để chọn ngẫu nhiên trong nhóm, hoặc truyền trực tiếp tên từng bài.
- **8 bản nhạc nền trong `assets/bgm/`** (dùng được cho mọi chế độ):
  - Remix Việt: `em_da_biet_x_khong_sao_ma_em_day_roi_remix`, `roi_em_se_gap_mot_chang_trai_khac_remix`
  - Nhạc nền kể chuyện/hài: `fluffing_a_duck`, `investigations_detective`, `monkeys_spinning_monkeys`, `scheming_weasel`, `sneaky_snitch`, `wii_shop_chill_story`
- **Tắt nhạc nền:** truyền `bgm_track` là `"none"`, `"off"`, `"false"`, `"mute"` hoặc `"0"` (hoặc `bgm_enabled: false`, `bgm_volume: 0`).

### 9.6. Kho 47 SFX Có Sẵn (`sfx`)
- **Meme Việt Nam** (gõ có dấu hay không dấu đều khớp): `oi_zoi_oi` (`ối zồi ôi`), `troi_oi` (`trời ơi`), `cai_gi_day` (`cái gì dậy`), `cai_quan_que` (`cái quần què`), `con_cai_nit` (`còn cái nịt`), `ao_that_day` (`ảo thật đấy`), `troi_oi_khoan_haha` (`troi_oi_khoan`), `chet_chi_linda` (`chết chị linda`)
- **Meme quốc tế:** `airhorn`, `among_us`, `anime_wow` (`wow`), `bonk`, `boom_short`, `bruh`, `cricket`, `crow_caw` (`crow`), `drum_sting` (`ba_dum_tss`), `dun_dun_dun`, `emotional_damage`, `fahhh`, `fart_reverb` (`fart`), `happy_cat`, `huh_cat` (`huh`), `laugh_meme` (`laugh`), `lets_go`, `metal_pipe`, `nani`, `omg_wow` (`omg`), `oof`, `quack`, `record_scratch` (`scratch`), `robert_weide`, `sad_violin` (`violin`), `sheesh`, `slap`, `spongebob_fail`, `to_be_continued`, `vine_boom` (`boom`), `what_the_hell`, `wheeze_laugh` (`wheeze`), `windows_xp_error` (`windows_xp`), `yippee`
- **Chuyển cảnh nhẹ:** `boing`, `ding`, `pop`, `shutter`, `whoosh`
- **Tắt SFX:** `""`, `"none"`, `"off"`, `"false"`, `"mute"`, `"no_sfx"`, `"empty"`, `"0"`.

### 9.7. 5 Biểu Tượng Trình Duyệt Cho `data_story` (`assets/browser-logos/`)
`chrome`, `firefox`, `internet-explorer_9-11`, `opera`, `safari`

### 9.8. Toàn Bộ 13 Tệp Mẫu Trong `examples/`
- [examples/data_fetch_ssi.json](examples/data_fetch_ssi.json) — Data Fetch Nhịp 1 (kéo giá cổ phiếu VN thật từ SSI FastConnect API + quy đổi đầu tư 100 triệu)
- [examples/data_fetch_fred.json](examples/data_fetch_fred.json) — Data Fetch Nhịp 1 (kéo lãi suất Fed & trái phiếu Mỹ từ FRED API)
- [examples/chess_analyze.json](examples/chess_analyze.json) — Chess Nhịp 1 (phân tích Stockfish trả JSON)
- [examples/chess_replay.json](examples/chess_replay.json) — Chess Nhịp 2 (khai cuộc + chiếu hết 4 nước, không pause)
- [examples/chess_brilliant.json](examples/chess_brilliant.json) — Chess Nhịp 2 (thí hậu `!! Brilliant` + đồng hồ đếm ngược `pauses`)
- [examples/quiz.json](examples/quiz.json) — Quiz / Trivia 2–5 lựa chọn
- [examples/browser_story.json](examples/browser_story.json) — Bar Chart Race chế độ `%` + logo
- [examples/race_countries.json](examples/race_countries.json) — Bar Chart Race cờ quốc gia vector (`flag:ru`, `flag:us`...) + số nguyên chạy liên tục hàng đơn vị
- [examples/race_absolute.json](examples/race_absolute.json) — Bar Chart Race chế độ `absolute` Top 20 tự co giãn trục
- [examples/reddit_login.json](examples/reddit_login.json) — Kiểm tra phiên Reddit
- [examples/reddit_scrape.json](examples/reddit_scrape.json) — Quét pool bài + bình luận Reddit
- [examples/reddit_live.json](examples/reddit_live.json) — Dựng Reddit trực tiếp từ DOM thật + dịch nền trắng
- [examples/reddit.json](examples/reddit.json) — Dựng Reddit từ ảnh chụp thật + `crop` & `text_box`

---

## 10. Checklist Tránh Lỗi Thường Gặp

1. **Chess:** Không truyền đồng thời cả `pgn` và `moves`; không truyền `fen` khi dùng `pgn`. `notes`, `timings`, `move_labels`, `pauses` đánh số `ply` từ `1` đến hết số nửa nước (tối đa 300). Nhớ gọi `chess_analyze` trước nếu muốn biết chính xác `ply` nào là `brilliant` rồi mới truyền `pauses`.
2. **Quiz:** `answer` phải là 1 chữ cái in hoa `A..E` nằm trong số lượng `options`; các `options` không được trùng nhau.
3. **Data Story:** `data_mode: "percent"` chỉ nhận `unit` là `""` hoặc `"%"` và mọi số liệu `<= 100`; `data_mode: "absolute"` không được đặt `unit: "%"`. Các key của `notes`, `date_labels` phải nằm trong `periods`; `captions` không chồng lấn thời gian và mỗi mục chỉ chọn `duration` hoặc `end` (ưu tiên `captions` nếu truyền cùng `notes`); `highlight` phải khớp chính xác `series[].name`; `Theme`, `Series`, `RaceCaption` không chấp nhận trường lạ.
4. **Reddit:** Khi `text_mode: "replace"` bắt buộc phải có `translation` (hoặc `display_text`). Luôn lấy `permalink` từ `manifest` của `scrape` để khớp duy nhất. Với ảnh chụp thật, `text_box` phải nằm trên nền sáng (RGB >= 210) sau khi đã `crop`.
5. **Thời lượng:** `chess_replay`, `quiz`, `data_story` giới hạn tối đa `180` giây/video.
