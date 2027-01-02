# Chess Replay · M002 · Lil Bro

[Hướng dẫn chung](../MUSE_AI_GUIDE.md) · [Nhật ký TikTok](../integrations/muse/VIDEO_LOGS.md)

1. Gửi [ván cần phân tích](../examples/chess_analyze.json) bằng `chess_analyze`. Nhập PGN hoặc danh sách nước đi.
2. Xem `moves` và `suggested_pauses`. Chọn thời điểm dừng bằng `pauses`. Đặt `move_labels: {"3":"none"}` để ẩn icon ở lượt 3.
3. Gửi [bản dựng](../examples/chess_replay.json) bằng `chess_replay`. Kiểm tra tên, ảnh, bên cầm quân và nhạc. Video tối đa 180 giây.

### Nhịp 1 — `mode: "chess_analyze"` (Phân tích Stockfish & khai cuộc, không xuất MP4)

- **Cách gọi:** `mode: "chess_analyze"` (alias: `"chess_review"`, hoặc `mode: "chess_replay"` kèm `action: "analyze"`). Xem [examples/chess_analyze.json](../examples/chess_analyze.json).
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

### Nhịp 2 — `mode: "chess_replay"` (Biên tập & xuất MP4 9:16)

**Avatar khi xuất MP4.** Chế độ `auto` đọc tên từ JSON hoặc header PGN. Với tên đầy đủ, hệ thống tìm bài về cờ vua trên Wikipedia tiếng Anh. Với username, hệ thống ưu tiên nền tảng ghi trong `Site` của PGN. Nếu không có nền tảng thì thử Chess.com rồi Lichess. Với tài khoản trùng tên giữa các nền tảng, hãy chỉ định rõ nguồn. Lichess có thể chỉ cung cấp tên thật hoặc flair. Khi không có ảnh phù hợp hoặc mạng lỗi, video vẫn giữ ký hiệu bên Trắng và Đen. Liên kết nguồn đã dùng nằm trong `avatar_sources.w` và `avatar_sources.b` của manifest để biên tập viên kiểm tra tác giả và điều kiện sử dụng. Nhịp phân tích không tải ảnh.

Xem [examples/chess_replay.json](../examples/chess_replay.json) (khai cuộc) và [examples/chess_brilliant.json](../examples/chess_brilliant.json) (thí hậu + đồng hồ đếm ngược).

<details>
<summary>Ví dụ hoàn chỉnh và bốn giao diện</summary>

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

</details>

<details>
<summary>Tham số Chess Replay và đồng hồ</summary>

**Tham số `ChessReplay`:**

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
| `bgm_track` | string | tự khớp `style_preset` | Để trống để tự chọn đúng nhóm nhạc theo `style_preset` (`chess`, `chess_pop`, `chess_8bit`, `chess_avant`), hoặc truyền trực tiếp tên nhóm/tên bài (xem bảng ghép nhạc ở trên), hoặc `"none"` tắt nhạc. |
| `bgm_volume` | float | `0.1` | `0.0..0.45` (đặt `0` hoặc `bgm_track: "none"` để tắt nhạc; toàn bộ kho nhạc đã equalize đồng đều `-16.0 LUFS`). |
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

</details>
