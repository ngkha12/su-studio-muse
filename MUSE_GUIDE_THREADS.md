# MUSE_GUIDE_THREADS — Hướng dẫn toàn diện sản xuất video Threads (M001 · Muse)

[Hướng dẫn chung](MUSE_AI_GUIDE.md) · [Nhật ký TikTok](integrations/muse/VIDEO_LOGS.md) · [Mẫu quét](examples/threads_scrape.json) · [Mẫu dựng](examples/threads_video.json)

Tài liệu duy nhất, tự đủ cho kênh **Threads (M001)**. Quy trình chuẩn gồm **2 nhịp**: quét bài (`mode: "scrape"`) → chọn thẻ bằng `permalink` và dựng (`mode: "storyboard"`). Toàn bộ thẻ bài viết/bình luận được **chụp DOM thật 100% từ Meta Threads Dark Mode** (không dựng thẻ giả).

---

## 1. Quy trình 2 nhịp & Bộ Xương Sống tối giản

### Nhịp 1 — `mode: "scrape"` (Cào chữ & metadata nhanh, không chụp thừa)

```json
{
  "event_type": "muse_produce",
  "client_payload": {
    "payload": {
      "mode": "scrape",
      "threads_url": "https://www.threads.com/@user/post/ABC",
      "max_comments": 40,
      "scroll_rounds": 24,
      "skip_author_chain": true,
      "send_telegram": false
    }
  }
}
```

- `max_comments`: `0..150` (mặc định `40`; `0` = không giới hạn). `scroll_rounds`: `6..40` (mặc định `24`).
- Dùng `"video_previews": false` nếu chỉ muốn liệt kê `videos[]` mà không tải contact sheet lúc quét.
- **Manifest trả về:** `op_post`, `author_chain[]`, `comments_pool[]` (mỗi mục có `permalink`, `username`, `text`, `image_urls[]`, `videos[]` kèm `duration`/`contact_sheet`), và `catalog` (`voices`, `sfx`, `bgm_tracks`, `bg_categories`, `emotions`, `transitions`, `subtitle_palettes`).

---

### Nhịp 2 — Mẫu JSON Xương Sống (dùng ngay cho 90% video)

Biên tập **chỉ cần truyền đúng nội dung & các sự kiện muốn can thiệp** — không cần lặp lại hàng loạt cấu hình mặc định:

```json
{
  "mode": "storyboard",
  "threads_url": "https://www.threads.com/@user/post/ABC",
  "bgm_track": "wrong_time_remix",
  "video_loop": true,
  "cards": [
    {
      "type": "op",
      "permalink": "/@user/post/ABC",
      "tts_text": "Lời đọc bài gốc [dừng 0.8s] chốt câu.",
      "include_scraped_images": true,
      "image_bgm_volume": 0.35,
      "image_tts_texts": [
        "bích phương [sfx: vine_boom] [dừng 1s] khá bảnh",
        ""
      ]
    },
    {
      "type": "comment",
      "permalink": "/@reply/post/DEF",
      "tts_text": "Bình luận phản hồi."
    }
  ]
}
```

> **Lưu ý nhanh:** Khi thử nghiệm cục bộ hoặc chưa muốn gửi Telegram, thêm `"send_telegram": false`. Nếu thẻ có video đính kèm, thêm trường `"media"` (xem mục 3.4).

---

## 2. Bộ Mặc Định Xương Sống (Tool đã tự lo sẵn — KHÔNG cần truyền thừa)

Mọi thông số dưới đây **được bật chuẩn TikTok mặc định** khi biên tập bỏ trống:

