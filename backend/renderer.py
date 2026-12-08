"""Engine dựng video 9:16 tốc độ cao bằng FFmpeg CLI và bộ trộn âm thanh PCM chuẩn."""

from __future__ import annotations

import array
import asyncio
from dataclasses import dataclass
import hashlib
from pathlib import Path
import random
import subprocess
from typing import Optional
import uuid
import wave

from PIL import Image

from .analyzer import (
    is_asset_excluded,
    normalize_ban_tokens,
    pick_sfx_for_card,
    resolve_default_boom_sfx,
)
from .asset_manager import probe_media_info, to_media_url
from .config import (
    AUDIO_EXTS,
    BACKGROUND_CATEGORIES,
    BACKGROUNDS_DIR,
    BASE_DIR,
    BGM_DIR,
    FFMPEG_BIN,
    IMAGE_EXTS,
    JOBS_DIR,
    OUTPUTS_DIR,
    SFX_MEMES_DIR,
    SFX_TRANSITIONS_DIR,
    VIDEO_EXTS,
)
from .models import RenderConfig, StoryboardProject
from .tts_engine import format_speed_label, get_wav_duration, synthesize_voice_wav

SAMPLE_RATE = 44100
NUM_CHANNELS = 2


@dataclass
class OverlayEvent:
    """Một lớp hình ảnh hoặc video đè lên trên Layer phủ tối trong timeline."""

    kind: str           # card_image | post_image | meme_video | meme_image
    file_path: Path
    start_t: float
    end_t: float
    y_expr: str
    greenscreen_hex: Optional[str] = None


def _extract_standard_wav(
    src_path: Path,
    dst_wav: Path,
    max_dur: Optional[float] = None,
    fade_out_sec: float = 0.0,
    loop_to_dur: Optional[float] = None,
) -> bool:
    """Chuyển bất kỳ file âm thanh/video nào sang WAV 44100Hz 16-bit stereo."""
    cmd = [FFMPEG_BIN, "-y"]
    if loop_to_dur and loop_to_dur > 0:
        cmd.extend(["-stream_loop", "-1", "-i", str(src_path), "-t", f"{loop_to_dur:.3f}", "-vn"])
    else:
        cmd.extend(["-i", str(src_path), "-vn"])
        if max_dur and max_dur > 0:
            cmd.extend(["-t", f"{max_dur:.3f}"])

    af_parts: list[str] = []
    if loop_to_dur and loop_to_dur > 1.2:
        fade_start = max(0.2, loop_to_dur - 0.8)
        af_parts.append(f"afade=t=in:st=0:d=0.40,afade=t=out:st={fade_start:.3f}:d=0.80")
    elif fade_out_sec > 0 and max_dur and max_dur > fade_out_sec + 0.15:
        fade_start = max(0.05, max_dur - fade_out_sec)
        af_parts.append(f"afade=t=out:st={fade_start:.3f}:d={fade_out_sec:.3f}")

    if af_parts:
        cmd.extend(["-af", ",".join(af_parts)])

    cmd.extend(
        [
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            str(NUM_CHANNELS),
            "-sample_fmt",
            "s16",
            "-c:a",
            "pcm_s16le",
            str(dst_wav),
        ]
    )
    res = subprocess.run(cmd, capture_output=True, timeout=60)
    return res.returncode == 0 and dst_wav.exists() and get_wav_duration(dst_wav) > 0.05


def _mix_wav_into_buffer(
    master: array.array,
    wav_path: Path,
    start_sec: float,
    volume: float = 1.0,
    max_dur: Optional[float] = None,
) -> None:
    """Trộn mẫu âm thanh WAV stereo 16-bit vào mảng PCM tổng."""
    if not wav_path.exists() or volume <= 0:
        return
    try:
        with wave.open(str(wav_path), "rb") as wf:
            if wf.getframerate() != SAMPLE_RATE or wf.getnchannels() != NUM_CHANNELS or wf.getsampwidth() != 2:
                return
            raw = wf.readframes(wf.getnframes())
    except Exception:
        return

    src = array.array("h")
    src.frombytes(raw)
    if not src:
        return

    start_idx = max(0, int(round(start_sec * SAMPLE_RATE)) * NUM_CHANNELS)
    limit_samples = len(src)
    if max_dur is not None:
        limit_samples = min(limit_samples, int(round(max_dur * SAMPLE_RATE)) * NUM_CHANNELS)

    end_idx = min(len(master), start_idx + limit_samples)
    for i in range(end_idx - start_idx):
        mixed = int(master[start_idx + i] + src[i] * volume)
        if mixed > 32767:
            mixed = 32767
        elif mixed < -32768:
            mixed = -32768
        master[start_idx + i] = mixed


