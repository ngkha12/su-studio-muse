"""Engine dựng video 9:16 tốc độ cao bằng FFmpeg CLI, animation xếp hàng thẻ (card_stack) và bộ trộn PCM."""

from __future__ import annotations

import array
import asyncio
from dataclasses import dataclass
import hashlib
import math
from pathlib import Path
import random
import re
import subprocess
from typing import Any, Optional
import unicodedata
import uuid
import wave

from .analyzer import (
    is_asset_excluded,
    normalize_ban_tokens,
    resolve_sfx_path,
)
from .asset_manager import bgm_paths, probe_media_info, to_media_url
from .attachment_style import PAD, video_frame_files
from .card_animator import (
    STACK_CANVAS_H,
    STACK_CANVAS_Y,
    StackClipSegment,
    build_attachment_pop_segments,
    build_card_stack_segments,
)
from .config import (
    BACKGROUND_CATEGORIES,
    BACKGROUNDS_DIR,
    BASE_DIR,
    FFMPEG_BIN,
    JOBS_DIR,
    OUTPUTS_DIR,
    VIDEO_EXTS,
)
from .models import AttachedVideo, RenderConfig, StoryboardProject
from .post_media import prepare_clip, probe
from .subtitle_engine import (
    SubtitleClipSegment,
    analyze_background_and_pick_palette,
    build_card_subtitle_segments,
)
from .tts_engine import format_speed_label, get_wav_duration, load_sfx_cues, strip_pause_markers, synthesize_voice_wav

SAMPLE_RATE = 44100
NUM_CHANNELS = 2
IMAGE_DUCK_FADE_IN_SEC = 0.30
IMAGE_DUCK_FADE_OUT_SEC = 0.35
MIN_IMAGE_DUCK_DURATION_SEC = 2.0
VIDEO_DUCK_FADE_IN_SEC = 0.15
VIDEO_DUCK_FADE_OUT_SEC = 0.18
DUCK_CHAIN_MERGE_GAP_SEC = 0.15
LOOP_BGM_CROSSFADE_SEC = 0.90
LOOP_BGM_DIP_IN_SEC = 0.35
LOOP_BGM_DIP_OUT_SEC = 0.65

# Ưu tiên nhạc nền remix Việt Nam khi bgm_track là random/mặc định
PREFERRED_VN_BGM_STEMS = (
    "em_da_biet_x_khong_sao_ma_em_day_roi_remix",
    "roi_em_se_gap_mot_chang_trai_khac_remix",
)


@dataclass
class BgmDuckWindow:
    """Một khoảng ducking BGM liên tục kèm thời gian fade vào/ra mượt."""

    start_sec: float
    end_sec: float
    volume: float
    fade_in_sec: float = IMAGE_DUCK_FADE_IN_SEC
    fade_out_sec: float = IMAGE_DUCK_FADE_OUT_SEC
    kind: str = "image"


def _append_or_merge_bgm_window(
    windows: list[BgmDuckWindow],
    new_win: BgmDuckWindow,
    max_gap_sec: float = DUCK_CHAIN_MERGE_GAP_SEC,
) -> None:
    """Gộp các ảnh/clip liền kề cùng mức ducking thành 1 khoảng liên tục để tránh nhạc nhấp nhô giữa chuỗi preview."""
    if windows:
        prev = windows[-1]
        if (
            abs(prev.volume - new_win.volume) < 1e-6
            and new_win.start_sec - prev.end_sec <= max_gap_sec
        ):
            prev.end_sec = max(prev.end_sec, new_win.end_sec)
            prev.fade_out_sec = new_win.fade_out_sec
            return
    windows.append(new_win)


@dataclass
class OverlayEvent:
    """Một lớp hình ảnh tĩnh cho chế độ cắt thẳng (cut)."""

    kind: str  # card_image | post_image
    file_path: Path
    start_t: float
    end_t: float
    y_expr: str


def _norm_ascii(text: str) -> str:
    s = unicodedata.normalize("NFD", str(text or ""))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = s.replace("đ", "d").replace("Đ", "D").strip().lower()
    s = re.sub(r"\.(mp3|wav|m4a|ogg|aac|mp4|mov|webm)$", "", s)
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s


def _resolve_manual_sfx(
    sfx_name: str,
    prev_sfx: Optional[Path] = None,
    exclude_sfx: Optional[set[str]] = None,
    emotion: str = "laugh",
) -> Optional[Path]:
    """Wrapper gọi bộ giải mã SFX biểu cảm Việt/quốc tế trong analyzer.py."""
    return resolve_sfx_path(
        sfx_name,
        emotion=emotion,
        prev_sfx=prev_sfx,
        exclude_sfx=exclude_sfx,
        allow_default_fallback=False,
    )