| Nhóm | Mặc định xương sống | Hành vi tự động |
|---|---|---|
| Nguồn & định dạng | `source: "threads"`, `1080 × 1920`, `30fps` | Tự chụp DOM Threads thật, xuất MP4 dọc H.264 + AAC 192k |
| Khung thẻ | `card_mode: "auto"` | Tự dùng **`full`** (cắt trọn bài tới cụm tim/reply, giãn khung theo nội dung); chỉ **`crop`** (`1060px`) ngay trước preview |
| Hiệu ứng thẻ | `transition: "card_stack"`, `transition_duration: 0.42` | Apple/Sonner Soft Depth: bóng 2 tầng mềm, viền bắt sáng cạnh trên, thẻ sau phủ tối đặc 100% (không xuyên nền), thẻ cuối tự motion-out mượt |
| Media preview | `media[].transition: "auto"`, `post_image_duration: 2.0` | Đồng bộ bóng + viền Apple; motion vào/ra gọn dứt khoát (`~0.20s`, không nảy rườm rà) |
| Nền Việt Nam | `bg_category: "random"`, `bg_dim: 0.24`, `use_bg_audio: false` | Full 9:16 sắc nét (zero blur), phủ tối nhẹ để nổi chữ |
| Phụ đề động | `subtitle_enabled: true`, `subtitle_palette: "auto"` | 1 hàng nhảy bounce theo từng từ (`74px`, `y = 1520`, tối đa `4` từ/dòng), tự đo màu nền WCAG + Hue |
| Giọng đọc | `voice_mode: "mix_rule"`, `voice_speed: "1.2x"` (`5.4` âm tiết/s), `tts_volume: 1.0` | Mix 6 giọng theo quy luật (OP nhất quán, 2 thẻ liền nhau không trùng giọng, ưu tiên giọng theo `emotion`) |
| Nhạc nền | `bgm_enabled: true`, `bgm_volume: 0.1`, `bgm_start_sec: 0`, `bgm_fade_in_sec: 0.8`, `bgm_fade_out_sec: 2.0` | Toàn bộ kho nhạc đã chuẩn hóa đồng đều `-16.0 LUFS` theo chuẩn *Em Đã Biết* (không cần chỉnh volume từng bài); ưu tiên kho remix Việt & `social/`; khi bật `video_loop` tool **tự xử lý âm thanh vòng lặp** |
| SFX & Ducking | `sfx_enabled: true`, `sfx_volume: 1.0`, `post_image_sfx: "none"` | Chuẩn hóa `-16 LUFS` ngang giọng dub; ducking chuỗi ảnh `< 2.0s` tự động bỏ qua không lỗi |

---

## 3. Các công cụ biên tập theo sự kiện & Chi tiết thuật toán xử lý

### 3.1. Nhịp dừng `[dừng Xs]` & SFX trực tiếp `[sfx: tên]` ngay trong lời dub

Áp dụng cho mọi trường lời dub: `cards[].tts_text`, `image_tts_text`, `image_tts_texts[]`, `media[].tts_text`.

- **Cú pháp dừng theo giây:** `[dừng 1s]`, `[dừng 1.5s]`, `[dừng 1,5 giây]` (cũng nhận `[dung ...]`, `[nghỉ ...]`, `[pause ...]`, `[break ...]`, `[wait ...]`; giới hạn `0.05–10.0s`).
  - Ví dụ: `"bích phương [dừng 1s] khá bảnh"`
- **Cú pháp chèn SFX trực tiếp (không cần tách thẻ/sự kiện workaround):** `[sfx: <tên_sfx>]` (hoặc `[sfx <tên_sfx>]`, `[sfx=<tên_sfx>]`; nhận toàn bộ tên trong `catalog.sfx` và alias tiếng Việt như `vine_boom`, `bruh`, `bonk`, `pop`, `oi_zoi_oi`, `record_scratch`, `drum_sting`...).
  - **Phát chồng tại đúng mốc (mặc định — tự phối với `[dừng Xs]`):** `"bích phương [sfx: vine_boom] [dừng 1s] khá bảnh"`
  - **Chỉnh âm lượng riêng (`0.0–1.5`):** `"bích phương [sfx: bruh, vol=0.8] khá bảnh"` (hoặc `[sfx: bruh, 0.8]`)
  - **Chờ hết SFX rồi mới đọc tiếp (`wait` / `chờ` hoặc `[sfx_wait: ...]`):** `"tưởng gì [sfx: drum_sting, wait] ai dè [sfx: bruh, vol=0.9]"`

