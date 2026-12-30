"""Engine tạo phụ đề động 1 hàng (single-line kinetic bounce subtitle) đồng bộ tiếng dub TTS
và thuật toán tự động nhận diện màu nền (WCAG luminance + dominant hue) để chọn cặp màu chữ nổi bật nhất."""

from __future__ import annotations

import array
from dataclasses import dataclass
import math
from pathlib import Path
import re
import subprocess
from typing import Any, Optional
import wave

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .config import FFMPEG_BIN, FONTS_DIR
from .tts_engine import load_word_timings, strip_pause_markers

FPS = 30
FRAME_W = 1080
STRIP_H = 240  # Chiều cao dải RGBA cho 1 hàng subtitle to (đủ chỗ cho chữ 84px + bounce + bóng đổ)


@dataclass
class SubtitlePalette:
    """Bộ màu tương phản cao cho phụ đề 1 hàng (chữ thường + chữ đang đọc nhảy bounce + viền + bóng)."""

    name: str
    base_hex: str
    active_hex: str
    stroke_hex: str
    shadow_hex: str
    glow_hex: str
    is_light_bg_mode: bool = False
    stroke_width: int = 7
    bg_luminance: float = 0.0
    bg_hue: float = 0.0
    bg_saturation: float = 0.0
    bg_luma_std: float = 0.0
    bg_dominant_hex: str = "#18181B"
    contrast_base: float = 0.0
    contrast_active: float = 0.0
    reason: str = ""

    def to_manifest_dict(self) -> dict[str, Any]:
        return {
            "palette_name": self.name,
            "base_color": self.base_hex,
            "active_color": self.active_hex,
            "stroke_color": self.stroke_hex,
            "is_light_bg_mode": self.is_light_bg_mode,
            "stroke_width": self.stroke_width,
            "bg_dominant_hex": self.bg_dominant_hex,
            "bg_luminance": round(self.bg_luminance, 3),
            "bg_hue": round(self.bg_hue, 1),
            "bg_saturation": round(self.bg_saturation, 3),
            "bg_luma_std": round(self.bg_luma_std, 3),
            "contrast_base": round(self.contrast_base, 2),
            "contrast_active": round(self.contrast_active, 2),
            "reason": self.reason,
        }


@dataclass
class TimedWord:
    """Một từ tiếng Việt kèm mốc thời gian bắt đầu/kết thúc (tính từ đầu giọng đọc thẻ)."""

    text: str
    start: float
    end: float


@dataclass
class SubtitleChunk:
    """Một dòng phụ đề 1 hàng duy nhất (2–4 từ) vừa khít chiều rộng an toàn 9:16."""

    words: list[TimedWord]
    start: float
    end: float


@dataclass
class SubtitleClipSegment:
    """Đoạn video RGBA 1080x240 cho phụ đề 1 thẻ, sẵn sàng overlay vào FFmpeg."""

    file_path: Path
    start_t: float
    end_t: float
    y_pos: int


# Bộ bảng màu phụ đề TikTok/Reels độ tương phản cao cho từng sắc thái nền Việt Nam
SUBTITLE_PALETTES: dict[str, dict[str, Any]] = {
    "neon_yellow_dark": {
        "base_hex": "#FFFFFF",
        "active_hex": "#FFE600",
        "stroke_hex": "#0B0D14",
        "shadow_hex": "#000000",
        "glow_hex": "#FFE600",
        "is_light_bg_mode": False,
        "desc": "Trắng + Vàng Neon (nổi bật trên nền tối/lạnh/đêm)",
    },
    "electric_cyan_warm": {
        "base_hex": "#FFFFFF",
        "active_hex": "#00F0FF",
        "stroke_hex": "#07131A",
        "shadow_hex": "#000000",
        "glow_hex": "#00F0FF",
        "is_light_bg_mode": False,
        "desc": "Trắng + Xanh Cyan Điện (bổ túc cực gắt trên phố đèn vàng/hoàng hôn)",
    },
    "coral_punch_nature": {
        "base_hex": "#FFFFFF",
        "active_hex": "#FF4D79",
        "stroke_hex": "#16070D",
        "shadow_hex": "#000000",
        "glow_hex": "#FF4D79",
        "is_light_bg_mode": False,
        "desc": "Trắng + Hồng San Hô (bổ túc rực rỡ trên nền xanh cây/thiên nhiên/sông nước)",
    },
    "lime_pop_warm": {
        "base_hex": "#FFFFFF",
        "active_hex": "#B8FF00",
        "stroke_hex": "#091406",
        "shadow_hex": "#000000",
        "glow_hex": "#B8FF00",
        "is_light_bg_mode": False,
        "desc": "Trắng + Xanh Chanh Neon (nổi bật trên nền đỏ gạch/tím/đèn đường)",
    },
    "sunset_orange_cool": {
        "base_hex": "#FFFFFF",
        "active_hex": "#FF8C00",
        "stroke_hex": "#140A04",
        "shadow_hex": "#000000",
        "glow_hex": "#FF8C00",
        "is_light_bg_mode": False,
        "desc": "Trắng + Cam Hoàng Hôn (bổ túc mạnh trên nền trời/biển xanh dương)",
    },
    "mint_neon_dark": {
        "base_hex": "#F8FAFC",
        "active_hex": "#2DFF9A",
        "stroke_hex": "#07140E",
        "shadow_hex": "#000000",
        "glow_hex": "#2DFF9A",
        "is_light_bg_mode": False,
        "desc": "Trắng Bạc + Xanh Mint Neon (sạch mắt trên phố đêm ấm/nâu trầm)",
    },
    "ink_vermilion_light": {
        "base_hex": "#11131A",
        "active_hex": "#FF2E00",
        "stroke_hex": "#FFFFFF",
        "shadow_hex": "#FFFFFF",
        "glow_hex": "#FFFFFF",
        "is_light_bg_mode": True,
        "desc": "Đen Mực + Đỏ Cam + Viền Trắng (chống chìm tuyệt đối trên nền sáng/trắng)",
    },
}


