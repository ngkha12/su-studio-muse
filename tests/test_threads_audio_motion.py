"""Kiểm thử ducking BGM chuỗi preview ảnh, fade in/out BGM đầu-cuối video và motion-out card cuối."""

from __future__ import annotations

import array
import math
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import wave

from PIL import Image

from backend import cli_pipeline as cli, renderer, scraper, tts_engine
from backend.card_animator import (
    _render_stack_exit_frame,
    build_attachment_pop_segments,
    build_card_stack_segments,
)
from backend.config import FFMPEG_BIN, JOBS_DIR, OUTPUTS_DIR
from backend.models import AttachedImage, AttachedVideo, MediaSpec, RenderConfig, StoryCard, StoryboardProject
from backend.renderer import (
    NUM_CHANNELS,
    SAMPLE_RATE,
    BgmDuckWindow,
    _append_or_merge_bgm_window,
    _extract_standard_wav,
    _mix_wav_into_buffer,
    render_storyboard_video,
)
from backend.subtitle_engine import align_subtitle_words, chunk_words_single_line
from backend.tts_engine import (
    get_sfx_cues_path,
    get_word_timings_path,
    load_sfx_cues,
    load_word_timings,
    parse_tts_segments,
    strip_pause_markers,
    synthesize_voice_wav,
)


def _rms_slice(samples: array.array, start_sec: float, end_sec: float) -> float:
    i0 = max(0, int(round(start_sec * SAMPLE_RATE)) * NUM_CHANNELS)
    i1 = min(len(samples), int(round(end_sec * SAMPLE_RATE)) * NUM_CHANNELS)
    if i1 <= i0:
        return 0.0
    total = 0.0
    for s in samples[i0:i1]:
        total += float(s) * float(s)
    return math.sqrt(total / (i1 - i0))