**Logic & thuật toán xử lý (`tts_engine.py`, `subtitle_engine.py`, `renderer.py`):**
1. **Tách segment (`parse_tts_segments`):** Chuỗi lời dub được tách tuần tự thành danh sách `("text", ...)`, `("pause", sec)`, `("sfx", {sfx, volume, wait})`. Hai thẻ dừng đứng sát nhau tự cộng gộp (chặn trần `10.0s`); ngoặc vuông thường như `[ảnh]` không bị đụng.
2. **Tổng hợp từng mảnh & ghép PCM chính xác từng mili-giây (`_stitch_tts_segments_wav`):**
   - Mỗi mảnh chữ được tổng hợp riêng qua Edge-TTS (tự fallback gTTS khi mất kết nối) và chuẩn hóa tốc độ + `-16 LUFS` — chạy đồng nhất cho cả 6 giọng kể cả `chi_google_speed`.
   - Mảnh `("pause", sec)` được chèn bằng đúng `round(sec * 44100)` frame PCM 0 (`44100Hz` stereo 16-bit).
   - Mảnh `("sfx", ...)` ghi lại mốc `offset` tính bằng giây vào file `.sfx.json` song hành với file WAV (tương thích hoàn toàn với cơ chế cache TTS theo MD5). Nếu có cờ `wait`, tool đo thời lượng thực của SFX (chặn trần `1.65s`) rồi chèn thêm đúng khoảng im lặng đó trước mảnh chữ kế tiếp.
3. **Lập lịch trộn SFX không chồng tiếng (`schedule_inline_sfx_cues`):** Mỗi cue trong `.sfx.json` được chuẩn hóa EQ + Compressor + `loudnorm -16 LUFS` và trộn vào `master_audio.wav` tại đúng `tts_start + offset` (tôn trọng `exclude_sfx`). Nếu SFX nằm ở cuối đoạn dub, thời lượng thẻ hoặc ảnh/video preview tự nới rộng tối thiểu bằng `sfx_end + 0.12s` để SFX không bị cắt cụt hay lấn sang thẻ sau.
4. **Đồng bộ phụ đề thông minh (`align_subtitle_words` & `chunk_words_single_line`):**
   - Mọi thẻ `[dừng ...]` và `[sfx: ...]` bị xóa sạch bằng `strip_pause_markers` trước khi dựng chữ hiển thị (tuyệt đối không lọt mã điều khiển lên màn hình).
   - File `.words.json` lưu mốc từng từ đã cộng dồn đúng khoảng dừng (kể cả khi dùng gTTS không có WordBoundary thì tự nội suy tỷ lệ âm tiết trong từng mảnh chữ).
   - Khi khoảng cách giữa 2 từ liên tiếp `>= 0.35s` (khoảng dừng chủ ý hoặc `sfx wait`), thuật toán **bắt buộc ngắt dòng phụ đề** và không kéo từ lẻ qua khoảng dừng → vế sau chỉ bật lên đúng lúc giọng đọc bắt đầu đọc tới (không làm lộ punchline sớm).

---

### 3.2. Ducking BGM thủ công theo sự kiện & Guardrail `< 2.0s`

- **Truyền 1 lệnh duy nhất cho cả chuỗi preview ảnh của thẻ:** đặt `image_bgm_volume` (alias `preview_bgm_volume`, phạm vi `0.0–0.45`) trên thẻ trong `cards[]` (hoặc `op_override` / `comment_overrides`).
- Có truyền là tool tự điều chỉnh BGM về đúng mức đó (mức khuyến nghị: **`0.35`** cho chuỗi preview ảnh nổi bật không dub, **`0.04`** để hạ sâu, **`0`** để tắt hẳn nhạc); bỏ qua không truyền thì giữ nguyên `bgm_volume` mặc định **`0.1`**. Do toàn bộ thư viện nhạc đã equalize đồng đều `-16.0 LUFS` theo chuẩn *Em Đã Biết*, cặp mức `0.1` (nền mặc định) và `0.35` (preview) nghe đồng nhất trên mọi bài.
- Nếu dùng `cards[].media[]`, có thể đặt `bgm_volume` riêng từng mục ảnh/video, hoặc bỏ trống ở mục ảnh để tự kế thừa `image_bgm_volume` của thẻ cha.