def _match_single_sfx(
    query: str,
    trans_sfx: list[Path],
    meme_sfx: list[Path],
) -> Optional[Path]:
    """Khớp 1 tên SFX theo stem/tên file/chuỗi con trong danh sách đã lọc."""
    all_sfx = trans_sfx + meme_sfx
    q = (query or "").strip().lower()
    if not q:
        return None
    norm_q = q.removesuffix(".mp3").removesuffix(".wav").removesuffix(".m4a")
    for p in all_sfx:
        stem = p.stem.lower()
        short_stem = stem.split("__", 1)[1] if "__" in stem else stem
        if q == p.name.lower() or norm_q in {stem, short_stem}:
            return p
    for p in all_sfx:
        if norm_q and norm_q in p.stem.lower():
            return p
    return None


def _resolve_manual_sfx(
    sfx_name: str,
    prev_sfx: Optional[Path] = None,
    exclude_sfx: Optional[set[str]] = None,
) -> Optional[Path]:
    """
    Tìm file SFX chuyển cảnh hoặc meme SFX theo tên/chế độ:
    - 'none'/'off'/'mute': tắt hẳn SFX.
    - 'boom_slap_bonk' (alias 'bsb', 'boom_slap_bonk_shuffle'): shuffle 3 tiếng vine_boom/slap/bonk không lặp liền kề.
    - Danh sách cách dấu phẩy (vd 'vine_boom,slap,quack'): shuffle trong danh sách đó.
    - 'random_mix' / 'random_meme_sfx' / 'random_all': shuffle kho tương ứng (tránh exclude_sfx & prev_sfx).
    """
    query = (sfx_name or "").strip().lower()
    if query in {"none", "off", "mute", "no_sfx", "false", "0"}:
        return None

    trans_sfx = (
        [
            p for p in sorted(SFX_TRANSITIONS_DIR.iterdir())
            if p.is_file() and p.suffix.lower() in AUDIO_EXTS and not is_asset_excluded(p, exclude_sfx)
        ]
        if SFX_TRANSITIONS_DIR.exists()
        else []
    )
    meme_sfx = (
        [
            p for p in sorted(SFX_MEMES_DIR.iterdir())
            if p.is_file() and p.suffix.lower() in AUDIO_EXTS and not is_asset_excluded(p, exclude_sfx)
        ]
        if SFX_MEMES_DIR.exists()
        else []
    )
    all_sfx = trans_sfx + meme_sfx
    if not all_sfx:
        boom = resolve_default_boom_sfx()
        return None if (boom and is_asset_excluded(boom, exclude_sfx)) else boom

    sys_rng = random.SystemRandom()

    if query in {"boom_slap_bonk", "boom_slap_bonk_shuffle", "boom_slap_bonk_mix", "boom slap bonk", "bsb"}:
        trio = []
        for stem_target in ("vine_boom", "slap", "bonk"):
            m = _match_single_sfx(stem_target, trans_sfx, meme_sfx)
            if m and m not in trio:
                trio.append(m)
        src_pool = trio or trans_sfx or all_sfx
        pool = [p for p in src_pool if prev_sfx is None or p.resolve() != prev_sfx.resolve()]
        return sys_rng.choice(pool or src_pool)

    if "," in query:
        custom_pool = []
        for part in query.split(","):
            m = _match_single_sfx(part, trans_sfx, meme_sfx)
            if m and m not in custom_pool:
                custom_pool.append(m)
        if custom_pool:
            pool = [p for p in custom_pool if prev_sfx is None or p.resolve() != prev_sfx.resolve()]
            return sys_rng.choice(pool or custom_pool)

    if query == "random_mix":
        src_pool = trans_sfx or all_sfx
        pool = [p for p in src_pool if prev_sfx is None or p.resolve() != prev_sfx.resolve()]
        return sys_rng.choice(pool or src_pool)

    if query in {"random_meme_sfx", "random_all"}:
        src_pool = meme_sfx if (query == "random_meme_sfx" and meme_sfx) else all_sfx
        pool = [p for p in src_pool if prev_sfx is None or p.resolve() != prev_sfx.resolve()]
        return sys_rng.choice(pool or src_pool)

    matched = _match_single_sfx(query, trans_sfx, meme_sfx)
    if matched:
        return matched

    boom = resolve_default_boom_sfx()
    if boom and not is_asset_excluded(boom, exclude_sfx):
        return boom
    return sys_rng.choice(trans_sfx or all_sfx)


