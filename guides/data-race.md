# Bar chart race · M004 · Dude

[Hướng dẫn chung](../MUSE_AI_GUIDE.md) · [Nhật ký TikTok](../integrations/muse/VIDEO_LOGS.md)

1. Nếu đã có dữ liệu, bắt đầu ở `data_story`. Nếu cần tải, dùng `data_fetch` rồi kiểm tra nguồn thật, đơn vị và mốc thời gian trong manifest.
2. Chọn [phần trăm](../examples/browser_story.json) hoặc [giá trị tuyệt đối](../examples/race_absolute.json). Chọn `top_n` và viết lời bình theo diễn biến.
3. Kiểm tra các chuỗi có đủ dữ liệu từng kỳ. `highlight` phải khớp tên ứng viên. Không chồng lời bình. Video tối đa 180 giây.

### Nhịp 1 — `mode: "data_fetch"` (Kéo số liệu vĩ mô & cổ phiếu thật, không xuất MP4)

Chế độ siêu nhanh (~3–8s cục bộ / ~18s trên CI — bỏ qua FFmpeg, Playwright, Stockfish), kéo dữ liệu thật từ **5 nguồn chính thức** rồi chuẩn hóa sẵn thành mảng `periods` + `series` và **`draft_data_story`** (đã khớp 100% luật validate của `DataStory`) trong `manifest.json` để Muse AI chỉ cần đọc, viết `title` + `notes` rồi gửi thẳng vào Nhịp 2 `mode: "data_story"`.

- **5 `provider` hỗ trợ:**
  1. **`"ssi"` (SSI FastConnect Data API v2 — Chứng khoán Việt Nam):** dùng `SSI_CONSUMER_ID` & `SSI_CONSUMER_SECRET` từ Secrets/`.env`. Kéo giá cổ phiếu nhiều năm (`DailyOhlc`, tự chia lô & phân trang) hoặc chỉ số (`DailyIndex`: `VNINDEX`, `VN30`, `HNXIndex`, `HNXUpcomIndex`). Hỗ trợ cực hay cho Data Race cổ phiếu: `metric: "invest_100m"` (*đầu tư 100 triệu VNĐ từ mốc đầu thành bao nhiêu triệu*), `"close_k"` (nghìn VNĐ), `"close"` (VNĐ), `"value_bn"` (giá trị giao dịch tỷ VNĐ), `"volume"`. Xem [examples/data_fetch_ssi.json](../examples/data_fetch_ssi.json).
  2. **`"fred"` (Federal Reserve Economic Data — Vĩ mô Mỹ & toàn cầu):** dùng `FRED_API_KEY` từ Secrets/`.env`. Kéo mọi mã FRED (`FEDFUNDS`, `GS10`, `CPIAUCSL`, `UNRATE`, `GDP`, `GFDEBTN`, `DCOILWTICO`, `DEXUSVN`...). Hỗ trợ thêm `query_type: "search"` + `search_text` để Muse AI tự tra mã series mới không cần đoán. Xem [examples/data_fetch_fred.json](../examples/data_fetch_fred.json).
  3. **`"imf"` (IMF DataMapper API — Vĩ mô quốc gia 1980–2030, miễn phí không cần key):** tự ánh xạ mã ISO-2/ISO-3 (`US`, `CN`, `JP`, `DE`, `IN`, `GB`, `FR`, `VN`...) sang **tên tiếng Việt chuẩn + icon cờ vector `flag:xx`**. Các mã phổ biến: `NGDPD` (GDP danh nghĩa tỷ USD), `NGDPDPC` (GDP/người USD), `NGDP_RPCH` (tăng trưởng GDP thực %), `PCPIPCH` (lạm phát CPI %), `GGXWDG_NGDP` (nợ công % GDP), `LUR` (thất nghiệp %).
  4. **`"worldbank"` (World Bank API v2 — miễn phí không cần key):** tự ánh xạ cờ quốc gia + tên tiếng Việt. Mã phổ biến: `NY.GDP.MKTP.CD` (GDP tỷ USD), `NY.GDP.PCAP.CD` (GDP/người), `SP.POP.TOTL` (dân số triệu người), `BX.KLT.DINV.CD.WD` (FDI ròng tỷ USD).
  5. **`"vnstock"` (Vnstock Gen 6):** nếu chạy trên máy có cài `vnstock` gen 6 thì gọi trực tiếp `Market(vnstock_source).equity(...).ohlcv(...)`; nếu chạy trên GitHub Actions runner chưa đăng ký thiết bị Vnstock sẽ **tự động chuyển sang SSI FastConnect (`fallback_to_ssi: true`)** để không tốn giới hạn thiết bị tài khoản Vnstock.