**Logic & thuật toán xử lý (`renderer.py`):**
1. **Gộp chuỗi tự động (`_append_or_merge_bgm_window`):** Mỗi ảnh preview xuất hiện ở `[att_start, att_end]` với khe nối giữa 2 ảnh liên tiếp là `0.08s`. Các ảnh liền kề có cùng mức `volume` và khoảng hở `<= 0.15s` tự động gộp thành **1 cửa sổ ducking liên tục duy nhất** `[ảnh_đầu.start, ảnh_cuối.end]` → nhạc không bao giờ nhấp nhô lên xuống giữa các ảnh trong cùng chuỗi.
2. **Guardrail tự bỏ qua nếu quá ngắn (`MIN_IMAGE_DUCK_DURATION_SEC = 2.0`):**
   - Sau khi gộp xong chuỗi, nếu cửa sổ là ảnh preview (`kind == "image"`) và tổng thời lượng `(end - start) < 2.0s` → **tự âm thầm bỏ qua ducking** (KHÔNG báo lỗi, KHÔNG dừng render, vẫn ra video bình thường với `bgm_volume` chung, và ghi log vào `manifest.skipped_short_bgm_ducks`).
   - Chuỗi nhiều ảnh ngắn nhưng cộng gộp `>= 2.0s` (ví dụ 3 ảnh × `0.9s` = `2.86s`) **vẫn ducking bình thường**.
   - Ducking của **video clip** (`kind == "video"`) **không bị chặn** để tránh nhạc nền đè tiếng gốc của video.
3. **Fade vào/ra mượt, 0 delay luồng video (`_mix_wav_into_buffer`):**
   - Nằm hoàn toàn trong `[start, end]` của chuỗi preview, không chèn bất kỳ khoảng nghỉ nào vào timeline hình ảnh.
   - Hạ nhạc đầu chuỗi trong `0.30s` và nâng nhạc lại cuối chuỗi trong `0.35s` (tự co tối đa `35%` độ dài cửa sổ) theo đường cong **raised-cosine S-curve** (`0.5 - 0.5 * cos(pi * u)`, đạo hàm bằng 0 tại hai đầu nên tuyệt đối không có tiếng click/pop).

---

### 3.3. Chế độ Video Loop (2 mode hình + 2 mode âm thanh — tự động xử lý)

| Trường | Giá trị | Mặc định | Ý nghĩa |
|---|---|---|---|
| `video_loop` *(alias `seamless_loop`)* | `false` / `"off"` \| `true` / `"clean"` \| `"infinite"` *(alias `"stack"`)* | `"off"` | Tắt loop \| Loop mở đầu sạch 1 thẻ OP \| Loop stack 3 lớp vô tận |
| `video_loop_audio` *(alias `loop_audio`)* | `"dip"` \| `"crossfade"` *(alias `"seamless"`)* | `"dip"` | Tự xử lý âm thanh BGM khi bật `video_loop` (biên tập không cần chỉnh fade thủ công) |

**Logic & thuật toán xử lý (`card_animator.py`, `renderer.py`):**
1. **2 chế độ hình ảnh thẻ (yêu cầu `transition: "card_stack"`, có `>= 2` thẻ và kết thúc trên thẻ; nếu chỉ có 1 thẻ tự fallback về loop nền + motion-out):**
   - **`"clean"` (`true`):**
     - Bỏ khoảng trễ đầu `0.14s` (`cursor_t = 0.0`): ngay từ `t = 0.00`, thẻ OP đứng sẵn 1 mình ở slot 0 (sạch sẽ, không lộ comment sau lưng ở lần xem đầu).
     - Cuối video (`tail_pad = 0.68s`): chạy clip `stack_loop_in.mov` (`_render_stack_loop_clean_frame`) đưa thẻ OP gốc spring-in từ dưới lên đè lên thẻ cuối, đồng thời đẩy các thẻ cũ lùi lên và hòa tan hoàn toàn về `alpha = 0` (bóng tách tầng cũng rút sạch về `0` tại `u = 1.0`). Kết thúc bằng `stack_loop_hold.png` **trùng 100% pixel** với `stack_hold_00.png` tại `t = 0.00`.
   - **`"infinite"` (`"stack"`):**
     - Nạp trước 1–2 thẻ cuối cùng của video vào lịch sử phía sau thẻ OP ngay từ `t = 0.00` (trừ chính OP khi video chỉ có 2 thẻ).
     - Cuối video: chạy `stack_loop_in.mov` đưa thẻ OP spring-in đẩy thẻ cuối vào slot 1 và thẻ áp chót vào slot 2 — khớp **100% pixel** với `stack_hold_00.png` tại `t = 0.00`.