def _parse_hex_rgb(hex_str: str, fallback: tuple[int, int, int] = (255, 255, 255)) -> tuple[int, int, int]:
    s = (hex_str or "").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except ValueError:
            pass
    return fallback


def _normalize_hex(hex_str: Optional[str]) -> Optional[str]:
    if not hex_str:
        return None
    s = str(hex_str).strip().lstrip("#")
    if len(s) == 3 and all(c in "0123456789abcdefABCDEF" for c in s):
        s = "".join(ch * 2 for ch in s)
    if len(s) == 6 and all(c in "0123456789abcdefABCDEF" for c in s):
        return f"#{s.upper()}"
    return None


def _rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    r, g, b = [max(0, min(255, int(round(v)))) for v in rgb]
    return f"#{r:02X}{g:02X}{b:02X}"


def _srgb_channel_to_linear(c255: float) -> float:
    v = max(0.0, min(1.0, c255 / 255.0))
    return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4


def _relative_luminance(rgb: tuple[int, int, int]) -> float:
    """Độ chói tương đối theo chuẩn WCAG 2.1 trong [0.0, 1.0]."""
    r, g, b = rgb
    return (
        0.2126 * _srgb_channel_to_linear(r)
        + 0.7152 * _srgb_channel_to_linear(g)
        + 0.0722 * _srgb_channel_to_linear(b)
    )


def _wcag_contrast(luma1: float, luma2: float) -> float:
    hi = max(luma1, luma2)
    lo = min(luma1, luma2)
    return (hi + 0.05) / (lo + 0.05)


