# Quiz / Trivia · M003 · Homie

[Hướng dẫn chung](../MUSE_AI_GUIDE.md) · [Nhật ký TikTok](../integrations/muse/VIDEO_LOGS.md)

Dùng `mode: "quiz"`. Soạn mỗi câu với 2–5 phương án khác nhau. Đáp án là một chữ cái in hoa từ A đến E có phương án tương ứng. Kiểm tra lời giải, thời gian suy nghĩ và thời gian hiện đáp án trước khi gửi.

Xem [examples/quiz.json](../examples/quiz.json). Video dọc 1080 × 1920, 30 FPS, tối đa `180` giây. Giao diện đã **khóa sẵn 2 bảng màu editorial cố định (`dark` và `light`)** — Muse chỉ chọn `theme_mode`, không chỉnh màu thủ công. Đồng hồ kim mặt tròn chạy trọn 1 chu kỳ 360° (không hiển thị số đếm, không có chữ `"CHỐT ĐÁP ÁN"`), hết giờ đổi màu đáp án đúng và hiện lời giải tối giản trực tiếp trên nền (không lặp chữ cái đáp án).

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

<details>
<summary>Tham số của video và câu hỏi</summary>

**Tham số `Quiz`:**

| Trường | Kiểu | Mặc định | Miền giá trị & Quy tắc validate |
|---|---|---|---|
| `mode` | string | bắt buộc | `"quiz"` hoặc `"trivia"` |
| `title` | string | bắt buộc | `1..70` ký tự |
| `questions` | `list[Question]` | bắt buộc | `1..40` câu hỏi theo đúng thứ tự Muse đặt |
| `think_seconds` | float | `5.0` | `1..30` giây cho 1 chu kỳ đồng hồ 360° mặc định mỗi câu |
| `reveal_seconds` | float | `3.0` | `0.4..30` giây hiện đáp án & lời giải mặc định mỗi câu |
| `theme_mode` | enum | `"dark"` | `"dark"` (than ấm `#171614` + vàng đồng `#E0A443`) \| `"light"` (giấy trắng `#F6F5F2` + mực đen `#181715` + đồng `#B5781E`) |
| `bgm_track`, `bgm_volume`, `bgm_start_sec`, `bgm_fade_out_sec` | tên bài, âm lượng, giây bắt đầu, giây nhỏ dần | `"trivia"`, `0.1` | Mặc định chọn ngẫu nhiên 3 bài nhóm `trivia` (`lobby_time`, `cipher`, `funkorama`); toàn bộ kho nhạc đã equalize `-16.0 LUFS`; tắt bằng `"none"` hoặc `0` |
| `sfx_volume` | float | `0.45` | `0.0..1.0` (tiếng tick 3 giây cuối + chuông hiện đáp án) |
| `custom_caption`, `source_url`, `send_telegram`, `publish_note` | chuỗi, riêng `send_telegram` là boolean | — | Metadata & Telegram |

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

</details>