2. **Nối mượt cảnh nền Việt Nam (`_build_background_layer_filter`):**
   - Khi `video_loop != "off"`, tách nhánh video nền dài `total_duration + xf` (`xf = min(0.80s, max(0.35s, 14% * total_duration))`).
   - Thân nền phát từ `T = xf` đến `T = total_duration + xf`; đoạn đầu `T = 0..xf` được fade alpha `0 -> 1` và overlay lên `xf` giây cuối cùng → tại `t = total_duration`, cảnh nền đạt đúng `T = xf`, **trùng khớp tuyệt đối** với `t = 0.00` mà mọi chuyển động (xe cộ, mây, sóng) vẫn trôi thuận chiều tự nhiên.
3. **2 chế độ âm thanh tự động (biên tập KHÔNG cần chỉnh fade):**
   - **`"dip"` (mặc định — an toàn 100% với mọi bài remix có beat mạnh):** Nếu biên tập không truyền tay `bgm_fade_in_sec`/`bgm_fade_out_sec`, tool tự rút gọn thành `0.35s` fade-in ở đầu và `0.65s` fade-out ở cuối (khớp gọn nhịp `0.68s` OP bay lên stack, không hụt tiếng dài và không bao giờ đá phách).
   - **`"crossfade"` (nhạc chạy thông suốt không hạ tiếng về 0):** `_extract_standard_wav` lấy `total_duration + 0.90s` BGM, áp **equal-power crossfade (`qsin`)** hòa `0.90s` đầu vào `0.90s` cuối (`sin² + cos² = 1`, độ lớn không đổi) để điểm cuối khớp mẫu trực tiếp về điểm `0.00`.

---

### 3.4. Chụp DOM thật, Chế độ khung thẻ (`card_mode`) & Media đính kèm (`cards[].media[]`)

**1. Chế độ khung thẻ (`card_mode`: `"auto"` | `"full"` | `"crop"` — cấp video hoặc từng thẻ):**
- **Thu thập DOM (`_HARVEST_VISIBLE_JS`):** tự bấm các nút *"Xem thêm / See more"*, ẩn header/backdrop dính & đường nối threadline, chọn khối bài gốc bao trọn tới cụm tim/reply với trần chiều cao DOM tới `5200px`.
- **Logic phân nhánh (`resolve_effective_card_mode`):**
  - `"auto"` *(mặc định)*: kiểm tra xem ngay sau thẻ có phát preview ảnh/video hay không (`media[]` có mục khác `skip`, hoặc `show_images` bật kèm `image_urls` / `include_scraped_images` có ảnh thật). **Không có preview → `"full"`**; **có preview ngay sau → `"crop"`**.
  - `"full"`: **không bao giờ cắt cụt** — khung giãn tự do theo chiều cao thực tế của bài tới trần vùng an toàn (trên vùng phụ đề ~`1150px`, không phụ đề ~`1400px`). Nếu bài siêu dài vượt trần, `polish_card_image` và `card_animator.py` **co tỷ lệ đồng đều bằng Lanczos** thay vì crop mất đuôi, đảm bảo giữ trọn 100% cụm tim/reply.
  - `"crop"` *(chỉ nên dùng trước preview)*: cắt lửng tại `1060px` để thẻ không bị thu nhỏ quá cỡ khi bài gốc chứa ảnh lớn sắp được preview riêng ngay sau đó.