def _pick_background_video(cfg: RenderConfig) -> Path:
    """Chọn video nền theo cấu hình (đường dẫn, tên file/stem hoặc ngẫu nhiên), ưu tiên video thật nếu có."""
    bg_q = (cfg.bg_file or "").strip()
    if bg_q and bg_q.lower() not in {"random", "auto"}:
        explicit = (BASE_DIR / bg_q).resolve()
        if explicit.exists() and explicit.is_file():
            return explicit
        norm_bg = bg_q.lower().removesuffix(".mp4").removesuffix(".mov").removesuffix(".webm")
        all_bg = (
            [p for p in sorted(BACKGROUNDS_DIR.rglob("*")) if p.is_file() and p.suffix.lower() in VIDEO_EXTS]
            if BACKGROUNDS_DIR.exists()
            else []
        )
        for p in all_bg:
            if p.name.lower() == bg_q.lower() or p.stem.lower() == norm_bg:
                return p
        for p in all_bg:
            if norm_bg and norm_bg in p.stem.lower():
                return p

    cats = (
        [cfg.bg_category]
        if cfg.bg_category in BACKGROUND_CATEGORIES
        else list(BACKGROUND_CATEGORIES.keys())
    )
    pool: list[Path] = []
    for cat in cats:
        cat_dir = BACKGROUNDS_DIR / cat
        if cat_dir.exists():
            pool.extend(
                p for p in cat_dir.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTS
            )

    if not pool:
        for cat in BACKGROUND_CATEGORIES:
            cat_dir = BACKGROUNDS_DIR / cat
            if cat_dir.exists():
                pool.extend(
                    p for p in cat_dir.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTS
                )

    if not pool:
        raise FileNotFoundError("Kho video nền đang trống! Hãy tải hoặc thêm ít nhất 1 video nền.")

    real_videos = [p for p in pool if not p.name.startswith("demo_")]
    return random.choice(real_videos if real_videos else pool)


def _pick_bgm_track(cfg: RenderConfig) -> Optional[Path]:
    """Chọn bản nhạc nền huyền thoại trong assets/bgm/ (tắt, theo tên file/stem hoặc random)."""
    if not cfg.bgm_enabled:
        return None
    bgm_q = (cfg.bgm_file or "").strip()
    if bgm_q.lower() in {"none", "off", "false", "mute", "0"}:
        return None
    if bgm_q and bgm_q.lower() not in {"random", "auto"}:
        explicit = (BASE_DIR / bgm_q).resolve()
        if explicit.exists() and explicit.is_file():
            return explicit
        if BGM_DIR.exists():
            tracks = [p for p in sorted(BGM_DIR.iterdir()) if p.is_file() and p.suffix.lower() in AUDIO_EXTS]
            norm_bgm = bgm_q.lower().removesuffix(".mp3").removesuffix(".wav").removesuffix(".m4a")
            for p in tracks:
                if p.name.lower() == bgm_q.lower() or p.stem.lower() == norm_bgm:
                    return p
            for p in tracks:
                if norm_bgm and norm_bgm in p.stem.lower():
                    return p
    if not BGM_DIR.exists():
        return None
    pool = [p for p in sorted(BGM_DIR.iterdir()) if p.is_file() and p.suffix.lower() in AUDIO_EXTS]
    if not pool:
        return None
    return random.SystemRandom().choice(pool)