def _extract_standard_wav(
    src_path: Path,
    dst_wav: Path,
    max_dur: Optional[float] = None,
    fade_out_sec: float = 0.0,
    bgm_total_dur: Optional[float] = None,
    bgm_start_sec: float = 0.0,
    bgm_fade_in_sec: float = 0.8,
    bgm_fade_out_sec: float = 2.0,
    bgm_loop_crossfade_sec: float = 0.0,
    is_sfx: bool = False,
) -> bool:
    """
    Chuyển file âm thanh sang WAV 44100Hz 16-bit stereo.
    - Với BGM (bgm_total_dur > 0):
      + Nếu bgm_loop_crossfade_sec > 0: nối mượt equal-power crossfade (qsin) đuôi BGM vào đầu BGM
        để TikTok lặp vòng liên tục không hạ tiếng về 0.
      + Ngược lại: phát từ đầu track (t=0, hoặc bgm_start_sec), fade-in ở đầu và fade-out mượt ở cuối theo số giây cấu hình.
    - Với SFX (is_sfx=True): áp bộ Equalizer + Compressor + cắt khoảng lặng thừa + loudnorm -16 LUFS
      để âm lượng SFX meme chuẩn hóa ngang bằng 1:1 với tiếng dub TTS (không quá bé cũng không chói gắt).
    """
    cmd = [FFMPEG_BIN, "-y"]
    af_parts: list[str] = []
    use_bgm_xfade = bool(bgm_total_dur and bgm_total_dur >= 1.8 and bgm_loop_crossfade_sec and bgm_loop_crossfade_sec > 0.05)

    if bgm_total_dur and bgm_total_dur > 0:
        src_info = probe_media_info(src_path)
        src_dur = float(src_info.get("duration") or 0.0)
        start_s = max(0.0, float(bgm_start_sec or 0.0))
        if src_dur > 0 and start_s >= src_dur - 1.0:
            start_s = 0.0
        xf = min(float(bgm_loop_crossfade_sec), max(0.30, bgm_total_dur * 0.14)) if use_bgm_xfade else 0.0
        need_dur = bgm_total_dur + xf
        avail_dur = max(0.0, src_dur - start_s) if src_dur > 0 else 0.0
        if avail_dur > 0 and need_dur > avail_dur - 0.1:
            cmd.extend(["-stream_loop", "-1", "-ss", f"{start_s:.3f}", "-i", str(src_path), "-t", f"{need_dur:.3f}", "-vn"])
        else:
            cmd.extend(["-ss", f"{start_s:.3f}", "-i", str(src_path), "-t", f"{need_dur:.3f}", "-vn"])

        if use_bgm_xfade and xf > 0.05:
            delay_ms = max(0, int(round((bgm_total_dur - xf) * 1000.0)))
            fc = (
                f"[0:a]aformat=sample_rates={SAMPLE_RATE}:channel_layouts=stereo,asplit=2[ab_src][ah_src];"
                f"[ab_src]atrim=start={xf:.4f}:end={bgm_total_dur + xf:.4f},asetpts=PTS-STARTPTS,"
                f"afade=t=out:st={bgm_total_dur - xf:.4f}:d={xf:.4f}:curve=qsin[ab];"
                f"[ah_src]atrim=start=0:end={xf:.4f},asetpts=PTS-STARTPTS,"
                f"afade=t=in:st=0:d={xf:.4f}:curve=qsin,adelay={delay_ms}:all=1[ah];"
                f"[ab][ah]amix=inputs=2:duration=first:normalize=0,atrim=duration={bgm_total_dur:.4f}[aout]"
            )
            cmd.extend(["-filter_complex", fc, "-map", "[aout]"])
        else:
            fade_in_d = max(0.0, float(bgm_fade_in_sec)) if bgm_fade_in_sec is not None else 0.8
            fade_out_d = max(0.0, float(bgm_fade_out_sec)) if bgm_fade_out_sec is not None else 2.0
            if fade_in_d + fade_out_d > bgm_total_dur and (fade_in_d + fade_out_d) > 0:
                ratio = bgm_total_dur / (fade_in_d + fade_out_d)
                fade_in_d *= ratio
                fade_out_d *= ratio

            bgm_fades: list[str] = []
            if fade_in_d > 0.01:
                bgm_fades.append(f"afade=t=in:st=0:d={fade_in_d:.3f}:curve=qsin")
            if fade_out_d > 0.01:
                fade_start = max(0.0, bgm_total_dur - fade_out_d)
                bgm_fades.append(f"afade=t=out:st={fade_start:.3f}:d={fade_out_d:.3f}:curve=qsin")
            if bgm_fades:
                af_parts.append(",".join(bgm_fades))
    else:
        cmd.extend(["-i", str(src_path), "-vn"])
        if max_dur and max_dur > 0:
            cmd.extend(["-t", f"{max_dur:.3f}"])
        if is_sfx:
            af_parts.append(
                "highpass=f=90,lowpass=f=12000,"
                "silenceremove=start_periods=1:start_duration=0.015:start_threshold=-46dB,"
                "areverse,silenceremove=start_periods=1:start_duration=0.03:start_threshold=-46dB,areverse,"
                "acompressor=threshold=-18dB:ratio=3:attack=5:release=60,"
                "loudnorm=I=-16:TP=-1.5:LRA=9"
            )
        if fade_out_sec > 0 and max_dur and max_dur > fade_out_sec + 0.15:
            fade_start = max(0.05, max_dur - fade_out_sec)
            af_parts.append(f"afade=t=out:st={fade_start:.3f}:d={fade_out_sec:.3f}")

    if af_parts:
        cmd.extend(["-af", ",".join(af_parts)])

    cmd.extend(
        [
            "-ar", str(SAMPLE_RATE),
            "-ac", str(NUM_CHANNELS),
            "-sample_fmt", "s16",
            "-c:a", "pcm_s16le",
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
    windows=(),
    fade_in_sec: float = 0.0,
    fade_out_sec: float = 0.0,
) -> None:
    """Trộn mẫu âm thanh WAV stereo 16-bit vào mảng PCM tổng."""
    if not wav_path.exists() or (volume <= 0 and not windows):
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
    total_frames = max(0, (end_idx - start_idx) // NUM_CHANNELS)

    def mix_const(f0: int, f1: int, gain: float) -> None:
        a = max(0, f0)
        b = min(total_frames, f1)
        if b <= a or gain <= 0.0:
            return
        for i in range(a * NUM_CHANNELS, b * NUM_CHANNELS):
            mixed = int(master[start_idx + i] + src[i] * gain)
            if mixed > 32767:
                mixed = 32767
            elif mixed < -32768:
                mixed = -32768
            master[start_idx + i] = mixed

    def mix_ramp(f0: int, f1: int, g0: float, g1: float) -> None:
        a = max(0, f0)
        b = min(total_frames, f1)
        n = b - a
        if n <= 0:
            return
        if abs(g1 - g0) < 1e-6:
            mix_const(a, b, g0)
            return
        delta = g1 - g0
        denom = float(max(1, n - 1))
        for k in range(n):
            # Đường cong cosine S-curve mượt (đạo hàm = 0 tại 2 đầu, không tạo tiếng lách tách)
            u = 0.5 - 0.5 * math.cos(math.pi * (k / denom))
            gain = g0 + delta * u
            if gain <= 0.0:
                continue
            base_i = (a + k) * NUM_CHANNELS
            for ch in range(NUM_CHANNELS):
                idx = base_i + ch
                mixed = int(master[start_idx + idx] + src[idx] * gain)
                if mixed > 32767:
                    mixed = 32767
                elif mixed < -32768:
                    mixed = -32768
                master[start_idx + idx] = mixed

    parsed_windows: list[tuple[float, float, float, float, float]] = []
    for w in windows:
        if isinstance(w, BgmDuckWindow):
            parsed_windows.append((w.start_sec, w.end_sec, w.volume, w.fade_in_sec, w.fade_out_sec))
        elif len(w) >= 5:
            parsed_windows.append((float(w[0]), float(w[1]), float(w[2]), float(w[3]), float(w[4])))
        else:
            parsed_windows.append((float(w[0]), float(w[1]), float(w[2]), 0.0, 0.0))
    parsed_windows.sort(key=lambda item: item[0])

    if not parsed_windows and (fade_in_sec > 0.0 or fade_out_sec > 0.0):
        fi_f = min(int(round(max(0.0, fade_in_sec) * SAMPLE_RATE)), int(total_frames * 0.35))
        fo_f = min(int(round(max(0.0, fade_out_sec) * SAMPLE_RATE)), int(total_frames * 0.35))
        if fi_f + fo_f > total_frames:
            fi_f = total_frames // 2
            fo_f = total_frames - fi_f
        hold_start = fi_f
        hold_end = total_frames - fo_f
        if fi_f > 0:
            mix_ramp(0, hold_start, 0.0, volume)
        if hold_end > hold_start:
            mix_const(hold_start, hold_end, volume)
        if fo_f > 0:
            mix_ramp(hold_end, total_frames, volume, 0.0)
        return

    cursor_f = 0
    for begin, end, gain, fade_in, fade_out in parsed_windows:
        first_f = max(cursor_f, int(round(begin * SAMPLE_RATE)))
        last_f = min(total_frames, int(round(end * SAMPLE_RATE)))
        if last_f <= first_f:
            continue
        mix_const(cursor_f, first_f, volume)
        win_frames = last_f - first_f
        fi_f = min(int(round(max(0.0, fade_in) * SAMPLE_RATE)), int(win_frames * 0.35))
        fo_f = min(int(round(max(0.0, fade_out) * SAMPLE_RATE)), int(win_frames * 0.35))
        if fi_f + fo_f > win_frames:
            fi_f = win_frames // 2
            fo_f = win_frames - fi_f
        hold_start = first_f + fi_f
        hold_end = last_f - fo_f
        if fi_f > 0:
            mix_ramp(first_f, hold_start, volume, gain)
        if hold_end > hold_start:
            mix_const(hold_start, hold_end, gain)
        if fo_f > 0:
            mix_ramp(hold_end, last_f, gain, volume)
        cursor_f = last_f
    mix_const(cursor_f, total_frames, volume)


def _pick_background_video(cfg: RenderConfig) -> Path:
    """Chọn video nền khung cảnh Việt Nam (saigon_street / hanoi_street / vn_nature / random)."""
    bg_q = (cfg.bg_file or "").strip()
    if bg_q and bg_q.lower() not in {"random", "auto"}:
        explicit = (BASE_DIR / bg_q).resolve()
        if explicit.exists() and explicit.is_file():
            return explicit
        norm_bg = _norm_ascii(bg_q)
        all_bg = (
            [p for p in sorted(BACKGROUNDS_DIR.rglob("*")) if p.is_file() and p.suffix.lower() in VIDEO_EXTS]
            if BACKGROUNDS_DIR.exists()
            else []
        )
        for p in all_bg:
            if p.name.lower() == bg_q.lower() or _norm_ascii(p.stem) == norm_bg:
                return p
        for p in all_bg:
            if norm_bg and norm_bg in _norm_ascii(p.stem):
                return p

    cat_key = (cfg.bg_category or "random").strip().lower()
    cats = [cat_key] if cat_key in BACKGROUND_CATEGORIES else list(BACKGROUND_CATEGORIES.keys())
    pool: list[Path] = []
    for cat in cats:
        cat_dir = BACKGROUNDS_DIR / cat
        if cat_dir.exists():
            pool.extend(
                p for p in sorted(cat_dir.iterdir()) if p.is_file() and p.suffix.lower() in VIDEO_EXTS
            )

    if not pool:
        for cat in BACKGROUND_CATEGORIES:
            cat_dir = BACKGROUNDS_DIR / cat
            if cat_dir.exists():
                pool.extend(
                    p for p in sorted(cat_dir.iterdir()) if p.is_file() and p.suffix.lower() in VIDEO_EXTS
                )

    if not pool:
        raise FileNotFoundError(
            "Kho video nền Việt Nam đang trống! Hãy thêm clip vào assets/backgrounds/{saigon_street,hanoi_street,vn_nature}."
        )

    return random.SystemRandom().choice(pool)


def _pick_bgm_track(cfg: RenderConfig, *, include_social: bool = True) -> Optional[Path]:
    """Chọn bản nhạc nền Việt Nam trong assets/bgm/ (hỗ trợ khớp tên có dấu/không dấu, hoặc chọn ngẫu nhiên ưu tiên remix Việt)."""
    if not cfg.bgm_enabled:
        return None
    bgm_q = (cfg.bgm_file or "").strip()
    if bgm_q.lower() in {"none", "off", "false", "mute", "0"}:
        return None
    tracks = bgm_paths(include_social=include_social)
    if not tracks:
        return None

    if bgm_q and bgm_q.lower() not in {"random", "auto"}:
        explicit = (BASE_DIR / bgm_q).resolve()
        if explicit in tracks:
            return explicit
        norm_q = _norm_ascii(bgm_q)
        if norm_q == "phan_bao_remix":
            norm_q = "wrong_time_remix"
        for p in tracks:
            if p.name.lower() == bgm_q.lower() or _norm_ascii(p.stem) == norm_q:
                return p
        for p in tracks:
            stem_norm = _norm_ascii(p.stem)
            if norm_q and (norm_q in stem_norm or stem_norm in norm_q):
                return p
        # Khớp theo các từ khóa ngắn (vd "zoanh", "rion", "truongnguyen", "em da biet", "chang trai")
        q_tokens = [tok for tok in norm_q.split("_") if len(tok) >= 3]
        if q_tokens:
            best_p: Optional[Path] = None
            best_hits = 0
            for p in tracks:
                st = _norm_ascii(p.stem)
                hits = sum(1 for tok in q_tokens if tok in st)
                if hits > best_hits:
                    best_hits = hits
                    best_p = p
            if best_p and best_hits >= 1:
                return best_p

    # Ưu tiên remix Việt và nhóm riêng của Threads/Reddit khi chọn ngẫu nhiên
    vn_tracks = [p for p in tracks if p.stem.lower() in PREFERRED_VN_BGM_STEMS or p.parent.name == "social"]
    pool = vn_tracks if vn_tracks else tracks
    return random.SystemRandom().choice(pool)


def _build_background_layer_filter(
    cfg: RenderConfig,
    total_duration: Optional[float] = None,
) -> list[str]:
    """
    Dựng lớp nền khung cảnh Việt Nam 9:16 SẮC NÉT, TUYỆT ĐỐI KHÔNG LÀM MỜ (zero blur):
    - Full khung hình dọc 1080x1920 bằng Lanczos scale + center crop.
    - Chỉ phủ tối nhẹ (mặc định bg_dim=0.24) để chữ trên thẻ sáng nổi bật dễ đọc.
    - Khi cfg.video_loop=True: crossfade mượt ~0.80s cuối nền video về đúng khung hình đầu (t=0)
      để khi TikTok/Reels phát lặp lại không bị giật/nhảy cảnh.
    """
    zoom = max(1.0, min(1.6, float(cfg.bg_zoom if cfg.bg_zoom is not None else 1.0)))
    dim_alpha = max(0.0, min(0.85, float(cfg.bg_dim if cfg.bg_dim is not None else 0.24)))
    dim_filter = f",drawbox=x=0:y=0:w=1080:h=1920:color=black@{dim_alpha:.2f}:t=fill" if dim_alpha > 0.01 else ""

    scaled_w = int(round(1080 * zoom / 2) * 2)
    scaled_h = int(round(1920 * zoom / 2) * 2)
    speed = max(0.8, min(2.0, float(cfg.bg_speed if cfg.bg_speed is not None else 1.0)))
    pts_part = f"setpts=PTS/{speed:.3f}," if abs(speed - 1.0) > 0.01 else ""

    base_chain = (
        f"[0:v]{pts_part}fps=30,"
        f"scale={scaled_w}:{scaled_h}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop=1080:1920,setsar=1{dim_filter}"
    )

    if cfg.video_loop != "off" and total_duration and total_duration >= 1.8:
        xf = min(0.80, max(0.35, total_duration * 0.14))
        xf_st = total_duration - xf
        xf_fade_d = max(0.10, xf - (1.0 / 30.0))
        return [
            f"{base_chain},split=2[bg_main_src][bg_head_src]",
            f"[bg_main_src]trim=start={xf:.4f}:end={total_duration + xf:.4f},setpts=PTS-STARTPTS[bg_body]",
            (
                f"[bg_head_src]trim=start=0:end={xf:.4f},setpts=PTS-STARTPTS,format=rgba,"
                f"fade=in:st=0:d={xf_fade_d:.4f}:alpha=1,setpts=PTS+{xf_st:.4f}/TB[bg_head]"
            ),
            (
                f"[bg_body][bg_head]overlay=x=0:y=0:eof_action=repeat:"
                f"enable='gte(t,{xf_st:.4f})*lt(t,{total_duration + 0.05:.4f})',format=yuv420p[bg_base]"
            ),
        ]

    return [f"{base_chain},format=yuv420p[bg_base]"]


def _attachments(card, cfg):
    items = card.media if card.media is not None else card.attached_images
    return [item for item in items if isinstance(item, AttachedVideo)
            or (cfg.show_post_images and card.show_images and item.enabled)]


def _media_id(item):
    return item.media_id if isinstance(item, AttachedVideo) else item.image_id


async def render_storyboard_video(
    project: StoryboardProject,
    progress_cb=None,
    exclude_sfx: Optional[set[str]] = None,
) -> Path:
    """Render toàn bộ storyboard thành video MP4 dọc 1080x1920 chuẩn animation xếp hàng thẻ & nhạc nền Việt."""
    cfg = project.render_config
    banned_sfx = (
        normalize_ban_tokens(exclude_sfx)
        if (exclude_sfx and not isinstance(exclude_sfx, set))
        else (exclude_sfx or set())
    )
    job_dir = JOBS_DIR / project.job_id
    render_tmp = job_dir / "render_tmp"
    render_tmp.mkdir(parents=True, exist_ok=True)
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)

    enabled_cards = [
        c for c in project.cards
        if c.enabled and not (cfg.skip_author_chain and c.role == "author_chain")
    ]
    if not enabled_cards:
        raise ValueError("Chưa có thẻ nội dung nào được bật để xuất video.")

    if progress_cb:
        progress_cb(10, f"Đang tạo giọng đọc ({format_speed_label(cfg.speech_sps)}) và dựng timeline...")

    # Pha 1: Sinh song song toàn bộ WAV giọng đọc TTS cho thẻ & ảnh preview có dub (giới hạn 3 luồng đồng thời)
    tts_results: dict[str, tuple[Path, float]] = {}
    att_tts_results: dict[tuple[str, str], tuple[Path, float]] = {}
    if cfg.voice_mode != "no_tts":
        sem = asyncio.Semaphore(3)

        async def _prep_tts(card_item) -> None:
            if card_item.voice_id == "no_tts":
                return
            card_sps = (
                float(card_item.voice_speed_sps)
                if card_item.voice_speed_sps is not None
                else float(cfg.speech_sps)
            )
            card_sps_tag = int(round(card_sps * 10))
            spoken_text = (card_item.clean_tts_text or card_item.raw_text).strip()
            text_hash = hashlib.md5(spoken_text.encode("utf-8")).hexdigest()[:6]
            tts_wav = job_dir / f"tts_{card_item.card_id}_{card_item.voice_id}_s{card_sps_tag}_{text_hash}.wav"
            cached_dur = get_wav_duration(tts_wav)
            if cached_dur > 0.1:
                tts_results[card_item.card_id] = (tts_wav, cached_dur)
                return
            async with sem:
                dur = await synthesize_voice_wav(
                    spoken_text,
                    card_item.voice_id,
                    tts_wav,
                    emotion=card_item.emotion or (card_item.meme.emotion if card_item.meme else "laugh"),
                    target_sps=card_sps,
                    exclude_sfx=banned_sfx,
                )
            tts_results[card_item.card_id] = (tts_wav, dur)

        async def _prep_att_tts(card_item, att_item) -> None:
            att_spoken = (att_item.tts_text or "").strip()
            if not att_spoken:
                return
            att_vid = (att_item.voice_id or card_item.voice_id or "nam_hong_bien").strip()
            if att_vid == "no_tts":
                return
            att_sps = (
                float(att_item.voice_speed_sps)
                if att_item.voice_speed_sps is not None
                else (
                    float(card_item.voice_speed_sps)
                    if card_item.voice_speed_sps is not None
                    else float(cfg.speech_sps)
                )
            )
            att_sps_tag = int(round(att_sps * 10))
            text_hash = hashlib.md5(att_spoken.encode("utf-8")).hexdigest()[:6]
            att_wav = job_dir / f"tts_{card_item.card_id}_{_media_id(att_item)}_{att_vid}_s{att_sps_tag}_{text_hash}.wav"
            cached_dur = get_wav_duration(att_wav)
            if cached_dur > 0.1:
                att_tts_results[(card_item.card_id, _media_id(att_item))] = (att_wav, cached_dur)
                return
            async with sem:
                dur = await synthesize_voice_wav(
                    att_spoken,
                    att_vid,
                    att_wav,
                    emotion=card_item.emotion or (card_item.meme.emotion if card_item.meme else "laugh"),
                    target_sps=att_sps,
                    exclude_sfx=banned_sfx,
                )
            att_tts_results[(card_item.card_id, _media_id(att_item))] = (att_wav, dur)

        tts_tasks = [_prep_tts(c) for c in enabled_cards]
        for c in enabled_cards:
            for att_item in _attachments(c, cfg):
                if (att_item.tts_text or "").strip():
                    tts_tasks.append(_prep_att_tts(c, att_item))
        await asyncio.gather(*tts_tasks)

    timeline_audio_events: list[tuple[Any, ...]] = []
    card_stack_entries: list[tuple[Path, float, float]] = []
    card_sub_specs: list[dict[str, Any]] = []
    att_pop_entries: list[tuple[Path, float, float]] = []
    cut_overlays: list[OverlayEvent] = []
    video_entries = []
    bgm_windows: list[BgmDuckWindow] = []
    last_visual_kind: str = "card"
    sfx_wav_cache: dict[str, Path] = {}

    def get_standard_sfx(src_sfx: Optional[Path]) -> Optional[Path]:
        if not src_sfx or not src_sfx.exists():
            return None
        key = str(src_sfx.resolve())
        if key in sfx_wav_cache:
            return sfx_wav_cache[key]
        out_w = render_tmp / f"sfx_{len(sfx_wav_cache):02d}.wav"
        if _extract_standard_wav(src_sfx, out_w, max_dur=1.70, fade_out_sec=0.10, is_sfx=True):
            sfx_wav_cache[key] = out_w
            return out_w
        return None

    use_card_loop_start = (
        (cfg.transition or "card_stack") == "card_stack"
        and cfg.video_loop in {"clean", "infinite"}
        and len(enabled_cards) >= 2
    )
    cursor_t = 0.0 if use_card_loop_start else 0.14
    prev_sfx_file: Optional[Path] = None

    def schedule_inline_sfx_cues(
        wav_path: Optional[Path],
        tts_start: float,
        default_vol: float,
        emotion: str,
    ) -> float:
        """Lập lịch phát các SFX chèn inline ([sfx: ...]) theo đúng mốc thời gian trong đoạn dub."""
        nonlocal prev_sfx_file
        max_end_t = tts_start
        for cue in load_sfx_cues(wav_path):
            cue_name = str(cue.get("sfx") or "").strip()
            if not cue_name:
                continue
            cue_vol = float(cue["volume"]) if cue.get("volume") is not None else float(default_vol)
            if cue_vol <= 0.0:
                continue
            sfx_file = resolve_sfx_path(
                cue_name,
                emotion=emotion,
                prev_sfx=prev_sfx_file,
                exclude_sfx=banned_sfx,
                allow_default_fallback=False,
            )
            if not sfx_file:
                continue
            prev_sfx_file = sfx_file
            std_inline = get_standard_sfx(sfx_file)
            if not std_inline:
                continue
            inline_dur = min(1.65, get_wav_duration(std_inline))
            if inline_dur <= 0.05:
                continue
            cue_start = tts_start + max(0.0, float(cue.get("offset") or 0.0))
            timeline_audio_events.append((std_inline, cue_start, cue_vol, inline_dur))
            max_end_t = max(max_end_t, cue_start + inline_dur)
        return max_end_t

    for idx, card in enumerate(enabled_cards):
        if progress_cb:
            progress_cb(
                15 + int(25 * idx / len(enabled_cards)),
                f"Đang sắp xếp timeline thẻ {idx + 1}/{len(enabled_cards)}...",
            )

        tts_dur = 0.0
        tts_wav_used: Optional[Path] = None
        tts_offset = 0.12 if idx > 0 else 0.08
        if cfg.voice_mode != "no_tts" and card.voice_id != "no_tts" and card.card_id in tts_results:
            tts_wav, tts_dur = tts_results[card.card_id]
            if tts_dur > 0.1:
                timeline_audio_events.append((tts_wav, cursor_t + tts_offset, cfg.tts_volume, None))
                card.audio_path = str(tts_wav)
                card.audio_duration = round(tts_dur, 2)
                tts_wav_used = tts_wav

        if tts_dur <= 0.1:
            word_count = len((card.clean_tts_text or card.raw_text).split())
            tts_dur = max(1.6, min(6.0, word_count * 0.18))

        if cfg.subtitle_enabled and card.show_subtitle:
            sub_txt = strip_pause_markers(card.subtitle_text or card.clean_tts_text or card.raw_text or "")
            if sub_txt:
                card_sub_specs.append({
                    "subtitle_text": sub_txt,
                    "spoken_text": strip_pause_markers(card.clean_tts_text or card.raw_text or ""),
                    "tts_start": cursor_t + tts_offset,
                    "tts_dur": tts_dur,
                    "tts_wav": tts_wav_used,
                    "active_color": card.subtitle_active_color,
                })

        # Giải mã SFX biểu cảm cho thẻ (chỉ dùng SFX, không ảnh/video meme)
        emo = card.emotion or (card.meme.emotion if card.meme else "laugh")
        sfx_query = (card.sfx if card.sfx is not None else card.transition_sfx or "").strip()
        chosen_sfx: Optional[Path] = None
        if sfx_query:
            chosen_sfx = resolve_sfx_path(
                sfx_query,
                emotion=emo,
                prev_sfx=prev_sfx_file,
                exclude_sfx=banned_sfx,
                allow_default_fallback=False,
            )
        elif card.meme and card.meme.selected_sfx_path:
            cand = BASE_DIR / card.meme.selected_sfx_path
            if cand.exists() and not is_asset_excluded(cand, banned_sfx):
                chosen_sfx = cand

        if chosen_sfx:
            prev_sfx_file = chosen_sfx

        card_sfx_vol = float(card.sfx_volume) if card.sfx_volume is not None else float(cfg.sfx_volume)
        std_sfx = get_standard_sfx(chosen_sfx)
        actual_sfx_name = chosen_sfx.name if (chosen_sfx and std_sfx and card_sfx_vol > 0) else None
        card.rendered_sfx_name = actual_sfx_name
        if card.meme:
            card.meme.selected_sfx_name = actual_sfx_name

        sfx_dur = get_wav_duration(std_sfx) if std_sfx else 0.0
        play_sfx_dur = min(1.65, sfx_dur) if (std_sfx and card_sfx_vol > 0 and sfx_dur > 0.05) else 0.0
        pause_gap = max(0.06, float(card.pause_after)) if card.pause_after is not None else (0.14 if play_sfx_dur > 0 else 0.20)

        # Đặt SFX chạy nối tiếp ngay sau khi TTS (và mọi SFX inline trong dub) kết thúc,
        # và giữ thẻ chờ SFX DỨT HẲN trước khi chuyển sang comment sau -> KHÔNG chồng tiếng!
        inline_sfx_end_t = schedule_inline_sfx_cues(
            tts_wav_used,
            cursor_t + tts_offset,
            card_sfx_vol,
            emo,
        )
        tts_end_t = max(cursor_t + tts_offset + tts_dur, inline_sfx_end_t)
        if play_sfx_dur > 0 and std_sfx:
            sfx_start = tts_end_t + 0.03
            timeline_audio_events.append((std_sfx, sfx_start, card_sfx_vol, play_sfx_dur))
            raw_card_dur = (sfx_start - cursor_t) + play_sfx_dur + pause_gap
        else:
            raw_card_dur = (tts_end_t - cursor_t) + pause_gap

        if card.min_duration is not None and float(card.min_duration) > raw_card_dur:
            raw_card_dur = float(card.min_duration)
        card_end = cursor_t + raw_card_dur
        card.start_sec = round(cursor_t, 2)
        card.end_sec = round(card_end, 2)

        card_img = Path(card.image_path)
        if not card_img.is_absolute():
            card_img = BASE_DIR / card_img
        if card_img.exists():
            card_stack_entries.append((card_img, cursor_t, card_end))
            last_visual_kind = "card"
            bottom_limit = (cfg.subtitle_y - 105) if cfg.subtitle_enabled else 1660
            avail_cut_h = max(320, bottom_limit - 184)
            fitted_h = min(card.image_height, avail_cut_h)
            safe_y = max(184, min(cfg.card_y_offset, bottom_limit - fitted_h))
            cut_overlays.append(
                OverlayEvent(
                    kind="card_image",
                    file_path=card_img,
                    start_t=cursor_t,
                    end_t=card_end,
                    y_expr=str(safe_y),
                )
            )

        cursor_t = card_end

        for att in _attachments(card, cfg):
            is_video = isinstance(att, AttachedVideo)
            att_start = cursor_t + 0.04
            if is_video:
                att_file, clip_audio, period = await asyncio.to_thread(prepare_clip, att, render_tmp)
                att_dur = att.duration
            else:
                att_file = BASE_DIR / att.image_path
                if not att_file.is_file():
                    continue
                sc_mode = att.screentime or card.image_screentime or "normal"
                default_att_dur = cfg.post_image_long_duration if sc_mode == "long" else cfg.post_image_duration
                att_dur = next((float(d) for d in (att.duration, card.image_duration)
                                if d is not None and d >= 0.4), float(default_att_dur))
            att_tts_entry = att_tts_results.get((card.card_id, _media_id(att)))
            if att_tts_entry:
                att_tts_wav, att_tts_dur = att_tts_entry
                if att_tts_dur > 0.1:
                    att_tts_offset = 0.08
                    att_inline_end = schedule_inline_sfx_cues(
                        att_tts_wav,
                        att_start + att_tts_offset,
                        card_sfx_vol,
                        emo,
                    )
                    # Giữ media đủ lâu để giọng dub & mọi SFX inline chạy trọn vẹn, không bị cắt hay chồng sang thẻ sau
                    att_dur = max(
                        att_dur,
                        att_tts_offset + att_tts_dur + 0.16,
                        (att_inline_end - att_start) + 0.12,
                    )
                    timeline_audio_events.append(
                        (att_tts_wav, att_start + att_tts_offset, cfg.tts_volume, None)
                    )
                    if cfg.subtitle_enabled and card.show_subtitle:
                        att_sub_txt = strip_pause_markers(att.subtitle_text or att.tts_text or "")
                        if att_sub_txt:
                            card_sub_specs.append({
                                "subtitle_text": att_sub_txt,
                                "spoken_text": strip_pause_markers(att.tts_text or ""),
                                "tts_start": att_start + att_tts_offset,
                                "tts_dur": att_tts_dur,
                                "tts_wav": att_tts_wav,
                                "active_color": card.subtitle_active_color,
                            })

            att.duration = round(att_dur, 4)
            att_end = att_start + att_dur
            att_mode = (att.sfx if att.sfx is not None else (cfg.post_image_sfx or "none")).strip()
            if att_mode and att_mode.lower() not in {"none", "off", "mute"}:
                att_sfx_file = _resolve_manual_sfx(att_mode, prev_sfx=prev_sfx_file, exclude_sfx=banned_sfx)
                if att_sfx_file:
                    prev_sfx_file = att_sfx_file
                    att_sfx = get_standard_sfx(att_sfx_file)
                    if att_sfx and cfg.sfx_volume > 0:
                        att_sfx_cap = min(0.95, max(0.20, att_dur - 0.05))
                        timeline_audio_events.append((att_sfx, att_start, cfg.sfx_volume, att_sfx_cap))
            if is_video:
                att.start_sec = round(att_start, 3)
                att.end_sec = round(att_end, 3)
                video_entries.append((att_file, att_start, att_end, att))
                last_visual_kind = "video"
                if clip_audio:
                    offset = 0.0
                    while offset < att_dur:
                        chunk_d = min(period, att_dur - offset)
                        is_first_chunk = offset <= 1e-4
                        is_last_chunk = (not att.loop) or (offset + period >= att_dur - 1e-4)
                        fi = min(0.07 if is_first_chunk else 0.02, chunk_d * 0.25)
                        fo = min(0.20 if is_last_chunk else 0.02, chunk_d * 0.30)
                        timeline_audio_events.append((clip_audio, att_start + offset,
                                                      att.original_volume, chunk_d, fi, fo))
                        if not att.loop:
                            break
                        offset += period
                if att.bgm_volume is not None:
                    _append_or_merge_bgm_window(
                        bgm_windows,
                        BgmDuckWindow(
                            start_sec=att_start,
                            end_sec=att_end,
                            volume=float(att.bgm_volume),
                            fade_in_sec=VIDEO_DUCK_FADE_IN_SEC,
                            fade_out_sec=VIDEO_DUCK_FADE_OUT_SEC,
                            kind="video",
                        ),
                    )
            else:
                att_pop_entries.append((att_file, att_start, att_end))
                cut_overlays.append(OverlayEvent("post_image", att_file, att_start, att_end, "(H-h)/2-60"))
                last_visual_kind = "image"
                eff_img_bgm = att.bgm_volume if att.bgm_volume is not None else card.image_bgm_volume
                if eff_img_bgm is not None:
                    _append_or_merge_bgm_window(
                        bgm_windows,
                        BgmDuckWindow(
                            start_sec=att_start,
                            end_sec=att_end,
                            volume=float(eff_img_bgm),
                            fade_in_sec=IMAGE_DUCK_FADE_IN_SEC,
                            fade_out_sec=IMAGE_DUCK_FADE_OUT_SEC,
                            kind="image",
                        ),
                    )
            cursor_t = att_end + 0.04

    tail_pad = 0.68 if (use_card_loop_start and last_visual_kind == "card") else 0.85
    total_duration = round(cursor_t + tail_pad, 2)

    # Guardrail ducking ảnh preview: bỏ qua nhẹ nhàng (không báo lỗi) nếu tổng khoảng ducking < 2.0s
    effective_bgm_windows: list[BgmDuckWindow] = []
    skipped_short_ducks: list[dict[str, Any]] = []
    for win in bgm_windows:
        win_dur = win.end_sec - win.start_sec
        if win.kind == "image" and win_dur < MIN_IMAGE_DUCK_DURATION_SEC:
            skipped_short_ducks.append({
                "start_sec": round(win.start_sec, 3),
                "end_sec": round(win.end_sec, 3),
                "duration_sec": round(win_dur, 3),
                "requested_volume": win.volume,
                "min_required_sec": MIN_IMAGE_DUCK_DURATION_SEC,
            })
            continue
        effective_bgm_windows.append(win)
    project.skipped_short_bgm_ducks = skipped_short_ducks

    if progress_cb:
        progress_cb(48, "Đang trộn giọng đọc, SFX biểu cảm & Nhạc nền Việt...")

    # Pha 2: Trộn âm thanh (Nhạc nền + tự xử lý audio loop khi bật video_loop, Giọng TTS, SFX)
    total_samples = int(round(total_duration * SAMPLE_RATE)) * NUM_CHANNELS
    master_buf = array.array("h", [0]) * total_samples

    bgm_track = _pick_bgm_track(cfg)
    if bgm_track and (cfg.bgm_volume > 0.005 or effective_bgm_windows):
        bgm_wav = render_tmp / "bgm_master.wav"
        loop_on = cfg.video_loop != "off"
        bgm_xf_sec = LOOP_BGM_CROSSFADE_SEC if (loop_on and cfg.video_loop_audio == "crossfade") else 0.0
        eff_fade_in = cfg.bgm_fade_in_sec
        eff_fade_out = cfg.bgm_fade_out_sec
        if loop_on and cfg.video_loop_audio == "dip":
            # Nếu vẫn ở mặc định gốc 0.8/2.0, tự rút gọn thành dip ngắn 0.35s/0.65s chống đá beat remix
            if abs(eff_fade_in - 0.8) < 1e-6 and abs(eff_fade_out - 2.0) < 1e-6:
                eff_fade_in = LOOP_BGM_DIP_IN_SEC
                eff_fade_out = LOOP_BGM_DIP_OUT_SEC
        if _extract_standard_wav(
            bgm_track,
            bgm_wav,
            bgm_total_dur=total_duration,
            bgm_start_sec=cfg.bgm_start_sec,
            bgm_fade_in_sec=eff_fade_in,
            bgm_fade_out_sec=eff_fade_out,
            bgm_loop_crossfade_sec=bgm_xf_sec,
        ):
            _mix_wav_into_buffer(
                master_buf,
                bgm_wav,
                0.0,
                volume=cfg.bgm_volume,
                max_dur=total_duration,
                windows=effective_bgm_windows,
            )

    for ev in timeline_audio_events:
        wav_p, start_s, vol, max_d = ev[0], ev[1], ev[2], ev[3]
        fi = float(ev[4]) if len(ev) > 4 else 0.0
        fo = float(ev[5]) if len(ev) > 5 else 0.0
        _mix_wav_into_buffer(master_buf, wav_p, start_s, volume=vol, max_dur=max_d, fade_in_sec=fi, fade_out_sec=fo)

    master_wav_path = render_tmp / "master_audio.wav"
    with wave.open(str(master_wav_path), "wb") as wf:
        wf.setnchannels(NUM_CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(master_buf.tobytes())

    # Chọn video nền trước để phân tích chính xác màu vùng đặt phụ đề (dải dưới) của đoạn video thật
    bg_path = _pick_background_video(cfg)
    bg_info = probe_media_info(bg_path)
    bg_src_dur = float(bg_info.get("duration") or 0.0)
    bg_extra_loop = 0.85 if cfg.video_loop != "off" else 0.0
    bg_needed_src = (total_duration + bg_extra_loop) * max(0.8, float(cfg.bg_speed or 1.0))
    bg_start_offset = 0.0
    if bg_src_dur > bg_needed_src + 0.5:
        max_offset = max(0.0, bg_src_dur - bg_needed_src - 0.5)
        bg_start_offset = random.uniform(0.0, max_offset)

    # Pha 3: Sinh các đoạn animation xếp hàng thẻ (card_stack) bằng spring physics
    use_stack = (cfg.transition or "card_stack") == "card_stack"
    stack_segments: list[StackClipSegment] = []
    max_card_bottom_y = (cfg.subtitle_y - 105) if (cfg.subtitle_enabled and card_sub_specs) else None
    if use_stack:
        if progress_cb:
            progress_cb(55, "Đang dựng animation xếp hàng thẻ (card_stack spring)...")
        stack_segments = await asyncio.to_thread(
            build_card_stack_segments,
            card_stack_entries,
            render_tmp,
            cfg.card_y_offset,
            cfg.transition_duration,
            max_card_bottom_y,
            last_visual_kind == "card",
            total_duration,
            cfg.video_loop if (use_card_loop_start and last_visual_kind == "card") else "off",
        )
        if att_pop_entries:
            att_segs = await asyncio.to_thread(
                build_attachment_pop_segments,
                att_pop_entries,
                render_tmp,
                last_visual_kind == "image",
                total_duration,
            )
            stack_segments.extend(att_segs)

    # Pha 3B: Phân tích màu vùng nền phụ đề -> chọn cặp màu tương phản cao -> dựng subtitle 1 hàng nhảy bounce
    subtitle_segments: list[SubtitleClipSegment] = []
    if cfg.subtitle_enabled and card_sub_specs:
        if progress_cb:
            progress_cb(64, "Đang nhận diện màu nền & dựng phụ đề 1 hàng nhảy bounce theo tiếng dub...")
        sub_palette = await asyncio.to_thread(
            analyze_background_and_pick_palette,
            bg_path,
            cfg.bg_dim,
            cfg.bg_zoom,
            cfg.subtitle_y,
            bg_start_offset,
            bg_src_dur,
            total_duration,
            cfg.subtitle_palette,
            cfg.subtitle_base_color,
            cfg.subtitle_active_color,
            cfg.subtitle_stroke_color,
        )
        project.subtitle_palette_report = sub_palette.to_manifest_dict()
        subtitle_segments = await asyncio.to_thread(
            build_card_subtitle_segments,
            card_sub_specs,
            sub_palette,
            render_tmp,
            cfg.subtitle_font_size,
            cfg.subtitle_y,
            cfg.subtitle_max_words,
            cfg.subtitle_bounce_scale,
        )

    if progress_cb:
        progress_cb(72, "Đang ghép nền Việt Nam sắc nét -> phủ tối nhẹ -> animation thẻ bài & phụ đề động...")

    # Pha 4: Dựng video MP4 1080x1920 30fps
    ffmpeg_inputs: list[str] = []
    if bg_src_dur <= bg_needed_src + 0.5:
        ffmpeg_inputs.extend(["-stream_loop", "-1", "-i", str(bg_path)])
    else:
        ffmpeg_inputs.extend(["-ss", f"{bg_start_offset:.2f}", "-i", str(bg_path)])

    # Input 1 luôn là master_audio.wav
    ffmpeg_inputs.extend(["-i", str(master_wav_path)])

    filter_parts: list[str] = _build_background_layer_filter(cfg, total_duration=total_duration)
    cur_label = "bg_base"
    next_input_idx = 2

    if use_stack and stack_segments:
        for idx, seg in enumerate(stack_segments):
            ffmpeg_inputs.extend(["-i", str(seg.file_path)])
            in_idx = next_input_idx
            next_input_idx += 1
            out_label = f"stage_{idx}"

            if seg.is_animated_video:
                prep_label = f"seg_prep_{idx}"
                filter_parts.append(
                    f"[{in_idx}:v]format=rgba,setpts=PTS-STARTPTS+{seg.start_t:.3f}/TB[{prep_label}]"
                )
                # Dùng eof_action=repeat để giữ nguyên frame cuối của clip anim cho tới đúng mốc lt(t, end_t)
                # bàn giao sang hold.png (tránh chớp mất ảnh 1 frame khi start_t không khớp bội số 1/30s).
                filter_parts.append(
                    f"[{cur_label}][{prep_label}]overlay=x=0:y={seg.y_pos}:"
                    f"eof_action=repeat:enable='gte(t,{seg.start_t:.3f})*lt(t,{seg.end_t:.3f})'[{out_label}]"
                )
            else:
                filter_parts.append(
                    f"[{cur_label}][{in_idx}:v]overlay=x=0:y={seg.y_pos}:"
                    f"enable='gte(t,{seg.start_t:.3f})*lt(t,{seg.end_t:.3f})'[{out_label}]"
                )
            cur_label = out_label
    else:
        for idx, ov in enumerate(cut_overlays):
            ffmpeg_inputs.extend(["-i", str(ov.file_path)])
            in_idx = next_input_idx
            next_input_idx += 1
            out_label = f"stage_{idx}"

            if ov.kind == "post_image":
                prep_label = f"ov_prep_{idx}"
                filter_parts.append(
                    f"[{in_idx}:v]scale='min(944,iw)':-2:force_original_aspect_ratio=decrease[{prep_label}]"
                )
                filter_parts.append(
                    f"[{cur_label}][{prep_label}]overlay=x=(W-w)/2:y={ov.y_expr}:"
                    f"enable='between(t,{ov.start_t:.3f},{ov.end_t:.3f})'[{out_label}]"
                )
            else:
                card_max_h = max(320, ((cfg.subtitle_y - 105) if (cfg.subtitle_enabled and card_sub_specs) else 1660) - 184)
                prep_label = f"ov_card_prep_{idx}"
                filter_parts.append(
                    f"[{in_idx}:v]scale='min(1024,iw)':'min({card_max_h},ih)':force_original_aspect_ratio=decrease[{prep_label}]"
                )
                filter_parts.append(
                    f"[{cur_label}][{prep_label}]overlay=x=(W-w)/2:y={ov.y_expr}:"
                    f"enable='between(t,{ov.start_t:.3f},{ov.end_t:.3f})'[{out_label}]"
                )
            cur_label = out_label

    # Clips sit above the background and below subtitles in both card transition modes.
    for idx, (file, start, end, att) in enumerate(video_entries):
        if att.loop:
            ffmpeg_inputs.extend(["-stream_loop", "-1"])
        ffmpeg_inputs.extend(["-i", str(file)])
        length = end - start
        prep = f"[{next_input_idx}:v]setpts=PTS-STARTPTS"
        if not att.loop:
            prep += f",tpad=stop_mode=clone:stop_duration={length:.6f}"
        prep += f",trim=duration={length:.6f},format=rgba"
        next_input_idx += 1
        # Keep an actual full-screen cover edge-to-edge. Smaller covers are cards.
        y = "(H-h)/2"
        is_card_video = att.fit != "cover" or att.scale < 1
        if is_card_video:
            size = await asyncio.to_thread(probe, file)
            mask, frame = await asyncio.to_thread(video_frame_files, render_tmp, size["width"], size["height"])
            ffmpeg_inputs.extend(["-i", str(mask), "-i", str(frame)])
            filter_parts.append(
                prep + f"[face{idx}];[face{idx}][{next_input_idx}:v]alphamerge,"
                f"pad=iw+{2*PAD}:ih+{2*PAD}:{PAD}:{PAD}:color=black@0[padded{idx}]"
            )
            prep = f"[padded{idx}][{next_input_idx+1}:v]overlay=format=rgb"
            next_input_idx += 2
            if att.fit != "cover":
                center = STACK_CANVAS_Y + STACK_CANVAS_H // 2 if use_stack else 900
                box_height = size["height"] + 2 * PAD
                if box_height <= 1920:
                    y = str(max(0, min(1920 - box_height, center - box_height // 2)))

        smooth_video_trans = (att.transition == "fade") or (att.transition == "auto" and use_stack)
        y_overlay = y
        if smooth_video_trans and length >= 0.20:
            # Motion vào/ra dứt khoát đồng bộ 100% với ảnh preview: gọn 0.20s, trượt dọc rất nhẹ (+18px / -14px)
            fade_in = min(0.20, length * 0.22)
            fade_out = min(0.20, length * 0.25)
            fade_out_st = max(0.0, length - fade_out)
            fade_out_dur = max(0.06, fade_out - (1.0 / 30.0))
            prep += f",fade=in:st=0:d={fade_in:.4f}:alpha=1,fade=out:st={fade_out_st:.4f}:d={fade_out_dur:.4f}:alpha=1"
            if is_card_video:
                in_end = start + fade_in
                out_start = end - fade_out
                y_overlay = (
                    f"({y})"
                    f"+if(lt(t,{in_end:.4f}),18*pow(1-max(0,(t-{start:.4f})/{fade_in:.4f}),4),0)"
                    f"-if(gt(t,{out_start:.4f}),14*pow(min(1,(t-{out_start:.4f})/{fade_out:.4f}),3),0)"
                )
        filter_parts.append(prep + f",setpts=PTS+{start:.6f}/TB[clip{idx}]")
        filter_parts.append(
            f"[{cur_label}][clip{idx}]overlay=x=(W-w)/2:y='{y_overlay}':eval=frame:eof_action=repeat:"
            f"enable='gte(t,{start:.6f})*lt(t,{end:.6f})'[withclip{idx}]")
        cur_label = f"withclip{idx}"

    # Lớp trên cùng: Phụ đề động 1 hàng nhảy bounce & đổi màu theo từng từ tiếng dub
    for s_idx, sub_seg in enumerate(subtitle_segments):
        ffmpeg_inputs.extend(["-i", str(sub_seg.file_path)])
        in_idx = next_input_idx
        next_input_idx += 1
        prep_label = f"sub_prep_{s_idx}"
        out_label = f"sub_stage_{s_idx}"
        filter_parts.append(
            f"[{in_idx}:v]format=rgba,setpts=PTS-STARTPTS+{sub_seg.start_t:.3f}/TB[{prep_label}]"
        )
        filter_parts.append(
            f"[{cur_label}][{prep_label}]overlay=x=0:y={sub_seg.y_pos}:"
            f"eof_action=pass:enable='between(t,{sub_seg.start_t:.3f},{sub_seg.end_t:.3f})'[{out_label}]"
        )
        cur_label = out_label

    filter_complex = ";".join(filter_parts)
    out_filename = f"su_studio_{project.job_id}_{uuid.uuid4().hex[:5]}.mp4"
    output_mp4 = OUTPUTS_DIR / out_filename

    base_cmd = [FFMPEG_BIN, "-y", *ffmpeg_inputs, "-filter_complex", filter_complex]
    tail_common = [
        "-map", f"[{cur_label}]",
        "-map", "1:a",
        "-c:a", "aac",
        "-b:a", "192k",
        "-movflags", "+faststart",
        "-t", f"{total_duration:.2f}",
        str(output_mp4),
    ]

    hw_cmd = [
        *base_cmd,
        "-c:v", "h264_videotoolbox",
        "-b:v", "8M",
        "-pix_fmt", "yuv420p",
        *tail_common,
    ]
    res = subprocess.run(hw_cmd, capture_output=True, text=True, timeout=360)
    if res.returncode != 0 or not output_mp4.exists():
        sw_cmd = [
            *base_cmd,
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "20",
            "-pix_fmt", "yuv420p",
            *tail_common,
        ]
        res2 = subprocess.run(sw_cmd, capture_output=True, text=True, timeout=360)
        if res2.returncode != 0 or not output_mp4.exists():
            raise RuntimeError(f"FFmpeg render thất bại: {(res2.stderr or res.stderr)[-500:]}")

    project.output_video_path = str(output_mp4)
    project.output_video_url = to_media_url(output_mp4)

    if progress_cb:
        progress_cb(100, "Xuất video MP4 hoàn tất!")

    return output_mp4