**2. Hiệu ứng Apple / Sonner Soft Depth (`scraper.py`, `card_animator.py`, `attachment_style.py`):**
- **Thẻ Threads & Thẻ Media (ảnh/video dạng thẻ) dùng chung 1 hệ viền–bóng:**
  - Bóng đổ mềm 2 tầng (*ambient* rộng `blur=20–22`, `alpha=86` + *contact* sát đáy `blur=7`, `alpha=94`, đệm `pad=40` cho thẻ / `36` cho media nên không bao giờ cắt mép Gaussian).
  - Viền sáng hairline (`alpha=26` toàn viền + dải bắt sáng cạnh trên `alpha=58` mờ dần trong `36px`).
- **Xếp tầng 3 lớp (`SLOT_CONFIGS`):**
  - Slot 0 (thẻ chính): `scale = 1.00`, sắc nét, có bóng tách tầng mềm bám đúng lõi thẻ đặc khi nằm trên thẻ cũ.
  - Slot 1 (`dy = -92`, `scale = 0.94`) và Slot 2 (`dy = -172`, `scale = 0.88`): **giữ `alpha = 1.00` (đặc hoàn toàn, không xuyên thấu nền video)**, chỉ phủ lớp scrim than chì `#08090D` (`0.32` / `0.54`) theo đường cong `smoothstep` + làm dịu nhẹ nội dung RGB bên trong (`0.55px` / `1.15px`) nhưng giữ nguyên viền thẻ sắc nét.
  - Chỉ giảm `alpha -> 0` khi thẻ trượt thoát ở Slot 3 hoặc lúc motion-out cuối video.
- **Motion thẻ Media gọn & dứt khoát (không nảy rườm rà):**
  - Ảnh preview: vào `0.22s` (`ease-out-quart`, nâng `+20px -> 0`, `scale 0.965 -> 1.00`), ra `0.18s` (`ease-in-cubic`, lướt `0 -> -14px`, `scale 1.00 -> 0.97`, alpha hòa tan về `0` ở frame cuối). Dùng `eof_action=repeat` + điều kiện nửa mở `gte(t, start)*lt(t, end)` để triệt tiêu hoàn toàn lỗi chớp 1 frame giữa motion và ảnh đứng yên.
  - Video preview: mặc định `transition: "auto"` (tự đồng bộ vào/ra `0.20s` + trượt nhẹ `+18px / -14px` khi video dùng `card_stack`; vẫn cho phép ép `"cut"` hoặc `"fade"`). Tiếng gốc (`clip_audio`) tự fade-in `0.07s`, fade-out `0.20s` và micro-fade `0.02s` ở mỗi điểm nối vòng lặp khi bật `loop: true`.

**3. Cú pháp `cards[].media[]` (phát ảnh + video theo đúng thứ tự):**
```json
{
  "type": "comment",
  "permalink": "/@reply/post/DEF",
  "tts_text": "Xem kỹ góc quay này nhé.",
  "media": [
    {"type": "image", "index": 0, "duration": 2.5},
    {
      "type": "video", "index": 0, "play_mode": "clip",
      "start_time": 2, "end_time": 6, "playback_speed": 1,
      "original_volume": 0.85, "bgm_volume": 0.04,
      "fit": "contain", "scale": 1, "loop": false, "transition": "auto"
    }
  ]
}
```
- `index` đếm từ `0` riêng cho từng loại (`image` tra `image_urls[]`, `video` tra `videos[]`). Đối chiếu `videos[].contact_sheet` trước khi cắt.
- `play_mode`: `"full"` (mặc định) | `"clip"` (bắt buộc `0 <= start_time < end_time`) | `"skip"`.
- `loop: true`: lặp đoạn đã chọn trong `duration` giây (mặc định 2 lượt, hoặc tự kéo dài đủ hết dub nếu có `tts_text`).
- `fit`: `"contain"` (đóng khung thẻ Apple) | `"cover"` (`scale: 1` phủ kín 9:16 không viền) | `"original"`.
- Có thể ghi đè nguồn bằng `url` (link HTTPS CDN Threads/Reddit hoặc tên tệp trong `assets/videos/`; không dùng `blob:`).