def _write_constant_tone_wav(path: Path, duration_sec: float, amplitude: int = 16000, freq: float = 440.0) -> None:
    n_frames = int(round(duration_sec * SAMPLE_RATE))
    buf = array.array("h", [0]) * (n_frames * NUM_CHANNELS)
    for k in range(n_frames):
        val = int(round(amplitude * math.sin(2.0 * math.pi * freq * (k / SAMPLE_RATE))))
        buf[k * 2] = val
        buf[k * 2 + 1] = val
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(NUM_CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(buf.tobytes())


def _read_wav_samples(path: Path) -> array.array:
    with wave.open(str(path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    arr = array.array("h")
    arr.frombytes(raw)
    return arr


class ThreadsBgmAndMotionTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        JOBS_DIR.mkdir(exist_ok=True, parents=True)
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=JOBS_DIR)))

    def test_bgm_fade_in_and_fade_out_seconds(self):
        src_wav = self.root / "tone.wav"
        _write_constant_tone_wav(src_wav, duration_sec=8.0, amplitude=20000)

        out_faded = self.root / "faded.wav"
        ok = _extract_standard_wav(
            src_wav,
            out_faded,
            bgm_total_dur=6.0,
            bgm_start_sec=0.0,
            bgm_fade_in_sec=1.5,
            bgm_fade_out_sec=2.0,
        )
        self.assertTrue(ok)
        samples = _read_wav_samples(out_faded)
        rms_start = _rms_slice(samples, 0.0, 0.25)
        rms_mid_in = _rms_slice(samples, 0.6, 0.9)
        rms_peak = _rms_slice(samples, 2.0, 3.5)
        rms_mid_out = _rms_slice(samples, 4.8, 5.2)
        rms_end = _rms_slice(samples, 5.75, 6.0)

        self.assertLess(rms_start, rms_mid_in)
        self.assertLess(rms_mid_in, rms_peak * 0.9)
        self.assertGreater(rms_peak, 12000)
        self.assertLess(rms_end, rms_mid_out)
        self.assertLess(rms_mid_out, rms_peak * 0.9)

        # Đặt 0 giây tắt cả fade in và fade out
        out_flat = self.root / "flat.wav"
        ok_flat = _extract_standard_wav(
            src_wav,
            out_flat,
            bgm_total_dur=4.0,
            bgm_fade_in_sec=0.0,
            bgm_fade_out_sec=0.0,
        )
        self.assertTrue(ok_flat)
        flat_samples = _read_wav_samples(out_flat)
        self.assertAlmostEqual(_rms_slice(flat_samples, 0.05, 0.35), _rms_slice(flat_samples, 1.5, 2.5), delta=400)
        self.assertAlmostEqual(_rms_slice(flat_samples, 3.65, 3.95), _rms_slice(flat_samples, 1.5, 2.5), delta=400)

        # Tổng fade_in + fade_out vượt tổng thời lượng vẫn không lỗi
        out_short = self.root / "short.wav"
        self.assertTrue(
            _extract_standard_wav(
                src_wav,
                out_short,
                bgm_total_dur=2.0,
                bgm_fade_in_sec=3.0,
                bgm_fade_out_sec=3.0,
            )
        )

    def test_image_preview_chain_merges_and_ducks_smoothly(self):
        windows: list[BgmDuckWindow] = []
        # 3 ảnh preview liên tiếp cách nhau 0.08s, cùng mức duck 0.03 -> phải gộp thành 1 cửa sổ duy nhất
        _append_or_merge_bgm_window(windows, BgmDuckWindow(2.00, 4.00, 0.03, 0.30, 0.35))
        _append_or_merge_bgm_window(windows, BgmDuckWindow(4.08, 6.08, 0.03, 0.30, 0.35))
        _append_or_merge_bgm_window(windows, BgmDuckWindow(6.16, 8.16, 0.03, 0.30, 0.35))
        # Chuỗi khác ở thẻ sau (cách xa > 0.15s) phải tách thành cửa sổ riêng
        _append_or_merge_bgm_window(windows, BgmDuckWindow(10.00, 11.50, 0.0, 0.30, 0.35))
        self.assertEqual(len(windows), 2)
        self.assertAlmostEqual(windows[0].start_sec, 2.00)
        self.assertAlmostEqual(windows[0].end_sec, 8.16)
        self.assertAlmostEqual(windows[1].start_sec, 10.00)
        self.assertAlmostEqual(windows[1].volume, 0.0)

        tone_wav = self.root / "bgm.wav"
        _write_constant_tone_wav(tone_wav, duration_sec=13.0, amplitude=20000)
        master = array.array("h", [0]) * (int(13.0 * SAMPLE_RATE) * NUM_CHANNELS)
        _mix_wav_into_buffer(master, tone_wav, 0.0, volume=0.20, max_dur=13.0, windows=windows)

        rms_normal = _rms_slice(master, 0.5, 1.5)
        rms_fade_down = _rms_slice(master, 2.08, 2.22)
        rms_duck_mid = _rms_slice(master, 3.0, 3.5)
        # Khe nối giữa ảnh 1 và ảnh 2 (4.00..4.08) phải giữ nguyên mức duck, KHÔNG vọt lên mức gốc
        rms_between_imgs = _rms_slice(master, 3.98, 4.10)
        rms_fade_up = _rms_slice(master, 7.90, 8.08)
        rms_after = _rms_slice(master, 8.5, 9.5)
        # Mức duck = 0.0 ở cửa sổ 2 phải im lặng hoàn toàn ở đoạn giữa
        rms_muted = _rms_slice(master, 10.45, 11.05)

        self.assertGreater(rms_normal, 2400)
        self.assertLess(rms_duck_mid, rms_fade_down)
        self.assertLess(rms_fade_down, rms_normal)
        self.assertAlmostEqual(rms_between_imgs, rms_duck_mid, delta=50)
        self.assertLess(rms_duck_mid, rms_fade_up)
        self.assertLess(rms_fade_up, rms_after)
        self.assertAlmostEqual(rms_after, rms_normal, delta=50)
        self.assertLess(rms_muted, 5.0)

    def test_cli_payload_parses_fade_and_image_bgm_volume(self):
        args = cli.build_parser().parse_args([])
        cfg = cli.build_render_config_from_payload(
            {"bgm_fade_in_sec": 1.2, "bgm_fade_out_sec": 3.5},
            "mix_rule",
            [],
            None,
            5.4,
            args,
        )
        self.assertAlmostEqual(cfg.bgm_fade_in_sec, 1.2)
        self.assertAlmostEqual(cfg.bgm_fade_out_sec, 3.5)

        cfg_zero = cli.build_render_config_from_payload(
            {"bgm_fade_in": 0, "bgm_fade_out": 0},
            "mix_rule",
            [],
            None,
            5.4,
            args,
        )
        self.assertEqual(cfg_zero.bgm_fade_in_sec, 0.0)
        self.assertEqual(cfg_zero.bgm_fade_out_sec, 0.0)

        card = StoryCard(
            card_id="c1",
            role="main_post",
            username="u1",
            raw_text="hello",
            attached_images=[
                AttachedImage(image_id="i0", image_path="a.png", image_url="/a.png"),
                AttachedImage(image_id="i1", image_path="b.png", image_url="/b.png"),
            ],
        )
        cli._apply_single_override(card, {"preview_bgm_volume": 0.04})
        self.assertAlmostEqual(card.image_bgm_volume, 0.04)
        self.assertTrue(all(a.bgm_volume == 0.04 for a in card.attached_images))
        self.assertIn("image_bgm_volume", card.overrides_applied)

    async def test_ordered_media_preserves_image_bgm_volume(self):
        spec = MediaSpec(type="image", index=0, duration=2.0, bgm_volume=0.05)
        snap = {"scraped_image_urls": ["https://example.com/a.jpg"]}
        with patch.object(cli, "download_and_polish_image_url", return_value=(400, 400)):
            items = await cli._ordered_media([spec], snap, self.root, 0)
        self.assertEqual(len(items), 1)
        self.assertAlmostEqual(items[0].bgm_volume, 0.05)

    def test_last_card_and_attachment_motion_out_segments(self):
        c1 = self.root / "c1.png"
        c2 = self.root / "c2.png"
        Image.new("RGBA", (800, 320), (30, 30, 35, 255)).save(c1)
        Image.new("RGBA", (800, 320), (45, 45, 55, 255)).save(c2)

        # Kiểm tra khung hình exit: alpha giảm đều từ rõ nét -> mờ dần -> trong suốt hoàn toàn
        im1 = Image.open(c1).convert("RGBA")
        im2 = Image.open(c2).convert("RGBA")
        f0 = _render_stack_exit_frame([im2, im1], 0.0, 300.0)
        fmid = _render_stack_exit_frame([im2, im1], 0.5, 300.0)
        flate = _render_stack_exit_frame([im2, im1], 0.75, 300.0)
        fend = _render_stack_exit_frame([im2, im1], 1.0, 300.0)
        a0 = f0.getchannel("A").getextrema()[1]
        amid = fmid.getchannel("A").getextrema()[1]
        alate = flate.getchannel("A").getextrema()[1]
        aend = fend.getchannel("A").getextrema()[1]
        self.assertGreater(a0, 250)
        self.assertLess(amid, a0 - 15)
        self.assertLess(alate, amid - 40)
        self.assertGreater(alate, 20)
        self.assertEqual(aend, 0)

        tmp = self.root / "stack_tmp"
        tmp.mkdir()
        segs = build_card_stack_segments(
            [(c1, 0.14, 2.00), (c2, 2.00, 4.00)],
            tmp,
            preferred_screen_y=460,
            transition_dur=0.42,
            exit_last_card=True,
            max_end_t=4.85,
        )
        out_segs = [s for s in segs if "stack_out_" in s.file_path.name]
        self.assertEqual(len(out_segs), 1)
        self.assertAlmostEqual(out_segs[0].start_t, 4.00)
        self.assertGreater(out_segs[0].end_t, 4.25)
        self.assertLess(out_segs[0].end_t, 4.85)
        self.assertTrue(out_segs[0].is_animated_video)

        # Khi exit_last_card=False (kết thúc ở ảnh preview), ảnh cuối có att_out mượt
        segs_no_exit = build_card_stack_segments(
            [(c1, 0.14, 2.00)],
            tmp,
            exit_last_card=False,
            max_end_t=4.85,
        )
        self.assertFalse(any("stack_out_" in s.file_path.name for s in segs_no_exit))

        att_segs = build_attachment_pop_segments(
            [(c1, 2.04, 4.04)],
            tmp,
            exit_last_attachment=True,
            max_end_t=4.93,
        )
        att_outs = [s for s in att_segs if "att_out_" in s.file_path.name]
        self.assertEqual(len(att_outs), 1)
        self.assertAlmostEqual(att_outs[0].start_t, 4.04)

    async def test_end_to_end_render_no_delay_ducking_and_smooth_exit(self):
        # Tạo nền video, ảnh thẻ, ảnh preview và BGM tone ổn định để đo chính xác kết quả MP4 thật
        bg_mp4 = self.root / "bg.mp4"
        subprocess.run(
            [
                FFMPEG_BIN, "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=#102030:s=360x640:d=14:r=30",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(bg_mp4),
            ],
            check=True,
        )
        bgm_wav = self.root / "bgm_src.wav"
        _write_constant_tone_wav(bgm_wav, duration_sec=20.0, amplitude=22000, freq=330.0)

        c1_png = self.root / "card1.png"
        c2_png = self.root / "card2.png"
        p1_png = self.root / "prev1.png"
        p2_png = self.root / "prev2.png"
        Image.new("RGBA", (860, 300), (240, 240, 240, 255)).save(c1_png)
        Image.new("RGBA", (860, 300), (250, 230, 80, 255)).save(c2_png)
        Image.new("RGBA", (700, 700), (80, 180, 240, 255)).save(p1_png)
        Image.new("RGBA", (700, 700), (180, 90, 220, 255)).save(p2_png)

        def make_project(job_id: str, duck_vol: float | None) -> StoryboardProject:
            return StoryboardProject(
                job_id=job_id,
                source_url="https://www.threads.com/@test/post/1",
                op_username="test",
                cards=[
                    StoryCard(
                        card_id="op",
                        role="main_post",
                        username="test",
                        raw_text="card one",
                        image_path=str(c1_png),
                        image_width=860,
                        image_height=300,
                        min_duration=2.0,
                        image_bgm_volume=duck_vol,
                        attached_images=[
                            AttachedImage(
                                image_id="i0",
                                image_path=str(p1_png),
                                image_url="/i0.png",
                                width=700,
                                height=700,
                                duration=1.5,
                            ),
                            AttachedImage(
                                image_id="i1",
                                image_path=str(p2_png),
                                image_url="/i1.png",
                                width=700,
                                height=700,
                                duration=1.5,
                            ),
                        ],
                    ),
                    StoryCard(
                        card_id="cmt1",
                        role="comment",
                        username="reply",
                        raw_text="card two",
                        image_path=str(c2_png),
                        image_width=860,
                        image_height=300,
                        min_duration=2.0,
                    ),
                ],
                render_config=RenderConfig(
                    voice_mode="no_tts",
                    subtitle_enabled=False,
                    transition="card_stack",
                    transition_duration=0.42,
                    bgm_enabled=True,
                    bgm_volume=0.20,
                    bgm_fade_in_sec=1.0,
                    bgm_fade_out_sec=1.5,
                    sfx_volume=0.0,
                ),
            )

        out_dir = self.root / "outputs"
        out_dir.mkdir()
        with (
            patch.object(renderer, "JOBS_DIR", self.root),
            patch.object(renderer, "OUTPUTS_DIR", out_dir),
            patch.object(renderer, "_pick_background_video", return_value=bg_mp4),
            patch.object(renderer, "_pick_bgm_track", return_value=bgm_wav),
        ):
            proj_duck = make_project("job_duck", 0.03)
            proj_noduck = make_project("job_noduck", None)
            mp4_duck = await render_storyboard_video(proj_duck)
            mp4_noduck = await render_storyboard_video(proj_noduck)

        self.assertTrue(mp4_duck.exists())
        self.assertTrue(mp4_noduck.exists())

        # Luồng video giữ nguyên hoàn toàn không delay khi bật ducking
        self.assertEqual(proj_duck.cards[0].start_sec, proj_noduck.cards[0].start_sec)
        self.assertEqual(proj_duck.cards[0].end_sec, proj_noduck.cards[0].end_sec)
        self.assertEqual(proj_duck.cards[1].start_sec, proj_noduck.cards[1].start_sec)
        self.assertEqual(proj_duck.cards[1].end_sec, proj_noduck.cards[1].end_sec)

        # Kiểm tra âm thanh trích xuất từ master_audio.wav của bản có ducking
        duck_audio = _read_wav_samples(self.root / "job_duck" / "render_tmp" / "master_audio.wav")
        noduck_audio = _read_wav_samples(self.root / "job_noduck" / "render_tmp" / "master_audio.wav")
        # Trong chuỗi 2 ảnh preview (card0 ends ~2.14, preview chain ~2.18..5.26)
        preview_start = proj_duck.cards[0].end_sec + 0.04
        rms_duck_prev = _rms_slice(duck_audio, preview_start + 0.5, preview_start + 2.3)
        rms_noduck_prev = _rms_slice(noduck_audio, preview_start + 0.5, preview_start + 2.3)
        self.assertLess(rms_duck_prev, rms_noduck_prev * 0.30)

        # Kiểm tra fade-in ở đầu và fade-out ở cuối video
        total_dur = len(duck_audio) / (SAMPLE_RATE * NUM_CHANNELS)
        self.assertLess(_rms_slice(duck_audio, 0.0, 0.2), _rms_slice(duck_audio, 1.2, 1.8) * 0.5)
        self.assertLess(_rms_slice(duck_audio, total_dur - 0.2, total_dur), _rms_slice(duck_audio, total_dur - 2.2, total_dur - 1.6) * 0.3)

        # Kiểm tra motion-out của card cuối trên MP4 thật:
        # Card 2 màu vàng sáng (250, 230, 80) trên nền xanh tối (#102030).
        # Tại card2.end_sec + 0.14s: card đang fade out (vẫn sáng hơn nền thuần);
        # Tại card2.end_sec + 0.55s: card đã biến mất hoàn toàn (chỉ còn nền tối).
        def avg_brightness_center(mp4: Path, t_sec: float) -> float:
            raw = subprocess.check_output(
                [
                    FFMPEG_BIN, "-loglevel", "error", "-ss", f"{t_sec:.3f}", "-i", str(mp4),
                    "-frames:v", "1", "-vf", "crop=400:200:340:500", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
                ]
            )
            return sum(raw) / max(1, len(raw))

        c2_end = proj_duck.cards[1].end_sec
        bright_hold = avg_brightness_center(mp4_duck, c2_end - 0.30)
        bright_exiting = avg_brightness_center(mp4_duck, c2_end + 0.14)
        bright_gone = avg_brightness_center(mp4_duck, c2_end + 0.55)
        self.assertGreater(bright_hold, 120)
        self.assertGreater(bright_exiting, bright_gone + 20)
        self.assertLess(bright_exiting, bright_hold - 10)
        self.assertLess(bright_gone, 40)

    async def test_inline_dub_pause_markers_audio_and_subtitles(self):
        # Kiểm tra bộ phân tích cú pháp [dừng Xs] và làm sạch phụ đề
        segs = parse_tts_segments("bích phương [dừng 1s] khá bảnh")
        self.assertEqual(segs, [("text", "bích phương"), ("pause", 1.0), ("text", "khá bảnh")])
        self.assertEqual(strip_pause_markers("bích phương [dừng 1s] khá bảnh"), "bích phương khá bảnh")
        self.assertEqual(
            parse_tts_segments("nhìn kỹ [dừng 1,5 giây] rồi xem [pause: 0.8s] tiếp"),
            [("text", "nhìn kỹ"), ("pause", 1.5), ("text", "rồi xem"), ("pause", 0.8), ("text", "tiếp")],
        )
        self.assertEqual(
            parse_tts_segments("xem [ảnh] này [dung 0.5s] đỉnh thật"),
            [("text", "xem [ảnh] này"), ("pause", 0.5), ("text", "đỉnh thật")],
        )

        # Tổng hợp WAV giả lập 2 đoạn đọc 0.5s ngăn bởi [dừng 1s] -> tổng 2.0s với khoảng im lặng chính xác ở giữa
        async def fake_chunk(spoken, persona, dst_wav, target_sps=5.4):
            _write_constant_tone_wav(dst_wav, duration_sec=0.5, amplitude=15000, freq=520.0)
            words = spoken.split()
            wb = [
                {"text": w, "start": round(i * 0.25, 4), "end": round((i + 1) * 0.25, 4)}
                for i, w in enumerate(words)
            ]
            get_word_timings_path(dst_wav).write_text(__import__("json").dumps(wb, ensure_ascii=False), encoding="utf-8")
            return 0.5

        out_wav = self.root / "dub_pause.wav"
        with patch.object(tts_engine, "_synthesize_single_chunk_wav", side_effect=fake_chunk):
            dur = await synthesize_voice_wav("bích phương [dừng 1s] khá bảnh", "nam_hong_bien", out_wav)

        self.assertAlmostEqual(dur, 2.0, delta=0.02)
        samples = _read_wav_samples(out_wav)
        self.assertGreater(_rms_slice(samples, 0.05, 0.45), 8000)
        self.assertEqual(_rms_slice(samples, 0.55, 1.45), 0.0)
        self.assertGreater(_rms_slice(samples, 1.55, 1.95), 8000)

        timings = load_word_timings(out_wav)
        self.assertEqual([w["text"] for w in timings], ["bích", "phương", "khá", "bảnh"])
        self.assertLessEqual(timings[1]["end"], 0.52)
        self.assertGreaterEqual(timings[2]["start"], 1.48)

        # Phụ đề tự bỏ thẻ [dừng 1s] và tách thành 2 dòng riêng qua khoảng dừng (không lộ vế sau sớm)
        timed_words = align_subtitle_words(
            "bích phương [dừng 1s] khá bảnh",
            out_wav,
            dur,
            spoken_tts_text="bích phương [dừng 1s] khá bảnh",
        )
        self.assertEqual([w.text for w in timed_words], ["bích", "phương", "khá", "bảnh"])
        chunks = chunk_words_single_line(timed_words, font_size=74, max_words=4)
        self.assertEqual(len(chunks), 2)
        self.assertEqual([w.text for w in chunks[0].words], ["bích", "phương"])
        self.assertEqual([w.text for w in chunks[1].words], ["khá", "bảnh"])
        self.assertLessEqual(chunks[0].end, 0.55)
        self.assertGreaterEqual(chunks[1].start, 1.45)

    async def test_attachment_pop_in_has_no_blink_frame_before_hold(self):
        """Đảm bảo ảnh preview pop-in không bao giờ chớp mất 1 frame khi chuyển từ att_anim sang att_hold."""
        bg_mp4 = self.root / "bg_black.mp4"
        subprocess.run(
            [
                FFMPEG_BIN, "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=black:s=360x640:d=8:r=30",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(bg_mp4),
            ],
            check=True,
        )
        card_png = self.root / "card_blink.png"
        att_png = self.root / "att_blink.png"
        Image.new("RGBA", (860, 280), (40, 40, 50, 255)).save(card_png)
        Image.new("RGBA", (700, 700), (255, 255, 255, 255)).save(att_png)

        # Thử 3 mốc min_duration lệch pha 1/30s (tương đương att_start rơi vào đầu/giữa/cuối chu kỳ frame)
        out_dir = self.root / "out_blink"
        out_dir.mkdir()
        for idx, card_min_dur in enumerate((1.505, 1.515, 1.525)):
            proj = StoryboardProject(
                job_id=f"job_blink_{idx}",
                source_url="https://www.threads.com/@test/post/1",
                op_username="test",
                cards=[
                    StoryCard(
                        card_id="op",
                        role="main_post",
                        username="test",
                        raw_text="card",
                        image_path=str(card_png),
                        image_width=860,
                        image_height=280,
                        min_duration=card_min_dur,
                        attached_images=[
                            AttachedImage(
                                image_id="i0",
                                image_path=str(att_png),
                                image_url="/i0.png",
                                width=700,
                                height=700,
                                duration=1.2,
                            )
                        ],
                    )
                ],
                render_config=RenderConfig(
                    voice_mode="no_tts",
                    subtitle_enabled=False,
                    transition="card_stack",
                    bgm_enabled=False,
                    sfx_volume=0.0,
                ),
            )
            with (
                patch.object(renderer, "JOBS_DIR", self.root),
                patch.object(renderer, "OUTPUTS_DIR", out_dir),
                patch.object(renderer, "_pick_background_video", return_value=bg_mp4),
            ):
                mp4 = await render_storyboard_video(proj)

            att_start = proj.cards[0].end_sec + 0.04
            raw = subprocess.check_output(
                [
                    FFMPEG_BIN, "-loglevel", "error", "-i", str(mp4),
                    "-vf", "crop=20:20:530:910", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
                ]
            )
            fsize = 20 * 20 * 3
            f_start = max(0, int(att_start * 30) - 1)
            f_end = int((att_start + 0.70) * 30)
            vals = [sum(raw[fn * fsize : (fn + 1) * fsize]) / fsize for fn in range(f_start, f_end)]
            # Sau khi ảnh đã pop-in đạt độ sáng > 200, KHÔNG được tụt xuống < 180 ở bất kỳ frame nào (hết chớp)
            seen_bright = False
            for v in vals:
                if v > 200:
                    seen_bright = True
                elif seen_bright:
                    self.fail(f"Phát hiện chớp mất ảnh (card_min_dur={card_min_dur}): vals={[round(x, 1) for x in vals]}")
            self.assertTrue(seen_bright, f"Ảnh không hiện lên: vals={[round(x, 1) for x in vals]}")

    async def test_inline_sfx_inside_dub_parses_waits_and_mixes_in_render(self):
        # 1. Phân tích cú pháp [sfx: ...] cùng [dừng Xs], vol và wait
        segs = parse_tts_segments("bích phương [sfx: vine_boom] [dừng 0.8s] khá bảnh [sfx: bruh, vol=0.7, wait]")
        self.assertEqual(
            segs,
            [
                ("text", "bích phương"),
                ("sfx", {"sfx": "vine_boom", "volume": None, "wait": False}),
                ("pause", 0.8),
                ("text", "khá bảnh"),
                ("sfx", {"sfx": "bruh", "volume": 0.7, "wait": True}),
            ],
        )
        self.assertEqual(
            strip_pause_markers("bích phương [sfx: vine_boom] [dừng 0.8s] khá bảnh [sfx: bruh, vol=0.7, wait]"),
            "bích phương khá bảnh",
        )
        self.assertEqual(
            parse_tts_segments("đỉnh [sfx_wait: ối dồi ôi, 0.9] luôn"),
            [
                ("text", "đỉnh"),
                ("sfx", {"sfx": "ối dồi ôi", "volume": 0.9, "wait": True}),
                ("text", "luôn"),
            ],
        )

        # 2. Tổng hợp WAV ghi chính xác .sfx.json & tự chèn khoảng chờ khi có wait
        async def fake_chunk(spoken, persona, dst_wav, target_sps=5.4):
            _write_constant_tone_wav(dst_wav, duration_sec=0.40, amplitude=12000, freq=440.0)
            return 0.40

        wav_wait = self.root / "dub_sfx_wait.wav"
        with (
            patch.object(tts_engine, "_synthesize_single_chunk_wav", side_effect=fake_chunk),
            patch.object(tts_engine, "_resolve_inline_sfx_wait_duration", return_value=0.60),
        ):
            dur_w = await synthesize_voice_wav("tưởng gì [sfx: vine_boom, wait] ai dè", "nam_hong_bien", wav_wait)
        self.assertAlmostEqual(dur_w, 1.40, delta=0.02)
        cues_w = load_sfx_cues(wav_wait)
        self.assertEqual(len(cues_w), 1)
        self.assertEqual(cues_w[0]["sfx"], "vine_boom")
        self.assertAlmostEqual(cues_w[0]["offset"], 0.40, delta=0.02)
        self.assertTrue(cues_w[0]["wait"])

        # 3. End-to-end render: ảnh preview có dub "bích phương [sfx: pop] [dừng 0.8s] khá bảnh"
        # SFX pop phải được trộn đúng ngay sau "bích phương" trong khoảng im lặng 0.8s của dub!
        bg_mp4 = self.root / "bg_sfx.mp4"
        subprocess.run(
            [
                FFMPEG_BIN, "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=#101820:s=360x640:d=8:r=30",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(bg_mp4),
            ],
            check=True,
        )
        card_png = self.root / "card_is.png"
        att_png = self.root / "att_is.png"
        Image.new("RGBA", (860, 260), (40, 40, 50, 255)).save(card_png)
        Image.new("RGBA", (700, 700), (220, 220, 230, 255)).save(att_png)

        # Tạo 1 file SFX giả 0.30s tone mạnh 1200Hz để đo RMS chính xác
        fake_sfx = self.root / "fake_boom.wav"
        _write_constant_tone_wav(fake_sfx, duration_sec=0.30, amplitude=22000, freq=1200.0)

        proj = StoryboardProject(
            job_id="job_inline_sfx",
            source_url="https://www.threads.com/@test/post/1",
            op_username="test",
            cards=[
                StoryCard(
                    card_id="op",
                    role="main_post",
                    username="test",
                    raw_text="card text",
                    clean_tts_text="mở bài",
                    image_path=str(card_png),
                    image_width=860,
                    image_height=260,
                    min_duration=1.2,
                    attached_images=[
                        AttachedImage(
                            image_id="i0",
                            image_path=str(att_png),
                            image_url="/i0.png",
                            width=700,
                            height=700,
                            duration=1.0,
                            tts_text="bích phương [sfx: vine_boom] [dừng 0.8s] khá bảnh",
                        )
                    ],
                )
            ],
            render_config=RenderConfig(
                voice_mode="nam_hong_bien",
                subtitle_enabled=False,
                transition="card_stack",
                bgm_enabled=False,
                sfx_volume=1.0,
                tts_volume=1.0,
            ),
        )

        out_dir = self.root / "out_is"
        out_dir.mkdir()
        with (
            patch.object(renderer, "JOBS_DIR", self.root),
            patch.object(renderer, "OUTPUTS_DIR", out_dir),
            patch.object(renderer, "_pick_background_video", return_value=bg_mp4),
            patch.object(tts_engine, "_synthesize_single_chunk_wav", side_effect=fake_chunk),
            patch.object(renderer, "resolve_sfx_path", return_value=fake_sfx),
        ):
            mp4 = await render_storyboard_video(proj)

        self.assertTrue(mp4.exists())
        master = _read_wav_samples(self.root / "job_inline_sfx" / "render_tmp" / "master_audio.wav")
        att_tts_start = proj.cards[0].end_sec + 0.04 + 0.08
        # 0.00..0.40: "bích phương" (có tiếng)
        # 0.40..0.70: khoảng dừng 0.8s NHƯNG có SFX vine_boom phát ngay tại offset 0.40 -> RMS phải lớn!
        # 0.78..1.12: phần sau của khoảng dừng 0.8s sau khi SFX 0.30s dứt -> im lặng!
        # 1.25..1.55: "khá bảnh" (có tiếng trở lại)
        self.assertGreater(_rms_slice(master, att_tts_start + 0.05, att_tts_start + 0.35), 4000)
        self.assertGreater(_rms_slice(master, att_tts_start + 0.45, att_tts_start + 0.65), 4000)
        self.assertLess(_rms_slice(master, att_tts_start + 0.80, att_tts_start + 1.10), 100)
        self.assertGreater(_rms_slice(master, att_tts_start + 1.25, att_tts_start + 1.55), 4000)

    def test_full_card_mode_preserves_heart_reply_bar_and_crop_only_before_preview(self):
        # 1. Quy tắc auto: cắt trọn bài (full) cho bài thường, chỉ cắt lửng (crop) trước preview
        self.assertEqual(scraper.resolve_effective_card_mode("auto", has_preview=False), "full")
        self.assertEqual(scraper.resolve_effective_card_mode("auto", has_preview=True), "crop")
        self.assertEqual(scraper.resolve_effective_card_mode("full", has_preview=True), "full")
        self.assertEqual(scraper.resolve_effective_card_mode("crop", has_preview=False), "crop")

        # 2. Payload CLI nhận card_mode (mặc định auto) và alias
        args = cli.build_parser().parse_args([])
        self.assertEqual(cli.build_render_config_from_payload({}, "mix_rule", [], None, 5.4, args).card_mode, "auto")
        self.assertEqual(
            cli.build_render_config_from_payload({"card_mode": "full"}, "mix_rule", [], None, 5.4, args).card_mode,
            "full",
        )
        self.assertEqual(
            cli.build_render_config_from_payload({"crop_mode": "preview"}, "mix_rule", [], None, 5.4, args).card_mode,
            "crop",
        )

        # 3. Tạo ảnh chụp DOM bài dài (1290x1800 -> ở bề rộng 948px cao 1322px > 1060px)
        # Vẽ thanh màu đỏ nổi bật (255, 40, 80) ở 80px cuối cùng giả lập cụm tim/reply
        raw_tall = self.root / "raw_tall_post.png"
        im = Image.new("RGBA", (1290, 1800), (24, 24, 30, 255))
        bar = Image.new("RGBA", (1290, 80), (255, 40, 80, 255))
        im.paste(bar, (0, 1720))
        im.save(raw_tall)

        def has_red_footer(png_path: Path) -> bool:
            with Image.open(png_path) as out_im:
                rgba = out_im.convert("RGBA")
                # Quét 120px cuối cùng ở giữa chiều ngang xem còn dải tim/reply đỏ hay không
                w, h = rgba.size
                cx = w // 2
                return any(rgba.getpixel((cx, y))[0] > 200 and rgba.getpixel((cx, y))[1] < 90 for y in range(max(0, h - 140), h))

        # Mode full (không subtitle, max_height=1420): khung giãn đúng chiều cao 1322 + 2*pad, còn nguyên cụm tim/reply
        pad2 = scraper.CARD_SHADOW_PAD * 2
        out_full = self.root / "card_full.png"
        fw, fh = scraper.polish_card_image(raw_tall, out_full, role="main_post", capture_mode="full", max_height=1420)
        self.assertEqual(fw, 948 + pad2)
        self.assertEqual(fh, 1322 + pad2)
        self.assertTrue(has_red_footer(out_full))

        # Mode full với bài siêu dài vượt vùng an toàn (max_height=1176): co tỷ lệ đồng đều, KHÔNG cắt cụt cụm tim/reply
        raw_ultra = self.root / "raw_ultra_post.png"
        im_u = Image.new("RGBA", (1290, 2400), (24, 24, 30, 255))
        im_u.paste(Image.new("RGBA", (1290, 100), (255, 40, 80, 255)), (0, 2300))
        im_u.save(raw_ultra)
        out_ultra = self.root / "card_ultra_full.png"
        uw, uh = scraper.polish_card_image(raw_ultra, out_ultra, role="main_post", capture_mode="full", max_height=1176)
        self.assertEqual(uh, 1176 + pad2)
        self.assertLess(uw, 948 + pad2)
        self.assertTrue(has_red_footer(out_ultra))

        # Mode crop (trước preview): cắt lửng tại 1060 + 2*pad
        out_crop = self.root / "card_crop.png"
        cw, ch = scraper.polish_card_image(raw_tall, out_crop, role="main_post", capture_mode="crop", max_height=1420)
        self.assertEqual(cw, 948 + pad2)
        self.assertEqual(ch, 1060 + pad2)
        self.assertFalse(has_red_footer(out_crop))

        # 4. card_animator hiển thị trọn thẻ full cao 1378px ngay cả khi có phụ đề (max_bottom_screen_y=1415),
        # không cắt mất cụm tim/reply và không tràn xuống vùng phụ đề
        tmp_anim = self.root / "anim_full_tmp"
        tmp_anim.mkdir()
        segs = build_card_stack_segments(
            [(out_full, 0.14, 2.50)],
            tmp_anim,
            preferred_screen_y=460,
            max_bottom_screen_y=1415,
            exit_last_card=True,
            max_end_t=3.35,
        )
        hold_seg = next(s for s in segs if "stack_hold_" in s.file_path.name)
        with Image.open(hold_seg.file_path) as hold_im:
            rgba = hold_im.convert("RGBA")
            w, h = rgba.size
            cx = w // 2
            red_ys = [y for y in range(h) if rgba.getpixel((cx, y))[0] > 200 and rgba.getpixel((cx, y))[1] < 90]
            self.assertTrue(red_ys, "Cụm tim/reply bị mất trong stack_hold của thẻ full!")
            # Phải nằm gọn phía trên vùng phụ đề (1415 - STACK_CANVAS_Y(160) = 1255)
            self.assertLessEqual(max(red_ys), 1255)

    async def test_image_and_video_previews_fade_out_smoothly_mid_video(self):
        """Mọi ảnh preview và video preview giữa video đều phải biến mất mượt (không hard cut)."""
        bg_mp4 = self.root / "bg_dark_exit.mp4"
        clip_mp4 = self.root / "clip_white.mp4"
        subprocess.run(
            [
                FFMPEG_BIN, "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=black:s=360x640:d=12:r=30",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(bg_mp4),
            ],
            check=True,
        )
        subprocess.run(
            [
                FFMPEG_BIN, "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=white:s=320x320:d=2:r=30",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip_mp4),
            ],
            check=True,
        )
        card1_png = self.root / "c1_ex.png"
        card2_png = self.root / "c2_ex.png"
        att_img = self.root / "att_white.png"
        Image.new("RGBA", (860, 260), (40, 40, 50, 255)).save(card1_png)
        Image.new("RGBA", (860, 260), (40, 40, 50, 255)).save(card2_png)
        Image.new("RGBA", (700, 700), (255, 255, 255, 255)).save(att_img)

        att_video = AttachedVideo(
            media_id="v0",
            path=str(clip_mp4.relative_to(Path.cwd())),
            width=320,
            height=320,
            has_audio=False,
            source_duration=2.0,
            start_time=0.0,
            end_time=1.8,
            duration=1.8,
            playback_speed=1.0,
            original_volume=0.0,
            fit="contain",
            scale=1.0,
            loop=False,
            transition="auto",
        )
        proj = StoryboardProject(
            job_id="job_smooth_media_exit",
            source_url="https://www.threads.com/@test/post/1",
            op_username="test",
            cards=[
                StoryCard(
                    card_id="op",
                    role="main_post",
                    username="test",
                    raw_text="card one",
                    image_path=str(card1_png),
                    image_width=860,
                    image_height=260,
                    min_duration=1.0,
                    media=[
                        AttachedImage(
                            image_id="i0",
                            image_path=str(att_img),
                            image_url="/i0.png",
                            width=700,
                            height=700,
                            duration=1.6,
                        ),
                        att_video,
                    ],
                ),
                StoryCard(
                    card_id="cmt",
                    role="comment",
                    username="u2",
                    raw_text="card two",
                    image_path=str(card2_png),
                    image_width=860,
                    image_height=260,
                    min_duration=1.2,
                ),
            ],
            render_config=RenderConfig(
                voice_mode="no_tts",
                subtitle_enabled=False,
                transition="card_stack",
                bgm_enabled=False,
                sfx_volume=0.0,
            ),
        )

        out_dir = self.root / "out_smooth_media"
        out_dir.mkdir()
        with (
            patch.object(renderer, "JOBS_DIR", self.root),
            patch.object(renderer, "OUTPUTS_DIR", out_dir),
            patch.object(renderer, "_pick_background_video", return_value=bg_mp4),
        ):
            mp4 = await render_storyboard_video(proj)

        def center_bright(t_sec: float) -> float:
            raw = subprocess.check_output(
                [
                    FFMPEG_BIN, "-loglevel", "error", "-ss", f"{t_sec:.3f}", "-i", str(mp4),
                    "-frames:v", "1", "-vf", "crop=40:40:520:900", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
                ]
            )
            return sum(raw) / max(1, len(raw))

        # 1. Ảnh preview giữa video: giữa hold sáng rõ (>220), giai đoạn exit mờ dần trung gian, vừa hết là đen (<20)
        img_start = proj.cards[0].end_sec + 0.04
        img_end = img_start + 1.6
        b_img_hold = center_bright(img_start + 0.80)
        b_img_exit = center_bright(img_end - 0.11)
        b_img_done = center_bright(img_end + 0.02)
        self.assertGreater(b_img_hold, 220)
        self.assertGreater(b_img_exit, 25)
        self.assertLess(b_img_exit, b_img_hold - 35)
        self.assertLess(b_img_done, 25)

        # 2. Video preview giữa video (transition='auto'): cũng mờ dần mượt trước khi kết thúc
        vid_start = att_video.start_sec
        vid_end = att_video.end_sec
        b_vid_hold = center_bright(vid_start + 0.80)
        b_vid_exit = center_bright(vid_end - 0.09)
        b_vid_done = center_bright(vid_end + 0.02)
        self.assertGreater(b_vid_hold, 220)
        self.assertGreater(b_vid_exit, 25)
        self.assertLess(b_vid_exit, b_vid_hold - 35)
        self.assertLess(b_vid_done, 25)

    async def test_video_loop_toggle_creates_seamless_background_loop(self):
        """video_loop hỗ trợ 2 chế độ ('clean' và 'infinite') + 2 chế độ audio ('dip' và 'crossfade')."""
        args = cli.build_parser().parse_args([])
        cfg_off = cli.build_render_config_from_payload({}, "mix_rule", [], None, 5.4, args)
        self.assertEqual(cfg_off.video_loop, "off")
        self.assertEqual(cfg_off.video_loop_audio, "dip")

        cfg_clean = cli.build_render_config_from_payload({"video_loop": True}, "mix_rule", [], None, 5.4, args)
        self.assertEqual(cfg_clean.video_loop, "clean")
        self.assertAlmostEqual(cfg_clean.bgm_fade_in_sec, 0.35)
        self.assertAlmostEqual(cfg_clean.bgm_fade_out_sec, 0.65)

        cfg_inf = cli.build_render_config_from_payload(
            {"seamless_loop": "infinite", "video_loop_audio": "crossfade"},
            "mix_rule",
            [],
            None,
            5.4,
            args,
        )
        self.assertEqual(cfg_inf.video_loop, "infinite")
        self.assertEqual(cfg_inf.video_loop_audio, "crossfade")

        # Kiểm tra pixel-perfect khớp đầu-cuối cho cả 2 chế độ loop card_stack ('clean' và 'infinite')
        c0 = self.root / "loop_c0.png"
        c1 = self.root / "loop_c1.png"
        c2 = self.root / "loop_c2.png"
        Image.new("RGBA", (860, 260), (240, 240, 245, 255)).save(c0)
        Image.new("RGBA", (860, 260), (80, 180, 240, 255)).save(c1)
        Image.new("RGBA", (860, 260), (240, 160, 70, 255)).save(c2)

        for mode in ("clean", "infinite"):
            tmp_m = self.root / f"loop_stack_{mode}"
            tmp_m.mkdir()
            segs = build_card_stack_segments(
                [(c0, 0.0, 1.5), (c1, 1.5, 3.0), (c2, 3.0, 4.5)],
                tmp_m,
                preferred_screen_y=460,
                transition_dur=0.42,
                exit_last_card=True,
                max_end_t=5.18,
                loop_mode=mode,
            )
            hold0 = next(s for s in segs if s.file_path.name == "stack_hold_00.png")
            loop_in = next(s for s in segs if s.file_path.name == "stack_loop_in.mov")
            loop_hold = next(s for s in segs if s.file_path.name == "stack_loop_hold.png")
            self.assertEqual(hold0.start_t, 0.0)
            self.assertAlmostEqual(loop_in.start_t, 4.5)
            # Frame mở đầu (t=0) và frame chốt cuối vòng lặp phải trùng khớp 100% pixel!
            self.assertEqual(hold0.file_path.read_bytes(), loop_hold.file_path.read_bytes())

            # Chế độ 'clean': phía trên OP ở t=0 hoàn toàn trong suốt; chế độ 'infinite': có thẻ cũ lấp ló
            with Image.open(hold0.file_path) as h0_im:
                top_alpha = h0_im.convert("RGBA").getpixel((540, 220))[3]
            if mode == "clean":
                self.assertEqual(top_alpha, 0)
            else:
                self.assertGreater(top_alpha, 200)

        # Kiểm tra audio loop crossfade: không hạ tiếng về 0 ở đầu và cuối (equal-power liên tục)
        tone = self.root / "loop_tone.wav"
        _write_constant_tone_wav(tone, duration_sec=10.0, amplitude=18000, freq=330.0)
        xf_wav = self.root / "bgm_xf.wav"
        ok_xf = _extract_standard_wav(
            tone,
            xf_wav,
            bgm_total_dur=5.0,
            bgm_loop_crossfade_sec=0.90,
        )
        self.assertTrue(ok_xf)
        xf_samples = _read_wav_samples(xf_wav)
        rms_xf_start = _rms_slice(xf_samples, 0.0, 0.30)
        rms_xf_mid = _rms_slice(xf_samples, 2.0, 2.5)
        rms_xf_end = _rms_slice(xf_samples, 4.70, 5.0)
        self.assertGreater(rms_xf_start, rms_xf_mid * 0.85)
        self.assertGreater(rms_xf_end, rms_xf_mid * 0.80)

        # Tạo video nền đổi màu rõ rệt theo thời gian: 0..1.5s xanh dương, 1.5..6s đỏ tươi
        bg_mp4 = self.root / "bg_shift.mp4"
        subprocess.run(
            [
                FFMPEG_BIN, "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=blue:s=360x640:d=6:r=30",
                "-vf", "drawbox=color=red:t=fill:enable='gte(t,1.5)'",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(bg_mp4),
            ],
            check=True,
        )
        out_dir = self.root / "out_loop"
        out_dir.mkdir()

        def sample_corner_rgb(mp4: Path, t_sec: float) -> tuple[float, float, float]:
            raw = subprocess.check_output(
                [
                    FFMPEG_BIN, "-loglevel", "error", "-ss", f"{t_sec:.3f}", "-i", str(mp4),
                    "-frames:v", "1", "-vf", "crop=40:40:20:20", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
                ]
            )
            n = len(raw) // 3
            return (
                sum(raw[0::3]) / n,
                sum(raw[1::3]) / n,
                sum(raw[2::3]) / n,
            )

        proj_loop = StoryboardProject(
            job_id="job_loop_on",
            source_url="https://www.threads.com/@test/post/1",
            op_username="test",
            cards=[
                StoryCard(
                    card_id="op",
                    role="main_post",
                    username="test",
                    raw_text="loop test",
                    image_path=str(c0),
                    image_width=860,
                    image_height=260,
                    min_duration=2.2,
                )
            ],
            render_config=RenderConfig(
                voice_mode="no_tts",
                subtitle_enabled=False,
                transition="card_stack",
                bg_dim=0.0,
                video_loop=True,
                bgm_enabled=False,
                sfx_volume=0.0,
            ),
        )
        with (
            patch.object(renderer, "JOBS_DIR", self.root),
            patch.object(renderer, "OUTPUTS_DIR", out_dir),
            patch.object(renderer, "_pick_background_video", return_value=bg_mp4),
            patch.object(renderer.random, "uniform", return_value=0.0),
        ):
            mp4_loop = await render_storyboard_video(proj_loop)

        dur_loop = proj_loop.cards[0].end_sec + 0.85
        rgb_start = sample_corner_rgb(mp4_loop, 0.03)
        rgb_mid = sample_corner_rgb(mp4_loop, dur_loop * 0.55)
        rgb_end = sample_corner_rgb(mp4_loop, dur_loop - 0.05)

        # Mở đầu xanh dương (B >> R), giữa video đỏ (R >> B), cuối video crossfade về lại xanh dương trùng đầu!
        self.assertGreater(rgb_start[2], rgb_start[0] + 100)
        self.assertGreater(rgb_mid[0], rgb_mid[2] + 100)
        self.assertGreater(rgb_end[2], rgb_end[0] + 80)

    async def test_short_image_ducking_below_2s_is_silently_skipped(self):
        """Ducking ảnh preview < 2.0s tự bỏ qua nhẹ nhàng (không lỗi, giữ nguyên BGM), >= 2.0s vẫn duck bình thường."""
        bg_mp4 = self.root / "bg_short_duck.mp4"
        subprocess.run(
            [
                FFMPEG_BIN, "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=#101820:s=360x640:d=12:r=30",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(bg_mp4),
            ],
            check=True,
        )
        bgm_wav = self.root / "bgm_short_duck.wav"
        _write_constant_tone_wav(bgm_wav, duration_sec=20.0, amplitude=20000, freq=330.0)
        c_png = self.root / "c_sd.png"
        p_png = self.root / "p_sd.png"
        Image.new("RGBA", (860, 260), (40, 40, 50, 255)).save(c_png)
        Image.new("RGBA", (700, 700), (180, 180, 200, 255)).save(p_png)

        proj = StoryboardProject(
            job_id="job_short_duck_guard",
            source_url="https://www.threads.com/@test/post/1",
            op_username="test",
            cards=[
                # Card 0: 1 ảnh ngắn 1.2s (< 2.0s) có truyền image_bgm_volume=0.02 -> phải bị bỏ qua!
                StoryCard(
                    card_id="c0",
                    role="main_post",
                    username="test",
                    raw_text="card 0",
                    image_path=str(c_png),
                    image_width=860,
                    image_height=260,
                    min_duration=1.5,
                    image_bgm_volume=0.02,
                    attached_images=[
                        AttachedImage(
                            image_id="short_img",
                            image_path=str(p_png),
                            image_url="/p.png",
                            width=700,
                            height=700,
                            duration=1.2,
                        )
                    ],
                ),
                # Card 1: 2 ảnh ngắn 1.2s + 1.2s liền nhau (gộp = 2.48s >= 2.0s) -> VẪN DUCK!
                StoryCard(
                    card_id="c1",
                    role="comment",
                    username="u2",
                    raw_text="card 1",
                    image_path=str(c_png),
                    image_width=860,
                    image_height=260,
                    min_duration=1.5,
                    image_bgm_volume=0.02,
                    attached_images=[
                        AttachedImage(
                            image_id="chain_0",
                            image_path=str(p_png),
                            image_url="/p.png",
                            width=700,
                            height=700,
                            duration=1.2,
                        ),
                        AttachedImage(
                            image_id="chain_1",
                            image_path=str(p_png),
                            image_url="/p.png",
                            width=700,
                            height=700,
                            duration=1.2,
                        ),
                    ],
                ),
            ],
            render_config=RenderConfig(
                voice_mode="no_tts",
                subtitle_enabled=False,
                transition="card_stack",
                bgm_enabled=True,
                bgm_volume=0.20,
                bgm_fade_in_sec=0.0,
                bgm_fade_out_sec=0.0,
                sfx_volume=0.0,
            ),
        )

        out_dir = self.root / "out_short_duck"
        out_dir.mkdir()
        with (
            patch.object(renderer, "JOBS_DIR", self.root),
            patch.object(renderer, "OUTPUTS_DIR", out_dir),
            patch.object(renderer, "_pick_background_video", return_value=bg_mp4),
            patch.object(renderer, "_pick_bgm_track", return_value=bgm_wav),
        ):
            mp4 = await render_storyboard_video(proj)

        self.assertTrue(mp4.exists())
        self.assertEqual(len(proj.skipped_short_bgm_ducks), 1)
        self.assertAlmostEqual(proj.skipped_short_bgm_ducks[0]["duration_sec"], 1.2, delta=0.05)

        master = _read_wav_samples(self.root / "job_short_duck_guard" / "render_tmp" / "master_audio.wav")
        rms_card0 = _rms_slice(master, 0.4, 1.2)
        short_start = proj.cards[0].end_sec + 0.04
        rms_short_img = _rms_slice(master, short_start + 0.35, short_start + 0.85)
        chain_start = proj.cards[1].end_sec + 0.04
        rms_chain_img = _rms_slice(master, chain_start + 0.50, chain_start + 1.90)

        # Đoạn ảnh 1.2s giữ nguyên âm lượng BGM gốc (không bị duck); chuỗi 2.48s bị duck sâu rõ rệt
        self.assertAlmostEqual(rms_short_img, rms_card0, delta=150)
        self.assertLess(rms_chain_img, rms_card0 * 0.25)

    def test_default_bgm_volume_and_two_pass_normalizer(self):
        from backend.asset_manager import measure_audio_loudness, normalize_bgm_file

        self.assertAlmostEqual(RenderConfig().bgm_volume, 0.1, places=4)
        args = cli.build_parser().parse_args([])
        self.assertAlmostEqual(args.bgm_volume, 0.1, places=4)
        cfg = cli.build_render_config_from_payload({"mode": "storyboard"}, "mix_rule", [], None, 5.4, args)
        self.assertAlmostEqual(cfg.bgm_volume, 0.1, places=4)

        card = StoryCard(
            card_id="c_boost",
            role="main_post",
            username="u",
            raw_text="hello",
            attached_images=[AttachedImage(image_id="img_0", image_path="/tmp/a.png", image_url="/a.png", duration=2.5)],
        )
        cli._apply_single_override(card, {"image_bgm_volume": 0.35})
        self.assertAlmostEqual(card.image_bgm_volume, 0.35, places=4)
        self.assertAlmostEqual(card.attached_images[0].bgm_volume, 0.35, places=4)

        quiet_wav = self.root / "quiet_bgm.wav"
        loud_wav = self.root / "loud_bgm.wav"
        norm_q = self.root / "norm_q.mp3"
        norm_l = self.root / "norm_l.mp3"
        _write_constant_tone_wav(quiet_wav, 3.0, amplitude=1200, freq=220.0)
        _write_constant_tone_wav(loud_wav, 3.0, amplitude=26000, freq=220.0)
        normalize_bgm_file(quiet_wav, norm_q)
        normalize_bgm_file(loud_wav, norm_l)
        st_q = measure_audio_loudness(norm_q)
        st_l = measure_audio_loudness(norm_l)
        self.assertAlmostEqual(st_q["input_i"], st_l["input_i"], delta=0.6)
        self.assertLessEqual(st_q["input_tp"], -1.0)
        self.assertLessEqual(st_l["input_tp"], -1.0)


if __name__ == "__main__":
    unittest.main()