def _rgb_to_hsv_deg(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    r, g, b = rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0
    mx = max(r, g, b)
    mn = min(r, g, b)
    df = mx - mn
    if df < 1e-6:
        h = 0.0
    elif mx == r:
        h = (60.0 * ((g - b) / df) + 360.0) % 360.0
    elif mx == g:
        h = (60.0 * ((b - r) / df) + 120.0) % 360.0
    else:
        h = (60.0 * ((r - g) / df) + 240.0) % 360.0
    s = 0.0 if mx < 1e-6 else df / mx
    return h, s, mx


def _hue_distance_deg(h1: float, h2: float) -> float:
    d = abs((h1 % 360.0) - (h2 % 360.0))
    return min(d, 360.0 - d)


def _resolve_font_path() -> Optional[Path]:
    """Ưu tiên font tiếng Việt đậm gói sẵn trong assets/fonts/ để đồng nhất macOS & Linux CI."""
    candidates = [
        FONTS_DIR / "BeVietnamPro-ExtraBold.ttf",
        FONTS_DIR / "BeVietnamPro-Black.ttf",
        Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
    ]
    for p in candidates:
        if p.exists():
            return p
    return None


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    fp = _resolve_font_path()
    if fp:
        try:
            return ImageFont.truetype(str(fp), size=max(20, int(size)))
        except Exception:
            pass
    return ImageFont.load_default()


def _sample_background_subtitle_band(
    bg_path: Path,
    bg_dim: float = 0.24,
    bg_zoom: float = 1.0,
    subtitle_y: int = 1520,
    bg_start_offset: float = 0.0,
    bg_src_dur: float = 10.0,
    total_duration: float = 12.0,
    num_samples: int = 5,
) -> dict[str, Any]:
    """
    Trích mẫu nhiều khung hình từ chính dải đặt phụ đề (y quanh subtitle_y) trên video nền
    sau khi đã áp cover_9_16 + bg_dim thực tế để đo độ sáng, sắc độ chủ đạo và độ nhiễu nền.
    """
    default_stats = {
        "mean_luma": 0.14,
        "p75_luma": 0.22,
        "luma_std": 0.10,
        "dominant_hue": 35.0,
        "mean_saturation": 0.25,
        "dominant_hex": "#28221C",
    }
    if not bg_path or not bg_path.exists():
        return default_stats

    safe_dur = max(1.0, min(bg_src_dur if bg_src_dur > 0.5 else 10.0, total_duration))
    # Tính vùng dải subtitle trên khung 1080x1920 -> thu nhỏ về 270x480 (1/4) để xử lý siêu nhanh (< 0.15s)
    band_top = max(0, min(1920 - 200, subtitle_y - 100))
    band_bot = min(1920, band_top + 200)
    scale_factor = 4
    small_w = FRAME_W // scale_factor
    small_h = 1920 // scale_factor
    crop_x0 = 80 // scale_factor
    crop_x1 = 1000 // scale_factor
    crop_y0 = band_top // scale_factor
    crop_y1 = band_bot // scale_factor

    z = max(1.0, min(1.6, float(bg_zoom or 1.0)))
    dim_alpha = max(0.0, min(0.85, float(bg_dim or 0.0)))
    lumas: list[float] = []
    sin_h_sum = 0.0
    cos_h_sum = 0.0
    hue_weight_sum = 0.0
    sats: list[float] = []
    r_sum = g_sum = b_sum = 0.0
    px_count = 0

    for i in range(max(1, num_samples)):
        frac = (i + 0.5) / float(max(1, num_samples))
        ts = bg_start_offset + frac * safe_dur
        if bg_src_dur > 1.0:
            ts = ts % max(0.5, bg_src_dur - 0.2)

        vf = (
            f"scale={int(round(small_w * z))}:{int(round(small_h * z))}:force_original_aspect_ratio=increase,"
            f"crop={small_w}:{small_h}"
        )
        cmd = [
            FFMPEG_BIN, "-v", "error",
            "-ss", f"{ts:.2f}",
            "-i", str(bg_path),
            "-frames:v", "1",
            "-vf", vf,
            "-f", "rawvideo",
            "-pix_fmt", "rgb24",
            "pipe:1",
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, timeout=10)
            expected = small_w * small_h * 3
            if res.returncode != 0 or len(res.stdout) < expected:
                continue
            im = Image.frombytes("RGB", (small_w, small_h), res.stdout[:expected])
            band = im.crop((crop_x0, crop_y0, crop_x1, crop_y1))
            # Lấy mẫu thưa bước 2px để chạy chỉ vài mili-giây
            bw, bh = band.size
            pixels = band.load()
            for y in range(0, bh, 2):
                for x in range(0, bw, 2):
                    rr, gg, bb = pixels[x, y]
                    # Mô phỏng lớp phủ tối bg_dim thực tế của renderer
                    rr = rr * (1.0 - dim_alpha)
                    gg = gg * (1.0 - dim_alpha)
                    bb = bb * (1.0 - dim_alpha)
                    r_sum += rr
                    g_sum += gg
                    b_sum += bb
                    px_count += 1
                    lum = _relative_luminance((int(rr), int(gg), int(bb)))
                    lumas.append(lum)
                    h, s, v = _rgb_to_hsv_deg((int(rr), int(gg), int(bb)))
                    sats.append(s)
                    if s >= 0.14 and v >= 0.10:
                        w_hue = s * (0.35 + 0.65 * v)
                        rad = math.radians(h)
                        sin_h_sum += math.sin(rad) * w_hue
                        cos_h_sum += math.cos(rad) * w_hue
                        hue_weight_sum += w_hue
        except Exception:
            continue

    if not lumas or px_count == 0:
        return default_stats

    lumas_sorted = sorted(lumas)
    mean_luma = sum(lumas) / len(lumas)
    p75_luma = lumas_sorted[min(len(lumas_sorted) - 1, int(0.75 * len(lumas_sorted)))]
    var_luma = sum((lv - mean_luma) ** 2 for lv in lumas) / len(lumas)
    luma_std = math.sqrt(max(0.0, var_luma))
    mean_sat = sum(sats) / len(sats) if sats else 0.0
    dom_hue = (math.degrees(math.atan2(sin_h_sum, cos_h_sum)) + 360.0) % 360.0 if hue_weight_sum > 1e-4 else 0.0
    dom_rgb = (int(r_sum / px_count), int(g_sum / px_count), int(b_sum / px_count))

    return {
        "mean_luma": mean_luma,
        "p75_luma": p75_luma,
        "luma_std": luma_std,
        "dominant_hue": dom_hue,
        "mean_saturation": mean_sat,
        "dominant_hex": _rgb_to_hex(dom_rgb),
    }


def analyze_background_and_pick_palette(
    bg_path: Optional[Path],
    bg_dim: float = 0.24,
    bg_zoom: float = 1.0,
    subtitle_y: int = 1520,
    bg_start_offset: float = 0.0,
    bg_src_dur: float = 10.0,
    total_duration: float = 12.0,
    requested_palette: Optional[str] = None,
    override_base_hex: Optional[str] = None,
    override_active_hex: Optional[str] = None,
    override_stroke_hex: Optional[str] = None,
) -> SubtitlePalette:
    """
    Thuật toán nhận diện màu vùng nền đặt phụ đề (WCAG 2.1 luminance + độ nhiễu + sắc độ Hue chủ đạo)
    và chấm điểm để chọn cặp màu chữ (base + active + stroke) nổi bật nhất, không bao giờ bị chìm.
    Muse AI vẫn có thể ghi đè trực tiếp bằng requested_palette hoặc hex tùy chỉnh.
    """
    stats = (
        _sample_background_subtitle_band(
            bg_path,
            bg_dim=bg_dim,
            bg_zoom=bg_zoom,
            subtitle_y=subtitle_y,
            bg_start_offset=bg_start_offset,
            bg_src_dur=bg_src_dur,
            total_duration=total_duration,
        )
        if bg_path
        else {
            "mean_luma": 0.14,
            "p75_luma": 0.22,
            "luma_std": 0.10,
            "dominant_hue": 35.0,
            "mean_saturation": 0.25,
            "dominant_hex": "#28221C",
        }
    )

    mean_luma = float(stats["mean_luma"])
    p75_luma = float(stats["p75_luma"])
    luma_std = float(stats["luma_std"])
    dom_hue = float(stats["dominant_hue"])
    mean_sat = float(stats["mean_saturation"])
    dom_hex = str(stats["dominant_hex"])
    effective_luma = 0.55 * mean_luma + 0.45 * p75_luma

    # Tự động tăng độ dày viền khi nền phố/thiên nhiên có độ nhiễu cao hoặc nằm ở vùng sáng trung tính (mid-tone)
    adaptive_stroke = 9 if luma_std >= 0.17 else (8 if (luma_std >= 0.11 or 0.15 <= effective_luma <= 0.55) else 7)

    # Nếu Muse AI chọn preset cụ thể (khác "auto")
    req_key = (requested_palette or "auto").strip().lower()
    chosen_key: Optional[str] = req_key if req_key in SUBTITLE_PALETTES else None
    reason = ""

    if chosen_key is None:
        best_score = -1e9
        best_key = "neon_yellow_dark"
        for key, spec in SUBTITLE_PALETTES.items():
            base_luma = _relative_luminance(_parse_hex_rgb(spec["base_hex"]))
            active_rgb = _parse_hex_rgb(spec["active_hex"])
            active_luma = _relative_luminance(active_rgb)
            active_hue, _, _ = _rgb_to_hsv_deg(active_rgb)

            cr_base = _wcag_contrast(base_luma, effective_luma)
            cr_active = _wcag_contrast(active_luma, effective_luma)

            # Điểm tương phản sáng-tối theo WCAG 2.1 (tránh chìm chữ thường lẫn chữ đang đọc)
            score = min(12.0, cr_base) * 1.15 + min(12.0, cr_active) * 1.35

            # Phạt nặng nếu polarity lệch với độ sáng nền (nền quá sáng dùng chữ trắng hoặc nền tối dùng chữ đen)
            if effective_luma >= 0.50:
                score += 6.5 if spec["is_light_bg_mode"] else -5.5
            else:
                score += 2.0 if not spec["is_light_bg_mode"] else -7.5

            # Thưởng lớn cho khoảng cách sắc độ (Hue Separation) giữa màu chữ bounce và màu nền chủ đạo
            # -> Nền vàng/cam phố đêm chọn Cyan/Mint; nền xanh thiên nhiên chọn Coral/Vàng; nền xanh dương chọn Cam/Vàng
            if mean_sat >= 0.14:
                hue_sep = _hue_distance_deg(active_hue, dom_hue)  # 0..180°
                # Tránh hoàn toàn màu active trùng tông nền (hue_sep < 45°)
                if hue_sep < 45.0:
                    score -= (45.0 - hue_sep) * 0.18
                else:
                    score += (hue_sep / 180.0) * (3.2 + 4.5 * min(1.0, mean_sat * 1.8))
            else:
                # Nền trung tính / ít màu: ưu tiên vàng neon viral kinh điển
                if key == "neon_yellow_dark":
                    score += 1.6

            if score > best_score:
                best_score = score
                best_key = key

        chosen_key = best_key
        reason = (
            f"Auto-detect nền vùng phụ đề ({dom_hex}, L={effective_luma:.2f}, "
            f"Hue={dom_hue:.0f}°, Sat={mean_sat:.2f}) -> chọn '{chosen_key}' "
            f"({SUBTITLE_PALETTES[chosen_key]['desc']})"
        )
    else:
        reason = f"Muse AI chỉ định bảng màu '{chosen_key}'"

    spec = SUBTITLE_PALETTES[chosen_key]
    base_hex = _normalize_hex(override_base_hex) or spec["base_hex"]
    active_hex = _normalize_hex(override_active_hex) or spec["active_hex"]
    stroke_hex = _normalize_hex(override_stroke_hex) or spec["stroke_hex"]
    shadow_hex = spec["shadow_hex"]
    glow_hex = active_hex if not spec["is_light_bg_mode"] else "#FFFFFF"

    cr_base_final = _wcag_contrast(_relative_luminance(_parse_hex_rgb(base_hex)), effective_luma)
    cr_active_final = _wcag_contrast(_relative_luminance(_parse_hex_rgb(active_hex)), effective_luma)

    return SubtitlePalette(
        name=chosen_key,
        base_hex=base_hex,
        active_hex=active_hex,
        stroke_hex=stroke_hex,
        shadow_hex=shadow_hex,
        glow_hex=glow_hex,
        is_light_bg_mode=bool(spec["is_light_bg_mode"]),
        stroke_width=adaptive_stroke,
        bg_luminance=effective_luma,
        bg_hue=dom_hue,
        bg_saturation=mean_sat,
        bg_luma_std=luma_std,
        bg_dominant_hex=dom_hex,
        contrast_base=cr_base_final,
        contrast_active=cr_active_final,
        reason=reason,
    )


def _tokenize_display_words(text: str) -> list[str]:
    """Tách từ tiếng Việt giữ nguyên dấu câu dính liền để hiển thị phụ đề tự nhiên."""
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return []
    return [tok for tok in cleaned.split(" ") if tok]


def _word_phonetic_weight(word: str) -> float:
    """Ước lượng trọng số thời lượng phát âm của 1 từ tiếng Việt (có xét dấu câu ngắt nhịp)."""
    core = re.sub(r"[^0-9A-Za-zÀ-ỹ]", "", word)
    w = 0.70 + 0.14 * max(1, min(8, len(core)))
    if re.search(r"[.!?…]$", word):
        w += 0.95
    elif re.search(r"[,;:—\-]$", word):
        w += 0.55
    return w


def _measure_wav_active_spans(wav_path: Optional[Path], total_dur: float) -> list[tuple[float, float]]:
    """Phát hiện nhanh các đoạn có tiếng nói thực sự trong WAV (khung 20ms) để căn chỉnh khi không có WordBoundary."""
    if not wav_path or not wav_path.exists() or total_dur <= 0.15:
        return [(0.0, max(0.2, total_dur))]
    try:
        with wave.open(str(wav_path), "rb") as wf:
            rate = wf.getframerate()
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            if sw != 2 or rate <= 0:
                return [(0.0, total_dur)]
            raw = wf.readframes(wf.getnframes())
        samples = array.array("h")
        samples.frombytes(raw)
        step = max(1, int(rate * 0.02)) * ch  # 20ms
        energies: list[float] = []
        for i in range(0, len(samples), step):
            seg = samples[i : i + step]
            if not seg:
                break
            e = math.sqrt(sum(v * v for v in seg) / len(seg))
            energies.append(e)
        if not energies:
            return [(0.0, total_dur)]
        peak = max(energies)
        if peak < 150.0:
            return [(0.0, total_dur)]
        thresh = max(160.0, peak * 0.07)
        spans: list[tuple[float, float]] = []
        in_speech = False
        s_idx = 0
        for idx, e in enumerate(energies):
            if e >= thresh and not in_speech:
                in_speech = True
                s_idx = idx
            elif e < thresh and in_speech:
                in_speech = False
                spans.append((s_idx * 0.02, idx * 0.02))
        if in_speech:
            spans.append((s_idx * 0.02, min(total_dur, len(energies) * 0.02)))
        # Gộp các khoảng nghỉ rất ngắn < 0.14s để tránh cắt vụn giữa các âm tiết
        merged: list[tuple[float, float]] = []
        for s, e in spans:
            if merged and s - merged[-1][1] < 0.14:
                merged[-1] = (merged[-1][0], e)
            else:
                merged.append((s, e))
        return merged or [(0.0, total_dur)]
    except Exception:
        return [(0.0, total_dur)]


def align_subtitle_words(
    subtitle_text: str,
    tts_wav: Optional[Path],
    tts_dur: float,
    spoken_tts_text: str = "",
) -> list[TimedWord]:
    """
    Đồng bộ mốc thời gian từng từ với file WAV giọng đọc:
    - Ưu tiên mốc WordBoundary chính xác từng mili-giây từ Edge-TTS (.words.json).
    - Nếu Muse chỉnh sửa câu subtitle khác số từ hoặc dùng gTTS -> tự động căn chỉnh bằng
      năng lượng tiếng nói WAV + trọng số âm tiết/dấu câu tiếng Việt.
    """
    clean_sub = strip_pause_markers(subtitle_text)
    clean_spoken = strip_pause_markers(spoken_tts_text)
    display_tokens = _tokenize_display_words(clean_sub)
    if not display_tokens or tts_dur <= 0.08:
        return []

    raw_wb = load_word_timings(tts_wav) if tts_wav else []

    # Trường hợp 1: Có WordBoundary từ Edge-TTS và khớp số từ gần đúng (cho phép khác nhỏ do dấu câu/số)
    if raw_wb:
        # Chuẩn hóa chữ cái để khớp mượt display_tokens với raw_wb
        if len(raw_wb) == len(display_tokens):
            timed: list[TimedWord] = []
            for disp, wb in zip(display_tokens, raw_wb):
                s = max(0.0, min(tts_dur, float(wb["start"])))
                e = max(s + 0.04, min(tts_dur, float(wb["end"])))
                timed.append(TimedWord(text=disp, start=s, end=e))
            return timed

        # Nếu chỉ lệch nhẹ (ví dụ Edge-TTS tách số hoặc từ ghép), nội suy trực tiếp trên trục thời gian WordBoundary
        same_script = (
            not clean_spoken
            or re.sub(r"\W+", "", clean_sub.lower()) == re.sub(r"\W+", "", clean_spoken.lower())
        )
        if same_script and abs(len(raw_wb) - len(display_tokens)) <= max(2, int(len(display_tokens) * 0.25)):
            n_disp = len(display_tokens)
            n_wb = len(raw_wb)
            timed = []
            for i, disp in enumerate(display_tokens):
                j_start = min(n_wb - 1, int(math.floor(i * n_wb / n_disp)))
                j_end = min(n_wb - 1, max(j_start, int(math.ceil((i + 1) * n_wb / n_disp)) - 1))
                s = max(0.0, min(tts_dur, float(raw_wb[j_start]["start"])))
                e = max(s + 0.04, min(tts_dur, float(raw_wb[j_end]["end"])))
                timed.append(TimedWord(text=disp, start=s, end=e))
            return timed

    # Trường hợp 2: Fallback thông minh theo năng lượng giọng đọc WAV + trọng số âm tiết tiếng Việt
    spans = _measure_wav_active_spans(tts_wav, tts_dur)
    total_active = sum(max(0.04, e - s) for s, e in spans)
    if total_active <= 0.05:
        spans = [(0.0, tts_dur)]
        total_active = tts_dur

    weights = [_word_phonetic_weight(tok) for tok in display_tokens]
    total_w = sum(weights) or 1.0

    def _active_time_to_real(t_act: float) -> float:
        acc = 0.0
        for s, e in spans:
            seg_d = max(0.04, e - s)
            if t_act <= acc + seg_d or (s, e) == spans[-1]:
                return min(tts_dur, s + max(0.0, t_act - acc))
            acc += seg_d
        return tts_dur

    timed_fb: list[TimedWord] = []
    cur_w = 0.0
    for tok, w in zip(display_tokens, weights):
        s_act = (cur_w / total_w) * total_active
        e_act = ((cur_w + w) / total_w) * total_active
        s_real = _active_time_to_real(s_act)
        e_real = max(s_real + 0.04, _active_time_to_real(e_act))
        timed_fb.append(TimedWord(text=tok, start=round(s_real, 4), end=round(e_real, 4)))
        cur_w += w
    return timed_fb


def _measure_text_w(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont | ImageFont.ImageFont) -> float:
    bbox = draw.textbbox((0, 0), text, font=font)
    return float(bbox[2] - bbox[0])


def chunk_words_single_line(
    words: list[TimedWord],
    font_size: int = 74,
    max_words: int = 4,
    max_line_width: int = 900,
) -> list[SubtitleChunk]:
    """
    Chia danh sách từ thành các cụm phụ đề 1 HÀNG DUY NHẤT:
    - Không bao giờ xuống dòng thứ 2 (đo chiều rộng pixel thật bằng font tiếng Việt).
    - Tự ngắt mượt ở dấu câu (.,!?;:) và tránh để rơi lẻ 1 từ cụt ngủn ở cuối câu nếu gộp được.
    """
    if not words:
        return []

    font = _load_font(font_size)
    dummy = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    draw = ImageDraw.Draw(dummy)
    space_w = max(24.0, _measure_text_w(draw, " ", font) * 1.45)

    raw_groups: list[list[TimedWord]] = []
    cur_group: list[TimedWord] = []
    cur_w = 0.0

    for idx, tw in enumerate(words):
        ww = _measure_text_w(draw, tw.text, font)
        add_w = ww if not cur_group else (space_w + ww)
        # Ngắt dòng tại khoảng dừng chủ ý (>= 0.35s, ví dụ [dừng 1s]) để không làm lộ vế sau trước khi đọc
        has_intentional_pause = bool(cur_group and (tw.start - cur_group[-1].end) >= 0.35)
        # Ngắt nếu có khoảng dừng, vượt số từ tối đa hoặc vượt chiều rộng 1 hàng (chừa biên cho hiệu ứng phóng to bounce 1.2x)
        if cur_group and (has_intentional_pause or len(cur_group) >= max_words or (cur_w + add_w) > max_line_width):
            raw_groups.append(cur_group)
            cur_group = [tw]
            cur_w = ww
        else:
            cur_group.append(tw)
            cur_w += add_w

        # Ngắt nhịp tự nhiên sau dấu câu kết thúc mệnh đề nếu cụm hiện tại đã >= 2 từ
        has_pause_punct = bool(re.search(r"[.!?,;:…]$", tw.text))
        if has_pause_punct and len(cur_group) >= 2 and idx < len(words) - 1:
            raw_groups.append(cur_group)
            cur_group = []
            cur_w = 0.0

    if cur_group:
        raw_groups.append(cur_group)

    # Cân bằng cụm cuối nếu chỉ còn 1 từ lẻ và cụm trước có >= 3 từ (không kéo vượt khoảng dừng chủ ý)
    if (
        len(raw_groups) >= 2
        and len(raw_groups[-1]) == 1
        and len(raw_groups[-2]) >= 3
        and (raw_groups[-1][0].start - raw_groups[-2][-1].end) < 0.35
    ):
        moved = raw_groups[-2][-1]
        cand = [moved, raw_groups[-1][0]]
        cand_w = _measure_text_w(draw, " ".join(w.text for w in cand), font)
        if cand_w <= max_line_width:
            raw_groups[-2].pop()
            raw_groups[-1] = cand

    chunks: list[SubtitleChunk] = []
    for i, grp in enumerate(raw_groups):
        c_start = grp[0].start
        c_end = grp[-1].end
        if i + 1 < len(raw_groups):
            next_start = raw_groups[i + 1][0].start
            # Nối liền mạch giữa các cụm nếu khoảng nghỉ ngắn < 0.25s để phụ đề không bị chớp tắt
            if 0.0 < next_start - c_end <= 0.25:
                c_end = next_start
        chunks.append(SubtitleChunk(words=grp, start=c_start, end=c_end))
    return chunks


def _bounce_spring_scale(elapsed: float, target_peak: float = 1.22, settle_scale: float = 1.11) -> tuple[float, float]:
    """
    Tính độ phóng to (scale) và độ nảy lên (dy_px) theo đường cong lò xo tắt dần cho từ đang đọc:
    - t=0.00s -> scale=1.00, dy=0px
    - t~0.055s -> nảy đỉnh overshoot (target_peak, dy=-11px)
    - t>=0.16s -> ổn định nhẹ ở settle_scale, dy=-4px trong suốt thời gian từ còn đang đọc.
    """
    if elapsed <= 0.0:
        return 1.0, 0.0
    t_anim = 0.17
    if elapsed >= t_anim:
        return settle_scale, -4.0

    u = elapsed / t_anim  # 0..1
    # Sóng sin giảm chấn tạo đỉnh nảy sắc nét ở u ~ 0.34 rồi êm về settle_scale
    decay = math.exp(-4.6 * u)
    overshoot = (target_peak - settle_scale) * 1.48
    wave_val = math.sin(math.pi * min(1.0, u * 1.55))
    scale = settle_scale + overshoot * decay * wave_val - (settle_scale - 1.0) * math.exp(-12.0 * u)
    scale = max(1.0, min(target_peak + 0.04, scale))
    dy = -4.0 - 8.5 * decay * wave_val
    return scale, dy


def _draw_stroked_word_sprite(
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill_rgb: tuple[int, int, int],
    stroke_rgb: tuple[int, int, int],
    shadow_rgb: tuple[int, int, int],
    stroke_w: int,
    glow_rgb: Optional[tuple[int, int, int]] = None,
    alpha_mult: float = 1.0,
) -> tuple[Image.Image, float]:
    """
    Vẽ 1 sprite chữ RGBA sắc nét theo đường chuẩn baseline thống nhất (font.getmetrics)
    để mọi từ tiếng Việt (kể cả có dấu cao như Ệ/Ồ hoặc chân sâu như g/y/p) luôn thẳng hàng tăm tắp.
    Trả về (sprite_rgba, baseline_offset_y).
    """
    pad_x = max(24, stroke_w * 3)
    pad_top = max(34, stroke_w * 4)
    pad_bot = max(28, stroke_w * 3)
    ascent, descent = font.getmetrics() if hasattr(font, "getmetrics") else (64, 18)
    tmp = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    td = ImageDraw.Draw(tmp)
    bbox = td.textbbox((0, 0), text, font=font, stroke_width=stroke_w, anchor="ls")
    tw = max(4, bbox[2] - bbox[0])
    # Đảm bảo đủ khoảng trống phía trên cho dấu mũ/dấu sắc tiếng Việt (như Ế, Ố, Ẩ)
    extra_top = max(0, -bbox[1] - ascent)
    extra_bot = max(0, bbox[3] - descent)
    w = tw + pad_x * 2
    baseline_y = pad_top + ascent + extra_top
    h = baseline_y + descent + extra_bot + pad_bot + 10

    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ox = pad_x - bbox[0]
    oy = baseline_y

    # Ánh sáng halo mờ dịu cho từ đang đọc (giúp chữ nhảy bật sáng khỏi nền phố đêm)
    if glow_rgb is not None:
        glow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow_layer)
        gd.text(
            (ox, oy),
            text,
            font=font,
            anchor="ls",
            fill=(glow_rgb[0], glow_rgb[1], glow_rgb[2], int(145 * alpha_mult)),
            stroke_width=stroke_w + 2,
            stroke_fill=(glow_rgb[0], glow_rgb[1], glow_rgb[2], int(110 * alpha_mult)),
        )
        glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(radius=7.5))
        canvas.alpha_composite(glow_layer)

    # Bóng đổ cứng + mềm phía dưới để chữ nổi khối 3D trên mọi khung nền chuyển động
    shadow_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow_layer)
    sd.text(
        (ox, oy + 6),
        text,
        font=font,
        anchor="ls",
        fill=(shadow_rgb[0], shadow_rgb[1], shadow_rgb[2], int(190 * alpha_mult)),
        stroke_width=stroke_w + 1,
        stroke_fill=(shadow_rgb[0], shadow_rgb[1], shadow_rgb[2], int(190 * alpha_mult)),
    )
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=3.5))
    canvas.alpha_composite(shadow_layer)

    # Chữ chính + viền sắc nét căn đúng baseline
    draw = ImageDraw.Draw(canvas)
    draw.text(
        (ox, oy),
        text,
        font=font,
        anchor="ls",
        fill=(fill_rgb[0], fill_rgb[1], fill_rgb[2], int(255 * alpha_mult)),
        stroke_width=stroke_w,
        stroke_fill=(stroke_rgb[0], stroke_rgb[1], stroke_rgb[2], int(255 * alpha_mult)),
    )
    return canvas, float(baseline_y)