<details>
<summary>Nguồn dữ liệu, ví dụ truy vấn và tham số data_fetch</summary>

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

**Tham số `DataFetchRequest` (`mode: "data_fetch"` / `"macro_fetch"` / `"market_fetch"`):**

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

</details>

### Nhịp 2 — `mode: "data_story"` (Biên tập & xuất Bar Chart Race MP4 9:16)

Video 1080 × 1920, 30 FPS. Renderer giữ **lề trái 80 px, phải 96 px, trên 230 px và dưới 280 px** cho nội dung ở mọi `top_n`. Lề phải rộng hơn để chừa chỗ cho các nút TikTok. M004 không cần thêm khoảng trắng vào nhãn hay chỉnh padding trong JSON. Khi duyệt bản render, kiểm tra khung có tên dài nhất và giá trị lớn nhất. Giữ nguyên khung 9:16 khi đăng, tránh phóng to làm mất lề.

- **Header** hiển thị ghi chú (`captions` theo giây hoặc `notes` theo mốc có khoá tối thiểu `note_min_seconds`, nếu có) và mốc thời gian (`time_step`). Video ẩn `subtitle`.
- **Biểu đồ** mặc định có nền trắng, thanh vuông góc và ẩn số thứ tự (`show_rank: false`). Cờ hoặc logo nằm trước tên. Đơn vị (`unit`) nằm ở dòng riêng dưới biểu đồ, căn phải.
- **Footer** hiển thị tiêu đề và nguồn nếu bật `show_source`. Thông tin nhạc (`music_credit`) nằm trong `manifest.json` và `caption`. Renderer cố định chiều cao header và footer để biểu đồ không nhảy khi đổi mốc thời gian.

Xem [examples/browser_story.json](../examples/browser_story.json) (mẫu `modern` `%`), [examples/race_countries.json](../examples/race_countries.json) (mẫu `classy` kem-đen cờ quốc gia + số nguyên hàng đơn vị) và [examples/race_absolute.json](../examples/race_absolute.json) (mẫu `playful` Top 20 co giãn trục).

<details>
<summary>Tham số biểu đồ, giao diện và lời bình</summary>

**Tham số `DataStory`:**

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
| `bgm_track`, `bgm_volume`, `bgm_start_sec`, `bgm_fade_out_sec` | tên bài, âm lượng, giây bắt đầu, giây nhỏ dần | `"cinematic"`, `0.1` | Nhạc nền (toàn bộ kho nhạc đã equalize `-16.0 LUFS`) |
| `custom_caption`, `send_telegram`, `publish_note` | chuỗi, riêng `send_telegram` là boolean | — | Metadata & Telegram |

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
  {"captions": [
    {"duration": 4, "text": "1985: Nhật Bản áp sát Mỹ về GDP danh nghĩa"},
    {"duration": 4.5, "text": "2001: Trung Quốc gia nhập WTO và bứt tốc"},
    {"duration": 2, "text": ""},
    {"duration": 5, "text": "2010: Trung Quốc vượt Nhật Bản lên vị trí số 2"}
  ]}
  ```
- Ví dụ chỉ định chính xác theo mốc giây:
  ```json
  {"captions": [
    {"start": 0, "duration": 4, "text": "Khởi đầu cuộc đua"},
    {"start": 6, "end": 11, "text": "Bước ngoặt lớn ở giữa chặng"}
  ]}
  ```

- **Manifest trả về:** toàn bộ cấu hình + `engine: "racing-bars"`, `timeline[]` (`{period, start}`), `caption_timeline[]` (`{start, end, text}`), `bgm_track`, `bgm_volume`, `bgm_start_sec`, `bgm_fade_out_sec`, `music_credit`, `caption`, `duration`, `size_mb`.

</details>

Nhóm nhạc `cinematic` có `five_armies`, `impact_prelude` và `interloper`. Chọn tên bài trong `bgm_track` nếu muốn cố định nhạc.