---

## 4. Kho nhạc riêng cho Threads & Reddit (`assets/bgm/social/`)

Toàn bộ thư viện nhạc trong `assets/bgm/` (gồm cả `social/` và các kho nền khác) đã được **equalize 2-pass EBU R128 về cùng loudness `-16.0 LUFS`, `TP <= -1.5 dBTP`, `44.1kHz`, stereo** lấy `em_da_biet_x_khong_sao_ma_em_day_roi_remix` làm chuẩn — biên tập chỉ cần giữ `bgm_volume` mặc định **`0.1`** (và **`0.35`** khi đẩy nhạc đoạn preview ảnh), không cần cân lại âm lượng từng bài (có thể truyền tên có `_` hoặc có dấu cách):

| Mã `bgm_track` | Thời lượng | Nguồn / Đoạn cắt |
|---|---|---|
| `wrong_time_remix` *(alias cũ: `phan_bao_remix`)* | `2:00` | [Phan Bảo](https://vt.tiktok.com/ZSGshgkD1/) (1:30–3:30) |
| `da_lo_yeu_em_nhieu_1` | `1:12` | [Đã Lỡ Yêu Em Nhiều](https://vt.tiktok.com/YSJYVpmFQJ/) phần 1 (0:00–1:12) |
| `da_lo_yeu_em_nhieu_2` | `1:06` | [Đã Lỡ Yêu Em Nhiều](https://vt.tiktok.com/YSJYVpmFQJ/) phần 2 (1:12–2:18) |
| `de_danh_khi_thuc_giac` | `2:00` | [Để Dành Khi Thức Giấc](https://vt.tiktok.com/YSJUF65hut/) (0:00–2:00) |
| `xuong_rong` | `1:10` | [Xương Rồng](https://vt.tiktok.com/YSJASVyN9A/) (trọn bản gốc, tự loop mượt) |

---

## 5. Thuật toán Phụ đề, Giọng đọc & SFX

- **Phụ đề 1 hàng nhảy bounce (`subtitle_engine.py`):**
  - Lấy mẫu 5 khung hình thực tế tại dải nền đặt phụ đề (quanh `subtitle_y`, đã tính `bg_zoom` & `bg_dim`), tính độ chói tương đối **WCAG 2.1**, độ nhiễu `luma_std` và **Hue chủ đạo** để chấm điểm chọn bảng màu có độ tương phản + độ tách màu bổ túc cao nhất (nền sáng tự đổi chữ đen viền trắng; nền nhiễu tự tăng độ dày viền `7 -> 9px`).
  - Từ đang đọc phóng to theo sóng lò xo giảm chấn (`subtitle_bounce_scale: 1.22`) trên đường baseline cố định của font `BeVietnamPro-ExtraBold` để dấu tiếng Việt thẳng hàng.
- **Nhịp thẻ & chống chồng tiếng SFX (`renderer.py`):**
  - Thứ tự phát cố định cho từng thẻ: `TTS (kèm inline [sfx])` → `SFX cuối thẻ (nếu có)` → `pause_after` (`0.14s` nếu có SFX, `0.20s` nếu không) → chuyển thẻ/media kế tiếp.
  - Giữ thẻ chờ SFX dứt hẳn (tối đa `1.65s`) trước khi mở thẻ sau nên tuyệt đối không bị chồng tiếng.
- **Quy tắc mix giọng `mix_rule` (`tts_engine.py`):** chủ tus (`op` + `author_chain`) giữ 1 giọng xuyên suốt; cùng 1 người bình luận giữ lại giọng cũ nếu không trùng liền kề; 2 thẻ sát nhau không trùng giọng; ưu tiên trọng số theo `emotion`.

---

<details>
<summary>Phụ lục — Toàn bộ tham số ghi đè nâng cao & nhánh auto_produce</summary>

### Tham số cấp video (chỉ truyền khi muốn đổi khỏi mặc định xương sống)
- **Nền:** `bg_category` (`random`, `saigon_street`, `hanoi_street`, `vn_nature`), `bg_file` (tên tệp bỏ `.mp4`), `bg_dim` (`0–0.85`), `bg_zoom` (`1–1.6`), `bg_speed` (`0.8–2`), `use_bg_audio` (`false`).
- **Thẻ & Loop:** `transition` (`card_stack` | `cut`), `transition_duration` (`0.18–0.90`), `card_y_offset` (`160–780`), `card_mode` (`auto` | `full` | `crop`), `video_loop` (`false` | `true`/`clean` | `infinite`), `video_loop_audio` (`dip` | `crossfade`), `skip_author_chain` (`false`).
- **Giọng đọc:** `voice_mode` (`mix_rule`, `no_tts`, hoặc 1 trong 6 mã giọng `nam_hong_bien`, `nu_ke_chuyen`, `chi_google_speed`, `ba_hang_xom`, `khua_tau_hai`, `ong_chu_tram_cam`), `voices` (giới hạn tập giọng), `op_voice`, `op_gender` (`male` | `female` | `neutral`), `voice_speed` (`0.6x–2.5x` hoặc `natural`), `speech_sps` (`2.7–11`), `tts_volume` (`0–1.5`).
- **Nhạc nền:** `bgm_enabled`, `bgm_track` (tên bài, `random`, `none`), `bgm_volume` (`0–0.45`, mặc định `0.1`), `bgm_start_sec` (`0–300`), `bgm_fade_in_sec` (`0–10`, mặc định `0.8`, đặt `0` để tắt), `bgm_fade_out_sec` (`0–10`, mặc định `2.0`, đặt `0` để tắt).
- **SFX:** `sfx_enabled`, `sfx` (áp toàn video), `op_sfx`, `sfx_volume` (`0–1.5`), `exclude_sfx` (loại bỏ tên SFX không muốn dùng).
- **Phụ đề:** `subtitle_enabled`, `subtitle_palette` (`auto` hoặc tên preset trong `catalog.subtitle_palettes`), `subtitle_base_color`, `subtitle_active_color`, `subtitle_stroke_color` (`#RRGGBB`), `subtitle_font_size` (`46–104`), `subtitle_y` (`1220–1720`), `subtitle_max_words` (`2–6`), `subtitle_bounce_scale` (`1.05–1.35`).
- **Ảnh mặc định:** `show_post_images`, `post_image_duration` (`0.5–15`), `post_image_long_duration` (`1–20`), `post_image_sfx`.
- **Xuất & thông báo:** `custom_caption`, `send_telegram`, `publish_note`.

### Tham số trên từng thẻ `cards[]`
- **Định danh:** `type` (`op` | `author_chain` | `comment`), ưu tiên `permalink`, dự phòng `username` + `match_text`.
- **Lời đọc & nhịp:** `tts_text` (hỗ trợ `[dừng Xs]` & `[sfx: ...]`), `voice`, `voice_speed`, `pause_after` (`0.05–5`), `min_duration` (`0.5–25`), `emotion`, `sfx`, `sfx_volume`, `card_mode`.
- **Phụ đề riêng thẻ:** `subtitle_text`, `show_subtitle`, `subtitle_active_color`.
- **Ảnh preview (khi không dùng `media[]`):** `show_images`, `include_scraped_images`, `image_url` / `image_urls`, `image_screentime` (`normal` | `long`), `image_duration` / `image_durations` (`0.4–20`), `image_bgm_volume` *(alias `preview_bgm_volume`, `0–0.45`)*, `image_sfx`, `image_voice`, `image_voice_speed`, `image_tts_text` / `image_tts_texts`, `image_subtitle_text` / `image_subtitle_texts`.

### Nhánh `auto_produce` (bỏ `mode` và không truyền `cards[]`)
Dùng `threads_url` kèm các bộ lọc `max_comments` (`1..30`, mặc định `6`), `comment_usernames` / `usernames` / `selected_usernames`, `include_usernames` / `pin_usernames`, `exclude_usernames`, `fallback_to_auto_comments` (`false`), `op_override`, `comment_overrides` / `overrides` / `card_overrides`.

</details>