def _render_chunk_frame(
    chunk: SubtitleChunk,
    local_t: float,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    palette: SubtitlePalette,
    sprite_cache: dict[tuple[str, bool], tuple[Image.Image, float]],
    word_metrics: list[tuple[float, float]],
    line_total_w: float,
    bounce_scale: float = 1.22,
) -> Image.Image:
    """Vẽ 1 khung hình dải phụ đề 1080x240 RGBA tại thời điểm local_t (tính từ đầu giọng đọc thẻ)."""
    canvas = Image.new("RGBA", (FRAME_W, STRIP_H), (0, 0, 0, 0))
    base_rgb = _parse_hex_rgb(palette.base_hex, (255, 255, 255))
    active_rgb = _parse_hex_rgb(palette.active_hex, (255, 230, 0))
    stroke_rgb = _parse_hex_rgb(palette.stroke_hex, (11, 13, 20))
    shadow_rgb = _parse_hex_rgb(palette.shadow_hex, (0, 0, 0))
    glow_rgb = _parse_hex_rgb(palette.glow_hex, active_rgb)

    # Xác định từ đang được đọc tại thời điểm local_t
    active_idx = -1
    for i, tw in enumerate(chunk.words):
        if tw.start <= local_t <= tw.end:
            active_idx = i
            break
    if active_idx == -1:
        # Giữ từ gần nhất vừa đọc nếu đang trong micro-pause giữa 2 từ cùng dòng
        for i in range(len(chunk.words) - 1, -1, -1):
            if local_t >= chunk.words[i].start:
                active_idx = i
                break
        if active_idx == -1:
            active_idx = 0

    # Hiệu ứng xuất hiện nhẹ cho cả dòng mới (scale 0.93 -> 1.00 trong 0.09s)
    chunk_elapsed = max(0.0, local_t - chunk.start)
    line_intro_u = min(1.0, chunk_elapsed / 0.09)
    line_scale = 0.93 + 0.07 * (1.0 - (1.0 - line_intro_u) ** 3)
    line_alpha = 0.45 + 0.55 * line_intro_u

    start_x = (FRAME_W - line_total_w) / 2.0
    ascent, _ = font.getmetrics() if hasattr(font, "getmetrics") else (64, 18)
    target_baseline_y = STRIP_H / 2.0 + ascent * 0.38

    # Vẽ các từ không active trước, sau đó vẽ từ đang active sau cùng để chữ bounce nổi đè lên trên đẹp mắt
    draw_order = [i for i in range(len(chunk.words)) if i != active_idx]
    if 0 <= active_idx < len(chunk.words):
        draw_order.append(active_idx)

    for i in draw_order:
        tw = chunk.words[i]
        is_act = i == active_idx
        cache_key = (tw.text, is_act)
        cached = sprite_cache.get(cache_key)
        if cached is None:
            cached = _draw_stroked_word_sprite(
                tw.text,
                font=font,
                fill_rgb=active_rgb if is_act else base_rgb,
                stroke_rgb=stroke_rgb,
                shadow_rgb=shadow_rgb,
                stroke_w=palette.stroke_width,
                glow_rgb=glow_rgb if (is_act and not palette.is_light_bg_mode) else None,
            )
            sprite_cache[cache_key] = cached
        sprite, base_off_y = cached

        rel_cx, _ = word_metrics[i]
        cx = start_x + rel_cx
        if is_act:
            b_sc, b_dy = _bounce_spring_scale(
                max(0.0, local_t - tw.start),
                target_peak=bounce_scale,
                settle_scale=1.0 + (bounce_scale - 1.0) * 0.50,
            )
            eff_scale = b_sc * line_scale
            word_baseline_y = target_baseline_y + b_dy
        else:
            eff_scale = line_scale
            word_baseline_y = target_baseline_y

        if abs(eff_scale - 1.0) > 0.008:
            nw = max(4, int(round(sprite.width * eff_scale)))
            nh = max(4, int(round(sprite.height * eff_scale)))
            layer = sprite.resize((nw, nh), Image.Resampling.BILINEAR)
            scaled_base_y = base_off_y * eff_scale
        else:
            layer = sprite
            scaled_base_y = base_off_y

        if line_alpha < 0.99:
            r, g, b, a = layer.split()
            a = a.point(lambda px: int(px * line_alpha))
            layer = Image.merge("RGBA", (r, g, b, a))

        dx = int(round(cx - layer.width / 2.0))
        dy = int(round(word_baseline_y - scaled_base_y))
        canvas.alpha_composite(layer, dest=(dx, dy))

    return canvas