def _detect_greenscreen_hex(video_path: Path, probe_png: Path) -> Optional[str]:
    """Tự nhận diện clip meme phông xanh lá đồng nhất ở >= 4/6 điểm biên để tách nền an toàn."""
    try:
        cmd = [
            FFMPEG_BIN,
            "-y",
            "-ss",
            "0.25",
            "-i",
            str(video_path),
            "-vframes",
            "1",
            "-vf",
            "scale=320:-2",
            str(probe_png),
        ]
        res = subprocess.run(cmd, capture_output=True, timeout=20)
        if res.returncode != 0 or not probe_png.exists():
            return None
        with Image.open(probe_png) as im:
            rgb = im.convert("RGB")
            w, h = rgb.size
            if w < 20 or h < 20:
                return None
            sample_pts = [
                (8, 8),
                (w - 9, 8),
                (8, h // 2),
                (w - 9, h // 2),
                (8, h - 9),
                (w - 9, h - 9),
            ]
            green_samples: list[tuple[int, int, int]] = []
            for x, y in sample_pts:
                r, g, b = rgb.getpixel((x, y))
                if g >= 175 and r < 85 and b < 85 and g > r * 1.75 and g > b * 1.75:
                    green_samples.append((r, g, b))
            if len(green_samples) >= 4:
                rs = [c[0] for c in green_samples]
                gs = [c[1] for c in green_samples]
                if max(gs) - min(gs) <= 38 and max(rs) - min(rs) <= 38:
                    avg_r = sum(rs) // len(green_samples)
                    avg_g = sum(gs) // len(green_samples)
                    avg_b = sum(c[2] for c in green_samples) // len(green_samples)
                    return f"0x{avg_r:02X}{avg_g:02X}{avg_b:02X}"
    except Exception:
        return None
    finally:
        probe_png.unlink(missing_ok=True)
    return None


def _prepare_meme_video_clip(src_video: Path, dst_video: Path, duration: float) -> bool:
    """Chuẩn hóa clip video meme ngắn về chiều rộng tối đa 860px (cao & rộng luôn chia hết cho 2), 30fps, không tiếng."""
    cmd = [
        FFMPEG_BIN,
        "-y",
        "-i",
        str(src_video),
        "-t",
        f"{duration:.3f}",
        "-an",
        "-vf",
        "fps=30,scale=860:720:force_original_aspect_ratio=decrease,scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1,format=yuv420p",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        str(dst_video),
    ]
    res = subprocess.run(cmd, capture_output=True, timeout=60)
    return res.returncode == 0 and dst_video.exists() and dst_video.stat().st_size > 1000


def _build_background_layer_filter(cfg: RenderConfig, bg_w: int, bg_h: int) -> list[str]:
    """
    Dựng đúng thứ tự lớp dưới cùng -> giữa:
    1) Background Video: mặc định cover_9_16 (full 100% khung hình dọc, video gốc 16:9 tự crop gọn 2 bên, không viền mờ trên/dưới).
    2) Layer Phủ Tối (drawbox đen mờ) áp trực tiếp lên background TRƯỚC KHI đè bài viết chính.
    """
    zoom = max(1.0, min(1.6, float(cfg.bg_zoom if cfg.bg_zoom is not None else 1.0)))
    dim_alpha = max(0.0, min(0.85, float(cfg.bg_dim if cfg.bg_dim is not None else 0.38)))
    dim_filter = f",drawbox=x=0:y=0:w=1080:h=1920:color=black@{dim_alpha:.2f}:t=fill" if dim_alpha > 0.01 else ""

    is_landscape = bg_w >= bg_h or bg_w == 0
    if cfg.bg_fit_mode == "fit_16_9" and is_landscape:
        fg_w = max(1080, int(round(1080 * zoom / 2) * 2))
        fg_h = max(608, int(round(608 * zoom / 2) * 2))
        return [
            f"[0:v]setpts=PTS/{cfg.bg_speed:.3f},fps=30,setsar=1,split=2[bg_amb_in][bg_fg_in]",
            "[bg_amb_in]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=24:3[bg_amb]",
            f"[bg_fg_in]scale={fg_w}:{fg_h}:force_original_aspect_ratio=increase,crop=1080:608[bg_fg]",
            "[bg_amb][bg_fg]overlay=x=0:y=750[bg_composed]",
            f"[bg_composed]setsar=1{dim_filter},format=yuv420p[bg_base]",
        ]

    # Mặc định: Full khung hình 9:16 (video gốc 16:9 tự crop 2 bên trái/phải, phủ kín 100% dọc)
    scaled_w = int(round(1080 * zoom / 2) * 2)
    scaled_h = int(round(1920 * zoom / 2) * 2)
    return [
        (
            f"[0:v]setpts=PTS/{cfg.bg_speed:.3f},fps=30,"
            f"scale={scaled_w}:{scaled_h}:force_original_aspect_ratio=increase,"
            f"crop=1080:1920,setsar=1{dim_filter},format=yuv420p[bg_base]"
        )
    ]


async def render_storyboard_video(
    project: StoryboardProject,
    progress_cb=None,
    exclude_sfx: Optional[set[str]] = None,
) -> Path:
    """Render toàn bộ storyboard thành video MP4 dọc 1080x1920 chuẩn thứ tự lớp & âm thanh."""
    cfg = project.render_config
    banned_sfx = normalize_ban_tokens(exclude_sfx) if (exclude_sfx and not isinstance(exclude_sfx, set)) else (exclude_sfx or set())
    job_dir = JOBS_DIR / project.job_id
    render_tmp = job_dir / "render_tmp"
    render_tmp.mkdir(parents=True, exist_ok=True)
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

    enabled_cards = [c for c in project.cards if c.enabled]
    if not enabled_cards:
        raise ValueError("Chưa có thẻ nội dung nào được bật để xuất video.")

    if progress_cb:
        progress_cb(10, f"Đang tạo giọng đọc ({format_speed_label(cfg.speech_sps)}) và tính timeline...")

    # Tạo song song trước các file WAV TTS (giới hạn 3 luồng đồng thời) để xuất video cực nhanh và không nghẽn mạng
    tts_results: dict[str, tuple[Path, float]] = {}
    if cfg.voice_mode != "no_tts":
        sps_tag = int(round(cfg.speech_sps * 10))
        sem = asyncio.Semaphore(3)

        async def _prep_tts(card_item) -> None:
            if card_item.voice_id == "no_tts":
                return
            spoken_text = (card_item.clean_tts_text or card_item.raw_text).strip()
            text_hash = hashlib.md5(spoken_text.encode("utf-8")).hexdigest()[:6]
            tts_wav = job_dir / f"tts_{card_item.card_id}_{card_item.voice_id}_s{sps_tag}_{text_hash}.wav"
            cached_dur = get_wav_duration(tts_wav)
            if cached_dur > 0.1:
                tts_results[card_item.card_id] = (tts_wav, cached_dur)
                return
            async with sem:
                dur = await synthesize_voice_wav(
                    spoken_text,
                    card_item.voice_id,
                    tts_wav,
                    emotion=card_item.meme.emotion if card_item.meme else "laugh",
                    target_sps=cfg.speech_sps,
                )
            tts_results[card_item.card_id] = (tts_wav, dur)

        await asyncio.gather(*[_prep_tts(c) for c in enabled_cards])

    timeline_audio_events: list[tuple[Path, float, float, Optional[float]]] = []
    overlay_events: list[OverlayEvent] = []
    sfx_wav_cache: dict[str, Path] = {}
    used_sfx_rels: set[str] = set()
    rng = random.SystemRandom()

    def get_standard_sfx(src_sfx: Optional[Path]) -> Optional[Path]:
        if not src_sfx or not src_sfx.exists():
            return None
        key = str(src_sfx.resolve())
        if key in sfx_wav_cache:
            return sfx_wav_cache[key]
        out_w = render_tmp / f"sfx_{len(sfx_wav_cache):02d}.wav"
        if _extract_standard_wav(src_sfx, out_w, max_dur=1.45, fade_out_sec=0.12):
            sfx_wav_cache[key] = out_w
            return out_w
        return None

    cursor_t = 0.12
    prev_sfx_file: Optional[Path] = None

    for idx, card in enumerate(enabled_cards):
        if progress_cb:
            progress_cb(
                15 + int(25 * idx / len(enabled_cards)),
                f"Đang xử lý giọng đọc thẻ {idx + 1}/{len(enabled_cards)}...",
            )

        # Nạp audio TTS đã tạo song song ở bước trước
        tts_dur = 0.0
        if cfg.voice_mode != "no_tts" and card.voice_id != "no_tts" and card.card_id in tts_results:
            tts_wav, tts_dur = tts_results[card.card_id]
            if tts_dur > 0.1:
                timeline_audio_events.append((tts_wav, cursor_t + 0.06, cfg.tts_volume, None))
                card.audio_path = str(tts_wav)
                card.audio_duration = round(tts_dur, 2)

        if tts_dur <= 0.1:
            word_count = len((card.clean_tts_text or card.raw_text).split())
            tts_dur = max(1.6, min(6.0, word_count * 0.18))

        card_end = cursor_t + 0.06 + tts_dur + 0.22
        card.start_sec = round(cursor_t, 2)
        card.end_sec = round(card_end, 2)

        # Lớp Bài viết / Bình luận đặt LÊN TRÊN lớp phủ tối tại vị trí thoáng (không che vùng 16:9 dưới)
        card_img = Path(card.image_path)
        if not card_img.is_absolute():
            card_img = BASE_DIR / card_img
        if card_img.exists():
            safe_y = min(cfg.card_y_offset, max(130, 1480 - card.image_height))
            overlay_events.append(
                OverlayEvent(
                    kind="card_image",
                    file_path=card_img,
                    start_t=cursor_t,
                    end_t=card_end,
                    y_expr=str(safe_y),
                )
            )

        # Quy tắc SFX ngay sau mỗi thẻ:
        # Mặc định là Vine Boom; chỉ dùng SFX biểu cảm shuffle khi Gemini có confidence >= ngưỡng tin cậy
        sfx_mode = card.transition_sfx or "auto_boom"
        if sfx_mode == "auto_boom":
            emo = card.meme.emotion if card.meme else "confused"
            conf = float(card.meme.confidence if card.meme else 0.0)
            sel_cand = (
                BASE_DIR / card.meme.selected_sfx_path
                if (card.meme and card.meme.selected_sfx_path)
                else None
            )
            if sel_cand and sel_cand.exists() and not is_asset_excluded(sel_cand, banned_sfx):
                chosen_sfx = sel_cand
            else:
                chosen_sfx = pick_sfx_for_card(
                    emotion=emo,
                    confidence=conf,
                    confidence_threshold=cfg.sfx_confidence_threshold,
                    used_sfx=used_sfx_rels,
                    rng=rng,
                    exclude_sfx=banned_sfx,
                )
        else:
            chosen_sfx = _resolve_manual_sfx(
                sfx_mode, prev_sfx=prev_sfx_file, exclude_sfx=banned_sfx
            )

        if chosen_sfx:
            prev_sfx_file = chosen_sfx
        std_sfx = get_standard_sfx(chosen_sfx)
        actual_sfx_name = chosen_sfx.name if (chosen_sfx and std_sfx and cfg.sfx_volume > 0) else None
        card.rendered_sfx_name = actual_sfx_name
        if card.meme:
            card.meme.selected_sfx_name = actual_sfx_name
        sfx_dur = get_wav_duration(std_sfx) if std_sfx else 0.0
        sfx_start = max(0.0, card_end - 0.08)

        cursor_t = card_end

        # Hiển thị các hình ảnh đính kèm của bài viết (1-2s/ảnh kèm Vine Boom hoặc SFX)
        if cfg.show_post_images and card.attached_images:
            active_imgs = [a for a in card.attached_images if a.enabled]
            for att in active_imgs:
                att_file = Path(att.image_path)
                if not att_file.is_absolute():
                    att_file = BASE_DIR / att_file
                if not att_file.exists():
                    continue
                att_start = cursor_t + 0.05
                att_dur = float(
                    att.duration if (att.duration and att.duration >= 0.5) else cfg.post_image_duration
                )
                att_end = att_start + att_dur
                att_mode = cfg.post_image_sfx or "auto_boom"
                if att_mode == "auto_boom":
                    att_sfx_file = resolve_default_boom_sfx()
                    if att_sfx_file and is_asset_excluded(att_sfx_file, banned_sfx):
                        att_sfx_file = None
                else:
                    att_sfx_file = _resolve_manual_sfx(
                        att_mode, prev_sfx=prev_sfx_file, exclude_sfx=banned_sfx
                    )
                if att_sfx_file:
                    prev_sfx_file = att_sfx_file
                att_sfx = get_standard_sfx(att_sfx_file)
                if att_sfx:
                    timeline_audio_events.append((att_sfx, att_start, cfg.sfx_volume, 0.95))
                overlay_events.append(
                    OverlayEvent(
                        kind="post_image",
                        file_path=att_file,
                        start_t=att_start,
                        end_t=att_end,
                        y_expr="(H-h)/2-90",
                    )
                )
                cursor_t = att_end + 0.04

        # Trộn SFX sau thẻ (nếu là Vine Boom thì đánh gọn 0.95s, nếu là biểu cảm dài thì phát 1.25s)
        if std_sfx:
            play_sfx_dur = min(1.25, max(0.55, sfx_dur))
            timeline_audio_events.append((std_sfx, sfx_start, cfg.sfx_volume, play_sfx_dur))

        # Chèn Meme Overlay ngắn gọn (mặc định <= 1.4s) ngay sau thẻ / ảnh đính kèm
        if card.meme:
            card.meme.rendered = False
            card.meme.skip_reason = None
            card.meme.start_sec = None
            card.meme.end_sec = None
            card.meme.rendered_audio_source = None

        if card.meme and card.meme.enabled:
            is_boom = chosen_sfx is not None and "boom" in chosen_sfx.name.lower()
            m_start = cursor_t + (0.04 if is_boom else 0.18)
            m_dur = 0.0
            meme_file: Optional[Path] = None
            if card.meme.meme_path:
                cand = BASE_DIR / card.meme.meme_path
                if cand.exists():
                    meme_file = cand

            if not meme_file and not card.meme.fallback_sfx_path:
                card.meme.skip_reason = "missing_meme_file"
                print(
                    f"[WARN] Bỏ qua meme thẻ @{card.username}: thiếu file {card.meme.meme_path}",
                    flush=True,
                )
            elif meme_file and meme_file.suffix.lower() in VIDEO_EXTS:
                info = probe_media_info(meme_file)
                raw_dur = info.get("duration", 1.4) or 1.4
                m_dur = max(0.75, min(cfg.meme_duration_limit, raw_dur))
                prepped_meme = render_tmp / f"meme_v_{idx:02d}.mp4"
                if _prepare_meme_video_clip(meme_file, prepped_meme, m_dur):
                    gs_hex = _detect_greenscreen_hex(prepped_meme, render_tmp / f"gs_{idx:02d}.png")
                    overlay_events.append(
                        OverlayEvent(
                            kind="meme_video",
                            file_path=prepped_meme,
                            start_t=m_start,
                            end_t=m_start + m_dur,
                            y_expr="(H-h)/2-110",
                            greenscreen_hex=gs_hex,
                        )
                    )
                    card.meme.rendered = True
                    card.meme.start_sec = round(m_start, 2)
                    card.meme.end_sec = round(m_start + m_dur, 2)
                    if info.get("has_audio"):
                        meme_wav = render_tmp / f"meme_a_{idx:02d}.wav"
                        if _extract_standard_wav(meme_file, meme_wav, max_dur=m_dur, fade_out_sec=0.14):
                            timeline_audio_events.append((meme_wav, m_start, cfg.meme_volume, m_dur))
                            if cfg.meme_volume > 0:
                                card.meme.rendered_audio_source = "native_clip_audio"
                    elif card.meme.fallback_sfx_path:
                        fb_path = BASE_DIR / card.meme.fallback_sfx_path
                        if not is_asset_excluded(fb_path, banned_sfx):
                            fb_sfx = get_standard_sfx(fb_path)
                            if fb_sfx:
                                timeline_audio_events.append((fb_sfx, m_start, cfg.meme_volume, m_dur))
                                if cfg.meme_volume > 0:
                                    card.meme.rendered_audio_source = fb_path.name
                else:
                    card.meme.rendered = False
                    card.meme.skip_reason = f"prepare_clip_failed:{meme_file.name}"
                    m_dur = 0.0
                    print(
                        f"[WARN] Bỏ qua meme video thẻ @{card.username}: chuẩn hóa thất bại ({meme_file.name})",
                        flush=True,
                    )

            elif meme_file and meme_file.suffix.lower() in IMAGE_EXTS:
                fb_path = BASE_DIR / card.meme.fallback_sfx_path if card.meme.fallback_sfx_path else None
                std_m_sfx = (
                    get_standard_sfx(fb_path)
                    if (fb_path and not is_asset_excluded(fb_path, banned_sfx))
                    else None
                )
                m_dur = max(0.85, min(cfg.meme_duration_limit, 1.35))
                if std_m_sfx:
                    timeline_audio_events.append((std_m_sfx, m_start, cfg.meme_volume, m_dur))
                    if cfg.meme_volume > 0 and fb_path:
                        card.meme.rendered_audio_source = fb_path.name
                overlay_events.append(
                    OverlayEvent(
                        kind="meme_image",
                        file_path=meme_file,
                        start_t=m_start,
                        end_t=m_start + m_dur,
                        y_expr="(H-h)/2-110",
                    )
                )
                card.meme.rendered = True
                card.meme.start_sec = round(m_start, 2)
                card.meme.end_sec = round(m_start + m_dur, 2)

            else:
                audio_cand = meme_file if (meme_file and meme_file.suffix.lower() in AUDIO_EXTS) else (
                    BASE_DIR / card.meme.fallback_sfx_path if card.meme.fallback_sfx_path else None
                )
                std_m_sfx = (
                    get_standard_sfx(audio_cand)
                    if (audio_cand and not is_asset_excluded(audio_cand, banned_sfx))
                    else None
                )
                if std_m_sfx:
                    m_dur = max(0.80, min(cfg.meme_duration_limit, get_wav_duration(std_m_sfx) + 0.12))
                    timeline_audio_events.append((std_m_sfx, m_start, cfg.meme_volume, m_dur))
                    if cfg.meme_volume > 0 and audio_cand:
                        card.meme.rendered_audio_source = audio_cand.name
                else:
                    card.meme.skip_reason = f"unsupported_meme:{meme_file.name}" if meme_file else "missing_meme_file"

            if m_dur > 0:
                cursor_t = m_start + m_dur + 0.10
            else:
                cursor_t += 0.10
        else:
            if card.meme:
                card.meme.skip_reason = "disabled"
            cursor_t += 0.10

    total_duration = round(cursor_t + 0.65, 2)

    if progress_cb:
        progress_cb(48, "Đang trộn giọng 1.2x, Vine Boom SFX & Nhạc nền huyền thoại...")

    # Pha 2: Trộn toàn bộ âm thanh (Nhạc nền BGM nhỏ + Giọng đọc + SFX + Tiếng meme) thành master_audio.wav
    total_samples = int(round(total_duration * SAMPLE_RATE)) * NUM_CHANNELS
    master_buf = array.array("h", [0] * total_samples)

    bgm_track = _pick_bgm_track(cfg)
    if bgm_track and cfg.bgm_volume > 0.005:
        bgm_wav = render_tmp / "bgm_looped.wav"
        if _extract_standard_wav(bgm_track, bgm_wav, loop_to_dur=total_duration):
            _mix_wav_into_buffer(master_buf, bgm_wav, 0.0, volume=cfg.bgm_volume, max_dur=total_duration)

    for wav_p, start_s, vol, max_d in timeline_audio_events:
        _mix_wav_into_buffer(master_buf, wav_p, start_s, volume=vol, max_dur=max_d)

    master_wav_path = render_tmp / "master_audio.wav"
    with wave.open(str(master_wav_path), "wb") as wf:
        wf.setnchannels(NUM_CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(master_buf.tobytes())

    if progress_cb:
        progress_cb(60, "Đang ghép nền 16:9 -> lớp phủ tối -> thẻ bài sáng nổi bật...")

    # Pha 3: Dựng video theo đúng thứ tự Layer: [1. Background 16:9] -> [2. Layer phủ tối] -> [3. Bài viết/Meme]
    bg_path = _pick_background_video(cfg)
    bg_info = probe_media_info(bg_path)
    bg_src_dur = bg_info.get("duration", 0.0)
    bg_w = int(bg_info.get("width", 1280) or 1280)
    bg_h = int(bg_info.get("height", 720) or 720)
    bg_needed_src = total_duration * cfg.bg_speed

    ffmpeg_inputs: list[str] = []
    if bg_src_dur <= bg_needed_src + 0.5:
        ffmpeg_inputs.extend(["-stream_loop", "-1", "-i", str(bg_path)])
    else:
        max_offset = max(0.0, bg_src_dur - bg_needed_src - 0.5)
        start_offset = random.uniform(0.0, max_offset)
        ffmpeg_inputs.extend(["-ss", f"{start_offset:.2f}", "-i", str(bg_path)])

    # Input 1 luôn là master_audio.wav
    ffmpeg_inputs.extend(["-i", str(master_wav_path)])

    filter_parts: list[str] = _build_background_layer_filter(cfg, bg_w, bg_h)

    cur_label = "bg_base"
    next_input_idx = 2
    for idx, ov in enumerate(overlay_events):
        ffmpeg_inputs.extend(["-i", str(ov.file_path)])
        in_idx = next_input_idx
        next_input_idx += 1

        prep_label = f"ov_prep_{idx}"
        out_label = f"stage_{idx}"

        if ov.kind == "meme_video":
            if ov.greenscreen_hex:
                filter_parts.append(
                    f"[{in_idx}:v]format=rgba,colorkey={ov.greenscreen_hex}:0.27:0.09,"
                    f"despill=type=green,setpts=PTS-STARTPTS+{ov.start_t:.3f}/TB[{prep_label}]"
                )
            else:
                filter_parts.append(
                    f"[{in_idx}:v]setpts=PTS-STARTPTS+{ov.start_t:.3f}/TB[{prep_label}]"
                )
            filter_parts.append(
                f"[{cur_label}][{prep_label}]overlay=x=(W-w)/2:y={ov.y_expr}:"
                f"eof_action=pass:enable='between(t,{ov.start_t:.3f},{ov.end_t:.3f})'[{out_label}]"
            )
        elif ov.kind == "meme_image":
            filter_parts.append(
                f"[{in_idx}:v]scale=840:-2:force_original_aspect_ratio=decrease[{prep_label}]"
            )
            filter_parts.append(
                f"[{cur_label}][{prep_label}]overlay=x=(W-w)/2:y={ov.y_expr}:"
                f"enable='between(t,{ov.start_t:.3f},{ov.end_t:.3f})'[{out_label}]"
            )
        elif ov.kind == "post_image":
            filter_parts.append(
                f"[{in_idx}:v]scale='min(944,iw)':-2:force_original_aspect_ratio=decrease[{prep_label}]"
            )
            filter_parts.append(
                f"[{cur_label}][{prep_label}]overlay=x=(W-w)/2:y={ov.y_expr}:"
                f"enable='between(t,{ov.start_t:.3f},{ov.end_t:.3f})'[{out_label}]"
            )
        else:
            filter_parts.append(
                f"[{cur_label}][{in_idx}:v]overlay=x=(W-w)/2:y={ov.y_expr}:"
                f"enable='between(t,{ov.start_t:.3f},{ov.end_t:.3f})'[{out_label}]"
            )
        cur_label = out_label

    filter_complex = ";".join(filter_parts)
    out_filename = f"su_studio_{project.job_id}_{uuid.uuid4().hex[:5]}.mp4"
    output_mp4 = OUTPUTS_DIR / out_filename

    base_cmd = [FFMPEG_BIN, "-y", *ffmpeg_inputs, "-filter_complex", filter_complex]
    tail_common = [
        "-map",
        f"[{cur_label}]",
        "-map",
        "1:a",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        "-t",
        f"{total_duration:.2f}",
        str(output_mp4),
    ]

    hw_cmd = [
        *base_cmd,
        "-c:v",
        "h264_videotoolbox",
        "-b:v",
        "8M",
        "-pix_fmt",
        "yuv420p",
        *tail_common,
    ]
    res = subprocess.run(hw_cmd, capture_output=True, text=True, timeout=300)
    if res.returncode != 0 or not output_mp4.exists():
        sw_cmd = [
            *base_cmd,
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            *tail_common,
        ]
        res2 = subprocess.run(sw_cmd, capture_output=True, text=True, timeout=300)
        if res2.returncode != 0 or not output_mp4.exists():
            raise RuntimeError(f"FFmpeg render thất bại: {(res2.stderr or res.stderr)[-500:]}")

    project.output_video_path = str(output_mp4)
    project.output_video_url = to_media_url(output_mp4)

    if progress_cb:
        progress_cb(100, "Xuất video MP4 hoàn tất!")

    return output_mp4