def build_card_subtitle_segments(
    card_sub_specs: list[dict[str, Any]],
    palette: SubtitlePalette,
    render_tmp: Path,
    font_size: int = 74,
    subtitle_y: int = 1520,
    max_words: int = 4,
    bounce_scale: float = 1.22,
) -> list[SubtitleClipSegment]:
    """
    Dựng toàn bộ các đoạn video phụ đề động 1 hàng (.mov RGBA 1080x240) cho từng thẻ trong timeline.
    Mỗi thẻ chỉ tạo đúng 1 input FFmpeg gọn nhẹ chạy trong khoảng TTS của thẻ đó.
    """
    segments: list[SubtitleClipSegment] = []
    font = _load_font(font_size)
    dummy = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    dummy_draw = ImageDraw.Draw(dummy)
    space_w = max(24.0, _measure_text_w(dummy_draw, " ", font) * 1.45)
    y_pos = max(0, min(1920 - STRIP_H, int(subtitle_y) - STRIP_H // 2))

    # Nếu 1 thẻ ghi đè màu active riêng (Muse AI can thiệp sâu), dùng bản sao palette riêng thẻ đó
    for idx, spec in enumerate(card_sub_specs):
        sub_text = str(spec.get("subtitle_text") or "").strip()
        tts_start = float(spec.get("tts_start") or 0.0)
        tts_dur = float(spec.get("tts_dur") or 0.0)
        tts_wav: Optional[Path] = spec.get("tts_wav")
        spoken_text = str(spec.get("spoken_text") or sub_text)

        if not sub_text or tts_dur <= 0.12:
            continue

        card_pal = palette
        ov_act = _normalize_hex(spec.get("active_color"))
        if ov_act:
            card_pal = SubtitlePalette(
                name=palette.name,
                base_hex=palette.base_hex,
                active_hex=ov_act,
                stroke_hex=palette.stroke_hex,
                shadow_hex=palette.shadow_hex,
                glow_hex=ov_act if not palette.is_light_bg_mode else "#FFFFFF",
                is_light_bg_mode=palette.is_light_bg_mode,
                stroke_width=palette.stroke_width,
                bg_luminance=palette.bg_luminance,
                bg_hue=palette.bg_hue,
                bg_saturation=palette.bg_saturation,
                bg_luma_std=palette.bg_luma_std,
                bg_dominant_hex=palette.bg_dominant_hex,
                contrast_base=palette.contrast_base,
                contrast_active=palette.contrast_active,
                reason=palette.reason,
            )

        timed_words = align_subtitle_words(sub_text, tts_wav, tts_dur, spoken_tts_text=spoken_text)
        chunks = chunk_words_single_line(
            timed_words,
            font_size=font_size,
            max_words=max_words,
            max_line_width=900,
        )
        if not chunks:
            continue

        # Tính trước layout tĩnh (tâm X từng từ) cho từng cụm 1 hàng để các từ không bị rung ngang khi bounce
        chunk_layouts: list[tuple[list[tuple[float, float]], float]] = []
        for ch in chunks:
            widths = [_measure_text_w(dummy_draw, w.text, font) for w in ch.words]
            total_w = sum(widths) + space_w * max(0, len(widths) - 1)
            metrics: list[tuple[float, float]] = []
            cur_x = 0.0
            for ww in widths:
                metrics.append((cur_x + ww / 2.0, ww))
                cur_x += ww + space_w
            chunk_layouts.append((metrics, total_w))

        clip_dur = max(0.15, min(tts_dur + 0.06, chunks[-1].end + 0.06))
        n_frames = max(4, int(math.ceil(clip_dur * FPS)))
        actual_dur = n_frames / float(FPS)
        mov_path = render_tmp / f"sub_card_{idx:02d}.mov"

        cmd = [
            FFMPEG_BIN, "-y",
            "-f", "rawvideo",
            "-pix_fmt", "rgba",
            "-s", f"{FRAME_W}x{STRIP_H}",
            "-r", str(FPS),
            "-i", "pipe:0",
            "-c:v", "png",
            "-pix_fmt", "rgba",
            str(mov_path),
        ]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        assert proc.stdin is not None
        blank_bytes = Image.new("RGBA", (FRAME_W, STRIP_H), (0, 0, 0, 0)).tobytes()
        sprite_cache: dict[tuple[str, bool], tuple[Image.Image, float]] = {}

        try:
            for f_idx in range(n_frames):
                lt = f_idx / float(FPS)
                active_ci = -1
                for ci, ch in enumerate(chunks):
                    if ch.start <= lt <= ch.end + 0.05:
                        active_ci = ci
                        break
                if active_ci == -1:
                    proc.stdin.write(blank_bytes)
                else:
                    metrics, total_w = chunk_layouts[active_ci]
                    fr = _render_chunk_frame(
                        chunks[active_ci],
                        local_t=lt,
                        font=font,
                        palette=card_pal,
                        sprite_cache=sprite_cache,
                        word_metrics=metrics,
                        line_total_w=total_w,
                        bounce_scale=bounce_scale,
                    )
                    proc.stdin.write(fr.tobytes())
            proc.stdin.close()
        except Exception:
            proc.kill()
            proc.wait(timeout=5)
            continue

        proc.wait(timeout=90)
        if proc.returncode == 0 and mov_path.exists() and mov_path.stat().st_size > 200:
            segments.append(
                SubtitleClipSegment(
                    file_path=mov_path,
                    start_t=tts_start,
                    end_t=tts_start + actual_dur,
                    y_pos=y_pos,
                )
            )

    return segments
