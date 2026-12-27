"""Phòng Studio Edit chuyên biệt cho Muse AI (Douyin -> TikTok 1080x1920):
- Giữ video gốc sạch không watermark, hỗ trợ cắt cảnh / tốc độ / zoom nhẹ / xóa metadata.
- Che chữ cháy gốc tự động bằng OCR row-by-row (bo tròn nền trắng chữ đen mặc định, chỉnh thoải mái qua JSON).
- Đủ 6 Persona giọng đọc tiếng Việt giống hệt Threads (Edge-TTS + gTTS) + mix_rule + no_tts + gán giọng từng câu.
- Đồng bộ dubbing khớp từng mốc giây (smart atempo fit_window) + Auto-Ducking BGM + SFX + chuẩn -14 LUFS TikTok.
- Phụ đề tiếng Việt động chống trùng/chồng hộp OCR + tùy chọn Banner tiêu đề ghim trên đầu & badge tập.
"""

from __future__ import annotations

import array
import asyncio
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import socket
import ssl
import subprocess
import time
from typing import Any, Optional
import unicodedata
import wave

from PIL import Image, ImageColor, ImageDraw

from .ocr_mask import (
    DEFAULT_TEXTBOX_STYLE,
    _draw_rounded_textbox_on_image,
    _load_font,
    _parse_rgba,
    _probe_video_geometry,
    _split_text_across_rows,
    _wrap_text_lines,
    detect_burned_text_mask,
    merge_textbox_style,
    resolve_temporal_overlaps,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
ASSETS_DIR = REPO_ROOT / "assets"

# Đủ 6 Persona giọng đọc Tiếng Việt giống hệt Su Studio Threads (100% miễn phí)
STUDIO_VOICE_PERSONAS: dict[str, dict[str, Any]] = {
    "nam_hong_bien": {
        "id": "nam_hong_bien",
        "label": "Thanh Niên Hóng Biến",
        "engine": "edge",
        "edge_voice": "vi-VN-NamMinhNeural",
        "rate_offset_pct": 2,
        "pitch": "+0Hz",
    },
    "nu_ke_chuyen": {
        "id": "nu_ke_chuyen",
        "label": "Chị Đẹp Kể Phốt",
        "engine": "edge",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "rate_offset_pct": 0,
        "pitch": "+0Hz",
    },
    "chi_google_speed": {
        "id": "chi_google_speed",
        "label": "Chị Google Vô Tri (Pitch 1.30 · Speed 1.35)",
        "engine": "gtts",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "rate_offset_pct": 4,
        "pitch": "+0Hz",
        "pitch_mult": 1.30,
        "default_speed": 1.35,
    },
    "ba_hang_xom": {
        "id": "ba_hang_xom",
        "label": "Bà Hàng Xóm Xéo Xắt",
        "engine": "edge",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "rate_offset_pct": 4,
        "pitch": "+3Hz",
    },
    "khua_tau_hai": {
        "id": "khua_tau_hai",
        "label": "Khứa Tấu Hài Nhây",
        "engine": "edge",
        "edge_voice": "vi-VN-NamMinhNeural",
        "rate_offset_pct": 6,
        "pitch": "+3Hz",
    },
    "ong_chu_tram_cam": {
        "id": "ong_chu_tram_cam",
        "label": "Ông Chú Bất Lực",
        "engine": "edge",
        "edge_voice": "vi-VN-NamMinhNeural",
        "rate_offset_pct": -4,
        "pitch": "-3Hz",
    },
}

_VOICE_ALIASES: dict[str, str] = {
    "mix_rule": "mix_rule",
    "mix": "mix_rule",
    "random": "mix_rule",
    "auto": "mix_rule",
    "no_tts": "no_tts",
    "off": "no_tts",
    "mute": "no_tts",
    "none": "no_tts",
    "tat_giong": "no_tts",
    "nam_hong_bien": "nam_hong_bien",
    "thanh_nien_hong_bien": "nam_hong_bien",
    "thanh_nien": "nam_hong_bien",
    "hong_bien": "nam_hong_bien",
    "nam_minh": "nam_hong_bien",
    "nam": "nam_hong_bien",
    "nu_ke_chuyen": "nu_ke_chuyen",
    "chi_dep_ke_phot": "nu_ke_chuyen",
    "chi_dep": "nu_ke_chuyen",
    "hoai_my": "nu_ke_chuyen",
    "nu": "nu_ke_chuyen",
    "chi_google_speed": "chi_google_speed",
    "chi_google": "chi_google_speed",
    "google": "chi_google_speed",
    "chi_google_vo_tri": "chi_google_speed",
    "ba_hang_xom": "ba_hang_xom",
    "ba_hang_xom_xeo_xat": "ba_hang_xom",
    "hang_xom": "ba_hang_xom",
    "xeo_xat": "ba_hang_xom",
    "khua_tau_hai": "khua_tau_hai",
    "khua_tau_hai_nhay": "khua_tau_hai",
    "tau_hai": "khua_tau_hai",
    "ong_chu_tram_cam": "ong_chu_tram_cam",
    "ong_chu_bat_luc": "ong_chu_tram_cam",
    "ong_chu": "ong_chu_tram_cam",
    "bat_luc": "ong_chu_tram_cam",
    "tram_cam": "ong_chu_tram_cam",
}


def _strip_accents(text: str) -> str:
    s = unicodedata.normalize("NFD", text or "")
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return s.replace("đ", "d").replace("Đ", "D")


def normalize_studio_voice(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    s = str(raw).strip()
    if s in ("vi-VN-NamMinhNeural", "vi-VN-HoaiMyNeural"):
        return "nam_hong_bien" if "NamMinh" in s else "nu_ke_chuyen"
    cleaned = re.sub(r"[^a-z0-9_]", "", re.sub(r"[\s\-]+", "_", _strip_accents(s).lower())).strip("_")
    return _VOICE_ALIASES.get(cleaned) or (cleaned if cleaned in STUDIO_VOICE_PERSONAS else None)


def _list_audio_assets(subdir: str) -> list[dict[str, str]]:
    root = ASSETS_DIR / subdir
    if not root.exists():
        return []
    items: list[dict[str, str]] = []
    for fp in sorted(root.rglob("*")):
        if fp.is_file() and fp.suffix.lower() in {".mp3", ".wav", ".m4a", ".ogg"}:
            rel = fp.relative_to(root).with_suffix("").as_posix()
            items.append({"id": fp.stem, "rel": rel, "path": str(fp)})
    return items


def _resolve_asset_file(subdir: str, query: Optional[str]) -> Optional[Path]:
    if not query:
        return None
    q = str(query).strip()
    p = Path(q)
    if p.is_file():
        return p
    ql = q.lower().removesuffix(".mp3").removesuffix(".wav")
    for item in _list_audio_assets(subdir):
        if item["id"].lower() == ql or item["rel"].lower() == ql or ql in item["rel"].lower():
            return Path(item["path"])
    return None


def get_studio_catalog() -> dict[str, Any]:
    """Danh mục đầy đủ giọng đọc (giống Threads), font, nhạc nền và SFX cho Muse AI chọn khi dựng JSON."""
    fonts_dir = ASSETS_DIR / "fonts"
    fonts = sorted(fp.stem for fp in fonts_dir.glob("*.ttf")) if fonts_dir.exists() else []
    return {
        "voices": [
            {"id": vid, "label": info["label"], "engine": info["engine"]}
            for vid, info in STUDIO_VOICE_PERSONAS.items()
        ]
        + [
            {"id": "mix_rule", "label": "Mix Random Có Quy Luật (đổi giọng mượt từng câu)", "engine": "mix"},
            {"id": "no_tts", "label": "Tắt giọng (Chỉ giữ tiếng gốc / BGM / SFX)", "engine": "none"},
        ],
        "fonts": fonts,
        "bgm_tracks": [x["rel"] for x in _list_audio_assets("bgm")],
        "sfx_list": [x["rel"] for x in _list_audio_assets("sfx")],
        "default_ocr_style": dict(DEFAULT_TEXTBOX_STYLE),
    }


def _parse_srt_file(srt_path: Path) -> list[dict[str, Any]]:
    """Đọc file SRT thành danh sách cues [{id, start, end, text_vi}]."""
    if not srt_path.exists():
        return []
    raw = srt_path.read_text(encoding="utf-8", errors="ignore")
    blocks = re.split(r"\r?\n\r?\n+", raw.strip())
    cues: list[dict[str, Any]] = []
    ts_re = re.compile(
        r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})"
    )
    for idx, blk in enumerate(blocks, start=1):
        lines = [ln.strip() for ln in blk.splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        m = ts_re.search(lines[1]) or ts_re.search(lines[0])
        if not m:
            continue
        h1, m1, s1, ms1, h2, m2, s2, ms2 = (int(x) for x in m.groups())
        start_s = round(h1 * 3600 + m1 * 60 + s1 + ms1 / 1000.0, 3)
        end_s = round(h2 * 3600 + m2 * 60 + s2 + ms2 / 1000.0, 3)
        text_start = 2 if ts_re.search(lines[1]) else 1
        txt = " ".join(lines[text_start:]).strip()
        if txt:
            cues.append({"id": idx, "start": start_s, "end": end_s, "text_vi": txt, "voice": None, "sfx": None})
    return cues


def build_default_edit_spec(
    *,
    bundle_dir: Path,
    video_path: Optional[Path] = None,
    target_label: str = "",
    overrides: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Khởi tạo edit_spec.json chuẩn phòng dựng từ bundle ready_for_dub (tự nạp sẵn OCR, SRT, BGM)."""
    src_mp4 = video_path or (bundle_dir / "source.mp4")
    if not src_mp4.exists():
        raise FileNotFoundError(f"Không tìm thấy video gốc tại {src_mp4}")

    meta: dict[str, Any] = {}
    meta_path = bundle_dir / "meta.json"
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            meta = {}

    ocr_data: dict[str, Any] = {}
    ocr_path = bundle_dir / "ocr_mask.json"
    if ocr_path.exists():
        try:
            ocr_data = json.loads(ocr_path.read_text(encoding="utf-8"))
        except Exception:
            ocr_data = {}

    cues: list[dict[str, Any]] = []
    srt_vi = bundle_dir / "script_vi.srt"
    if srt_vi.exists():
        cues = _parse_srt_file(srt_vi)
    elif isinstance(meta.get("segments"), list):
        for seg in meta["segments"]:
            txt = str(seg.get("text_vi") or seg.get("text_zh") or "").strip()
            if txt:
                cues.append(
                    {
                        "id": seg.get("id"),
                        "start": round(float(seg.get("start", 0.0)), 3),
                        "end": round(float(seg.get("end", 0.0)), 3),
                        "text_vi": txt,
                        "voice": None,
                        "sfx": None,
                    }
                )

    # Tính transform sơ bộ từ video gốc -> 1080x1920 để pre-convert toàn bộ gợi ý OCR sang tọa độ đầu ra 1080x1920 dễ chỉnh tay!
    src_w, src_h, _ = _probe_video_geometry(src_mp4)
    init_tf = _compute_canvas_transform(src_w, src_h, 1080, 1920, fit_mode="preserve", zoom=1.0)
    default_ocr_style = merge_textbox_style(
        ocr_data.get("textbox_style") if isinstance(ocr_data.get("textbox_style"), dict) else None
    )

    def _to_editable_box(raw_b: dict[str, Any], *, extra_pad_x: int = 32, extra_pad_y: int = 10) -> dict[str, Any]:
        tb = _transform_box_to_canvas({**raw_b, "coord_space": "source"}, init_tf)
        ow, oh = int(init_tf["out_w"]), int(init_tf["out_h"])
        # Bù dư lề ngang & dọc trên khung 1080x1920 để che kín 100% viền/bóng chữ Trung hai bên
        x1 = max(16, int(tb["x"]) - extra_pad_x)
        x2 = min(ow - 16, int(tb["x2"]) + extra_pad_x)
        y1 = max(0, int(tb["y"]) - extra_pad_y)
        y2 = min(oh, int(tb["y2"]) + extra_pad_y)
        return {
            "enabled": True,
            "coord_space": "output",
            "x": x1,
            "y": y1,
            "w": max(80, x2 - x1),
            "h": max(48, y2 - y1),
            "font_size": int(default_ocr_style.get("font_size") or 36),
            "wrap": bool(default_ocr_style.get("wrap", False)),
            "auto_expand_width": bool(default_ocr_style.get("auto_expand_width", True)),
            "text_vi": str(raw_b.get("text_vi") or ""),
            "source_text": str(raw_b.get("source_text") or ""),
        }

    def _merge_editable_boxes_to_one(boxes: list[dict[str, Any]]) -> dict[str, Any]:
        """Gộp các mảnh OCR cùng 1 câu thành ĐÚNG 1 khung chữ duy nhất (tránh tách 1 câu thành 2 hộp 2 cỡ chữ)."""
        if len(boxes) == 1:
            return boxes[0]
        # Ưu tiên giữ các mảnh nằm trên dải phụ đề chính (gần hộp rộng nhất) để tránh kéo hộp lên góc UI
        primary = max(boxes, key=lambda b: int(b["w"]))
        p_cy = primary["y"] + primary["h"] / 2.0
        same_band = [
            b for b in boxes
            if abs((b["y"] + b["h"] / 2.0) - p_cy) <= max(140.0, primary["h"] * 2.4)
        ] or [primary]
        x1 = min(int(b["x"]) for b in same_band)
        y1 = min(int(b["y"]) for b in same_band)
        x2 = max(int(b["x"]) + int(b["w"]) for b in same_band)
        y2 = max(int(b["y"]) + int(b["h"]) for b in same_band)
        src_joined = " ".join(str(b.get("source_text") or "").strip() for b in same_band if str(b.get("source_text") or "").strip())
        return {
            **primary,
            "x": x1,
            "y": y1,
            "w": max(80, x2 - x1),
            "h": max(48, y2 - y1),
            "source_text": src_joined,
        }

    # Gợi ý OCR ban đầu: luôn tạo ĐÚNG 1 hộp `cue["box"]` thống nhất cho mỗi câu (tắt bằng `box: null` hoặc `box.enabled: false`!)
    ocr_per_cue_raw = list(ocr_data.get("per_cue_boxes") or [])
    ocr_by_id = {c.get("id"): c for c in ocr_per_cue_raw}
    fallback_sub_zone = ocr_data.get("subtitle_zone_box") if isinstance(ocr_data.get("subtitle_zone_box"), dict) else None

    for idx, cue in enumerate(cues):
        matched = ocr_by_id.get(cue.get("id")) or (ocr_per_cue_raw[idx] if idx < len(ocr_per_cue_raw) else None)
        raw_list = (
            (matched.get("cover_boxes") or ([matched["cover_box"]] if matched.get("cover_box") else []))
            if isinstance(matched, dict)
            else []
        )
        if raw_list:
            editable_boxes = [_to_editable_box(b) for b in raw_list if isinstance(b, dict)]
            if editable_boxes:
                cue["box"] = _merge_editable_boxes_to_one(editable_boxes)
        elif fallback_sub_zone:
            cue["box"] = _to_editable_box(fallback_sub_zone)
        else:
            cue.setdefault("box", None)

    # Khởi tạo Lớp 1 (Hướng A): Danh sách vùng làm mờ riêng cho chữ cháy tiếng Trung trong dải Y* (không đụng chữ bao bì)
    raw_blur_spans = list(ocr_data.get("chinese_blur_spans") or [])
    editable_blur_spans: list[dict[str, Any]] = []
    for sp in raw_blur_spans:
        if not isinstance(sp, dict):
            continue
        tb = _transform_box_to_canvas({**sp, "coord_space": "source"}, init_tf)
        editable_blur_spans.append(
            {
                "coord_space": "output",
                "start": round(float(sp.get("start", 0.0)), 3),
                "end": round(float(sp.get("end", 0.0)), 3),
                "x": int(tb["x"]),
                "y": int(tb["y"]),
                "w": max(16, int(tb["w"])),
                "h": max(16, int(tb["h"])),
                "source_text": str(sp.get("source_text") or ""),
            }
        )

    # Không bật sẵn static_boxes khi đã có cues[].box để tránh đè hộp tĩnh ngoài ý muốn khi tắt hộp từng câu
    editable_static_boxes: list[dict[str, Any]] = []

    bgm_wav = bundle_dir / "bgm.wav"
    spec: dict[str, Any] = {
        "version": "1.2",
        "target": target_label or str(meta.get("short_code") or bundle_dir.name),
        "source_video": str(src_mp4),
        "bgm_wav": str(bgm_wav) if bgm_wav.exists() else None,
        "output": {
            "width": 1080,
            "height": 1920,
            "fps": 30,
            "fit_mode": "preserve",       # preserve | cover | contain_blur
            "zoom_factor": 1.0,           # 1.0 = giữ nguyên 100%, 1.03 = zoom nhẹ 3% chống reup
            "speed": 1.0,                 # 1.0..1.35
            "strip_metadata": True,       # Xóa sạch metadata gốc Douyin
            "color_eq": None,             # Tùy chọn {"brightness":0.02,"contrast":1.04,"saturation":1.05}
        },
        "clips": [],                      # [] = giữ trọn video gốc; hoặc [{"start":0,"end":58,"speed":1.05}]
        "voice": {
            "mode": "chi_google_speed",   # Mặc định Chị Google chìa (pitch 1.30 · speed 1.35); đổi sang 6 persona + mix_rule + no_tts tùy ý
            "allowed_voices": [],
            "speed": 1.35,                # Hệ số tốc độ nói mặc định 1.35x chuẩn TikTok
            "pitch": 1.30,                # Cao độ giọng mặc định 1.30 (chỉnh 0.75..1.60; 1.0 là giọng gốc)
            "max_fit_atempo": 1.45,       # Tự nén tempo vừa khít mốc giây gốc
            "volume": 1.0,
            "sync_mode": "fit_window",    # fit_window | sequential
        },
        "audio": {
            "use_demucs_bgm": bgm_wav.exists(),
            "original_volume": 0.35,      # Giữ tiếng hiện trường / BGM gốc (tự duck khi giọng Việt nói)
            "ducking_enabled": True,
            "ducking_ratio": 6.0,
            "bgm_track": None,            # Tên track trong assets/bgm/ (vd "wii_shop_chill_story")
            "bgm_volume": 0.14,
            "bgm_start_sec": 0.0,
            "normalize_lufs": -14.0,
            "sfx_events": [],             # [{"at": 0.3, "sfx": "memes/vine_boom", "volume": 0.55}]
        },
        "ocr_mask": {
            "enabled": True,              # Kiến trúc 2 lớp (Hướng A): Lớp 1 làm mờ chữ Trung + Lớp 2 hộp Việt ôm sát chữ
            "mode": "auto",               # auto | custom | off
            "style": default_ocr_style,
            "blur_chinese_layer": {
                "enabled": True,          # Lớp 1: làm mờ mịn đúng dải chữ Trung phụ đề (không chạm bao bì phía trên)
                "blur_strength": 14,
                "spans": editable_blur_spans,
            },
            "split_long_cues": True,      # Tự tách câu tiếng Việt dài theo thời gian (TTS vẫn đọc nguyên câu mượt!)
            "max_chars_per_cue": 38,      # Trần ký tự mỗi nhịp hiển thị để giữ cỡ chữ to rõ 42px
            "max_width_pct": 0.86,        # Trần chiều rộng hộp Việt (không bao giờ kéo tràn 100% khung)
            "tight_width": True,          # Hộp tiếng Việt LUÔN ôm sát độ rộng chữ Việt, không kéo dài trắng thừa
            "global_optimize": {
                "enabled": False,         # Bật true (hoặc cờ --optimize-boxes) để đồng bộ cỡ chữ 42px, độ cao, trục Y & màu toàn video
                "uniform_font_size": True,
                "font_size": 42,
                "auto_fit_global_font": False,  # KHÔNG tự ép nhỏ cỡ chữ xuống 22px -> tách câu theo thời gian để giữ chữ to rõ!
                "split_long_cues": True,
                "max_chars_per_cue": 38,
                "max_width_pct": 0.86,
                "tight_width": True,      # Không optimize width -> ôm sát chữ Việt của từng nhịp!
                "uniform_height": True,
                "h": None,                # None = tự tính từ độ cao phụ đề chuẩn; hoặc ghi số px cố định (vd 78)
                "uniform_y": True,
                "y": None,                # None = tự lấy trung vị trục Y phụ đề; hoặc ghi số px cố định (vd 1440)
                "lock_width": False,      # Chỉ khóa chiều rộng cố định khi biên tập chủ động bật true
                "w": None,
                "uniform_colors": True,
                "bg_color": str(default_ocr_style.get("bg_color") or "#F9DD4A"),
                "bg_opacity": float(default_ocr_style.get("bg_opacity", 1.0)),
                "text_color": str(default_ocr_style.get("text_color") or "#000000"),
                "border_radius_px": int(default_ocr_style.get("border_radius_px", 14)),
                "wrap": False,
            },
            "static_boxes": editable_static_boxes,
            "per_cue_enabled": True,
            "per_cue_boxes": [],          # Hộp từng câu nằm trực tiếp tại cues[].box (1 nguồn sự thật duy nhất!)
        },
        "subtitles": {
            "enabled": True,
            "style": "pill",              # pill (bo tròn vàng chữ đen) | stroke (trắng viền đen) | box_dark
            "bg_color": "#F9DD4A",
            "bg_opacity": 0.98,
            "text_color": "#000000",
            "border_radius_px": 16,
            "font_family": "BeVietnamPro-ExtraBold",
            "font_size": 40,              # Cỡ chữ cố định đồng đều mọi câu
            "wrap": False,                # False = giữ 1 dòng gọn (tự mở rộng hộp nếu cần); True = cho phép xuống dòng
            "y_pct": 0.78,
            "max_width_pct": 0.90,
            "avoid_duplicate_when_ocr_active": True,
        },
        "header_banner": {
            "enabled": False,             # Mặc định TẮT để giữ khung video gốc sạch; bật true khi muốn tiêu đề ghim
            "title": str(meta.get("summary_vi") or meta.get("title") or "").strip()[:90],
            "badge": "",
            "bg_color": "#FFFFFF",
            "text_color": "#111827",
            "badge_bg_color": "#EF4444",
            "badge_text_color": "#FFFFFF",
            "y_pct": 0.075,
            "border_radius_px": 18,
            "font_family": "BeVietnamPro-Black",
            "font_size": 42,
        },
        "watermark": {
            "enabled": False,             # KHÔNG gắn watermark gốc; chỉ bật nếu gắn tên kênh TikTok của chủ kênh
            "text": "",
            "position": "top_right",
            "opacity": 0.45,
        },
        "cues": cues,
    }
    if isinstance(overrides, dict):
        _deep_merge_dict(spec, overrides)
    return spec


def _deep_merge_dict(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _deep_merge_dict(base[k], v)
        else:
            base[k] = v
    return base


def _resolve_cue_voice_id(
    cue_voice: Optional[str],
    *,
    mode: str,
    allowed_voices: list[str],
    cue_idx: int,
    prev_voice: Optional[str],
    rng: random.Random,
) -> str:
    explicit = normalize_studio_voice(cue_voice)
    if explicit in STUDIO_VOICE_PERSONAS or explicit == "no_tts":
        return explicit

    norm_mode = normalize_studio_voice(mode) or "nam_hong_bien"
    if norm_mode == "no_tts":
        return "no_tts"
    if norm_mode in STUDIO_VOICE_PERSONAS:
        return norm_mode

    pool = [v for v in (normalize_studio_voice(x) for x in allowed_voices) if v in STUDIO_VOICE_PERSONAS]
    if not pool:
        pool = list(STUDIO_VOICE_PERSONAS.keys())
    candidates = [v for v in pool if v != prev_voice] or pool
    return candidates[cue_idx % len(candidates)] if len(candidates) <= 2 else rng.choice(candidates)


def _format_atempo_chain(factor: float) -> str:
    """Tạo chuỗi filter atempo hợp lệ cho FFmpeg (mỗi mắt xích trong [0.5, 2.0])."""
    f = max(0.5, min(4.0, float(factor)))
    parts: list[str] = []
    while f > 2.0:
        parts.append("atempo=2.0")
        f /= 2.0
    while f < 0.5:
        parts.append("atempo=0.5")
        f /= 0.5
    parts.append(f"atempo={f:.4f}")
    return ",".join(parts)


def _build_edge_tts_ssl_context() -> ssl.SSLContext:
    """Tạo SSLContext chuẩn kết hợp kho chứng chỉ hệ thống + proxy CA bundle (fix lỗi certifi bỏ qua CA của proxy VM)."""
    ctx = ssl.create_default_context()
    ca_candidates = [
        os.getenv("SSL_CERT_FILE"),
        os.getenv("REQUESTS_CA_BUNDLE"),
        os.getenv("CURL_CA_BUNDLE"),
        os.getenv("NODE_EXTRA_CA_CERTS"),
        "/etc/ssl/certs/ca-certificates.crt",
        "/etc/pki/tls/certs/ca-bundle.crt",
        "/etc/ssl/cert.pem",
    ]
    try:
        import certifi  # type: ignore

        ca_candidates.append(certifi.where())
    except Exception:
        pass
    for ca_file in ca_candidates:
        if ca_file and Path(ca_file).is_file():
            try:
                ctx.load_verify_locations(cafile=ca_file)
            except Exception:
                continue
    return ctx


def _detect_proxy_url() -> Optional[str]:
    for key in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        val = (os.getenv(key) or "").strip()
        if val:
            return val
    return None


def run_edge_tts_to_file(
    text: str,
    out_mp3: Path,
    *,
    voice: str,
    rate: str = "+0%",
    pitch: str = "+0Hz",
) -> Path:
    """Chạy Edge-TTS chịu lỗi SSL/proxy trên VM (nạp system CA bundle + IPv4 + thử qua proxy rồi thử direct)."""
    import aiohttp  # type: ignore
    import edge_tts  # type: ignore
    import edge_tts.communicate as edge_comm  # type: ignore

    clean_text = " ".join(str(text or "").split())
    ssl_ctx = _build_edge_tts_ssl_context()
    env_proxy = _detect_proxy_url()

    # Thử 1: qua proxy env (nếu có) với system CA bundle; Thử 2: kết nối trực tiếp không proxy (phòng proxy chặn wss://)
    proxy_attempts: list[Optional[str]] = [env_proxy, None] if env_proxy else [None]
    last_err: Optional[Exception] = None

    edge_comm.SSL_CTX = ssl_ctx
    for proxy_url in proxy_attempts:
        for attempt in range(4):
            try:
                async def _save(px: Optional[str]) -> None:
                    connector = aiohttp.TCPConnector(family=socket.AF_INET, ssl=ssl_ctx)
                    try:
                        comm = edge_tts.Communicate(
                            clean_text,
                            voice=voice,
                            rate=rate,
                            pitch=pitch,
                            connector=connector,
                            proxy=px,
                            connect_timeout=8,
                            receive_timeout=14,
                        )
                        await asyncio.wait_for(comm.save(str(out_mp3)), timeout=16.0)
                    finally:
                        await connector.close()

                asyncio.run(_save(proxy_url))
                if out_mp3.exists() and out_mp3.stat().st_size > 200:
                    return out_mp3
            except Exception as exc:
                last_err = exc
                err_low = str(exc).lower()
                is_transient = any(
                    tok in err_low
                    for tok in ("429", "too many", "rate", "1006", "timeout", "timed out", "closed", "reset")
                )
                if is_transient and attempt < 3:
                    time.sleep(0.8 * (2 ** attempt))
                    continue
                break

    raise RuntimeError(f"Edge-TTS lỗi kết nối ({voice}): {last_err}")


def _norm_tts_match(s: str) -> str:
    return re.sub(r"[^\w]", "", str(s or "").lower())


def _batch_synthesize_edge_cues(
    jobs: list[tuple[int, str, str]],
    *,
    tmp_dir: Path,
    speed_mult: float,
    cache_dir: Optional[Path] = None,
    batch_size: int = 12,
    max_batch_chars: int = 900,
) -> dict[int, Path]:
    """Gộp 15–22 câu cùng giọng Edge-TTS vào 1 lần gọi WebSocket duy nhất bằng SentenceBoundary -> cắt thẳng WAV từng câu.

    Giảm ~95% số kết nối Edge-TTS (172 câu chỉ tốn ~8 lượt gọi thay vì 172 lượt), tránh bị Microsoft chặn 1006/429
    và tự lưu từng câu vào tts_cache/ để lần render sau đạt 100% cache hit!
    """
    import aiohttp  # type: ignore
    import edge_tts  # type: ignore
    import edge_tts.communicate as edge_comm  # type: ignore

    results: dict[int, Path] = {}
    if not jobs:
        return results

    # Nhóm theo voice_id (chỉ áp dụng cho các persona dùng engine == "edge")
    by_voice: dict[str, list[tuple[int, str]]] = {}
    for j_idx, j_txt, j_vid in jobs:
        persona = STUDIO_VOICE_PERSONAS.get(j_vid)
        if not persona or persona.get("engine") != "edge":
            continue
        by_voice.setdefault(j_vid, []).append((j_idx, " ".join(str(j_txt or "").split())))

    ssl_ctx = _build_edge_tts_ssl_context()
    edge_comm.SSL_CTX = ssl_ctx
    env_proxy = _detect_proxy_url()
    proxy_attempts: list[Optional[str]] = [env_proxy, None] if env_proxy else [None]

    for voice_id, items in by_voice.items():
        persona = STUDIO_VOICE_PERSONAS[voice_id]
        base_pct = int(persona.get("rate_offset_pct", 0))
        extra_pct = int(round((float(speed_mult) - 1.0) * 100))
        total_pct = max(-35, min(60, base_pct + extra_pct))
        rate_str = f"{total_pct:+d}%"
        pitch_str = str(persona.get("pitch") or "+0Hz")
        edge_voice = str(persona.get("edge_voice") or "vi-VN-NamMinhNeural")

        # Chia nhóm theo batch_size và max_batch_chars
        batches: list[list[tuple[int, str]]] = []
        cur_b: list[tuple[int, str]] = []
        cur_chars = 0
        for item in items:
            if cur_b and (len(cur_b) >= batch_size or cur_chars + len(item[1]) > max_batch_chars):
                batches.append(cur_b)
                cur_b = []
                cur_chars = 0
            cur_b.append(item)
            cur_chars += len(item[1]) + 2
        if cur_b:
            batches.append(cur_b)

        consecutive_batch_fails = 0
        for b_num, batch in enumerate(batches):
            if consecutive_batch_fails >= 2:
                # Server Microsoft Edge-TTS đang chặn/lag -> dừng sớm batch để không treo nhiều phút
                break
            # Đảm bảo mỗi câu kết thúc bằng dấu chấm/hỏi/than để Edge-TTS luôn phát SentenceBoundary rõ ràng
            prepped_texts: list[str] = []
            for _, raw_t in batch:
                t = raw_t.rstrip()
                if t.endswith((",", ";", ":", "—", "–")):
                    t = t[:-1].rstrip() + "."
                elif not t.endswith((".", "!", "?", "…")):
                    t = t + "."
                prepped_texts.append(t)
            joined = "\n".join(prepped_texts)

            batch_mp3 = tmp_dir / f"edge_batch_{voice_id}_{b_num:03d}.mp3"
            batch_wav = tmp_dir / f"edge_batch_{voice_id}_{b_num:03d}.wav"
            bounds: list[tuple[float, float, str]] = []
            ok_batch = False

            for proxy_url in proxy_attempts:
                for attempt in range(2):
                    try:
                        async def _run_batch(px: Optional[str]) -> tuple[bytes, list[tuple[float, float, str]]]:
                            connector = aiohttp.TCPConnector(family=socket.AF_INET, ssl=ssl_ctx)
                            buf = bytearray()
                            b_list: list[tuple[float, float, str]] = []
                            try:
                                comm = edge_tts.Communicate(
                                    joined,
                                    voice=edge_voice,
                                    rate=rate_str,
                                    pitch=pitch_str,
                                    boundary="SentenceBoundary",
                                    connector=connector,
                                    proxy=px,
                                    connect_timeout=8,
                                    receive_timeout=18,
                                )
                                async for chunk in comm.stream():
                                    if chunk["type"] == "audio":
                                        buf.extend(chunk["data"])
                                    elif chunk["type"] == "SentenceBoundary":
                                        b_list.append(
                                            (
                                                float(chunk["offset"]) / 1e7,
                                                float(chunk["duration"]) / 1e7,
                                                str(chunk.get("text") or ""),
                                            )
                                        )
                            finally:
                                await connector.close()
                            return bytes(buf), b_list

                        raw_audio, bounds = asyncio.run(asyncio.wait_for(_run_batch(proxy_url), timeout=20.0))
                        if len(raw_audio) > 500 and bounds:
                            batch_mp3.write_bytes(raw_audio)
                            ok_batch = True
                            break
                    except Exception:
                        if attempt < 1:
                            time.sleep(1.0)
                            continue
                        break
                if ok_batch:
                    break

            if not ok_batch or not batch_mp3.exists():
                consecutive_batch_fails += 1
                continue
            consecutive_batch_fails = 0

            # Giải mã cả lô MP3 -> 1 file WAV 44.1kHz stereo rồi cắt thẳng theo SentenceBoundary bằng Python (0ms/câu!)
            subprocess.run(
                [
                    "ffmpeg", "-y", "-i", str(batch_mp3),
                    "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le",
                    str(batch_wav),
                ],
                check=True,
                capture_output=True,
                timeout=60,
            )
            batch_mp3.unlink(missing_ok=True)

            with wave.open(str(batch_wav), "rb") as wf:
                sr = wf.getframerate() or 44100
                n_ch = wf.getnchannels()
                sw = wf.getsampwidth()
                total_frames = wf.getnframes()
                all_pcm = wf.readframes(total_frames)
            bytes_per_frame = n_ch * sw

            # Khớp từng câu trong batch với 1 hoặc nhiều SentenceBoundary liên tiếp
            bi = 0
            for (j_idx, orig_txt), prep_txt in zip(batch, prepped_texts):
                target_norm = _norm_tts_match(prep_txt)
                if not target_norm or bi >= len(bounds):
                    continue
                acc_norm = ""
                start_bi = bi
                end_bi = bi
                matched = False
                while bi < len(bounds):
                    acc_norm += _norm_tts_match(bounds[bi][2])
                    end_bi = bi
                    bi += 1
                    if acc_norm == target_norm:
                        matched = True
                        break
                    if len(acc_norm) >= len(target_norm) and (
                        target_norm in acc_norm or acc_norm.startswith(target_norm[: max(4, len(target_norm) - 2)])
                    ):
                        matched = True
                        break
                    if len(acc_norm) > len(target_norm) + 8:
                        break
                if not matched:
                    # Khôi phục con trỏ nếu lệch để câu này rơi về per-cue fallback an toàn
                    bi = start_bi
                    continue

                seg_start = max(0.0, bounds[start_bi][0] - 0.02)
                seg_end = bounds[end_bi][0] + bounds[end_bi][1] + 0.04
                if end_bi + 1 < len(bounds):
                    seg_end = min(seg_end, bounds[end_bi + 1][0])
                f0 = max(0, min(total_frames, int(round(seg_start * sr))))
                f1 = max(f0, min(total_frames, int(round(seg_end * sr))))
                if f1 - f0 < int(sr * 0.06):
                    continue

                cue_wav = tmp_dir / f"cue_{j_idx:03d}.wav"
                with wave.open(str(cue_wav), "wb") as out_wf:
                    out_wf.setnchannels(n_ch)
                    out_wf.setsampwidth(sw)
                    out_wf.setframerate(sr)
                    out_wf.writeframes(all_pcm[f0 * bytes_per_frame : f1 * bytes_per_frame])

                if _is_valid_cached_wav(cue_wav):
                    results[j_idx] = cue_wav
                    if cache_dir is not None:
                        cache_dir.mkdir(parents=True, exist_ok=True)
                        cpath = cache_dir / f"{tts_cache_key(orig_txt, voice_id, speed_mult)}.wav"
                        tmp_c = cpath.with_suffix(".wav.tmp")
                        shutil.copy2(cue_wav, tmp_c)
                        os.replace(tmp_c, cpath)

            batch_wav.unlink(missing_ok=True)
            if b_num + 1 < len(batches):
                time.sleep(0.8)

    return results


def _resolve_effective_pitch_mult(voice_id: str, pitch_mult: Optional[float] = None) -> float:
    persona = STUDIO_VOICE_PERSONAS.get(voice_id) or STUDIO_VOICE_PERSONAS["nam_hong_bien"]
    raw = pitch_mult if pitch_mult is not None else persona.get("pitch_mult", 1.0)
    try:
        val = float(raw)
    except (TypeError, ValueError):
        val = 1.0
    return max(0.75, min(1.60, val))


def tts_cache_key(
    text: str,
    voice_id: str,
    speed_mult: float = 1.15,
    pitch_mult: Optional[float] = None,
) -> str:
    """Sinh khóa SHA-256 ổn định cho từng câu thoại (đổi chữ/giọng/tốc độ/pitch mới gọi lại TTS; sửa textbox dùng lại 100% cache)."""
    persona = STUDIO_VOICE_PERSONAS.get(voice_id) or STUDIO_VOICE_PERSONAS["nam_hong_bien"]
    clean_text = " ".join(str(text or "").split())
    base_pct = int(persona.get("rate_offset_pct", 0))
    extra_pct = int(round((float(speed_mult) - 1.0) * 100))
    total_pct = max(-35, min(60, base_pct + extra_pct))
    eff_pitch = _resolve_effective_pitch_mult(voice_id, pitch_mult)
    payload: dict[str, Any] = {
        "v": 1,
        "text": clean_text,
        "voice_id": voice_id,
        "engine": str(persona.get("engine") or "edge"),
        "edge_voice": str(persona.get("edge_voice") or ""),
        "rate": f"{total_pct:+d}%",
        "pitch": str(persona.get("pitch") or "+0Hz"),
        "speed_mult": round(float(speed_mult), 3),
    }
    if abs(eff_pitch - 1.0) >= 0.01:
        payload["pitch_mult"] = round(eff_pitch, 3)
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:20]


def _is_valid_cached_wav(path: Path) -> bool:
    if not path.exists() or path.stat().st_size < 1000:
        return False
    try:
        return _wav_duration(path) > 0.05
    except Exception:
        return False


def _synthesize_cue_to_wav(
    text: str,
    voice_id: str,
    out_wav: Path,
    *,
    speed_mult: float = 1.15,
    pitch_mult: Optional[float] = None,
    warnings_out: Optional[list[str]] = None,
    cache_dir: Optional[Path] = None,
    force_refresh: bool = False,
) -> tuple[Path, bool]:
    """Sinh 1 câu thoại tiếng Việt ra WAV chuẩn 44.1kHz stereo (hỗ trợ nâng pitch chìa cho gTTS + cache SHA-256).

    Trả về `(out_wav, cache_hit)`.
    """
    eff_pitch = _resolve_effective_pitch_mult(voice_id, pitch_mult)
    cache_path: Optional[Path] = None
    if cache_dir is not None:
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache_path = cache_dir / f"{tts_cache_key(text, voice_id, speed_mult, eff_pitch)}.wav"
        if not force_refresh and _is_valid_cached_wav(cache_path):
            shutil.copy2(cache_path, out_wav)
            return out_wav, True

    persona = STUDIO_VOICE_PERSONAS.get(voice_id) or STUDIO_VOICE_PERSONAS["nam_hong_bien"]
    raw_mp3 = out_wav.with_suffix(".raw.mp3")
    engine = persona["engine"]
    clean_text = " ".join(str(text or "").split())

    def _run_edge() -> None:
        base_pct = int(persona.get("rate_offset_pct", 0))
        extra_pct = int(round((float(speed_mult) - 1.0) * 100))
        total_pct = max(-35, min(60, base_pct + extra_pct))
        rate_str = f"{total_pct:+d}%"
        pitch_str = str(persona.get("pitch") or "+0Hz")
        edge_voice = str(persona.get("edge_voice") or "vi-VN-NamMinhNeural")
        run_edge_tts_to_file(clean_text, raw_mp3, voice=edge_voice, rate=rate_str, pitch=pitch_str)

    def _run_gtts() -> None:
        from gtts import gTTS  # type: ignore

        last_err: Optional[Exception] = None
        for attempt in range(3):
            try:
                gTTS(text=clean_text, lang="vi", slow=False).save(str(raw_mp3))
                if raw_mp3.exists() and raw_mp3.stat().st_size > 200:
                    return
            except Exception as exc:
                last_err = exc
                err_low = str(exc).lower()
                if ("429" in err_low or "too many" in err_low) and attempt < 2:
                    time.sleep(2.0 * (2 ** attempt))
                    continue
                raise
        if last_err:
            raise last_err

    used_gtts = False
    if engine == "gtts":
        try:
            _run_gtts()
            used_gtts = True
        except Exception as exc:
            if warnings_out is not None:
                warnings_out.append(f"gTTS lỗi ({exc}) -> chuyển sang Edge-TTS")
            _run_edge()
    else:
        try:
            _run_edge()
        except Exception as exc:
            # Chỉ fallback gTTS sau khi đã thử đủ system CA + proxy + direct + retry 429
            if warnings_out is not None:
                warnings_out.append(f"Edge-TTS {voice_id} lỗi ({str(exc)[:140]}) -> fallback gTTS")
            _run_gtts()
            used_gtts = True

    # Chuẩn hóa sang WAV 44.1kHz stereo + nâng/hạ pitch mượt (asetrate + aresample + bù atempo giữ nguyên tốc độ!)
    af_parts: list[str] = []
    if abs(eff_pitch - 1.0) >= 0.01:
        shifted_sr = int(round(44100 * eff_pitch))
        target_tempo = (float(speed_mult) if used_gtts else 1.0) / eff_pitch
        af_parts.extend(
            [
                "aresample=44100",
                f"asetrate={shifted_sr}",
                "aresample=44100",
                _format_atempo_chain(target_tempo),
            ]
        )
    elif used_gtts and abs(float(speed_mult) - 1.0) >= 0.03:
        af_parts.append(_format_atempo_chain(float(speed_mult)))
    af_parts.append("silenceremove=start_periods=1:start_threshold=-45dB:stop_periods=-1:stop_duration=0.12:stop_threshold=-45dB")

    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(raw_mp3),
            "-af", ",".join(af_parts),
            "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le",
            str(out_wav),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    raw_mp3.unlink(missing_ok=True)

    # Chỉ ghi vào cache khi WAV hợp lệ VÀ đúng engine yêu cầu (KHÔNG làm bẩn cache giọng nam Edge-TTS bằng giọng fallback gTTS!)
    is_fallback_mismatch = (engine == "edge" and used_gtts) or (engine == "gtts" and not used_gtts)
    if cache_path is not None and not is_fallback_mismatch and _is_valid_cached_wav(out_wav):
        tmp_cache = cache_path.with_suffix(".wav.tmp")
        shutil.copy2(out_wav, tmp_cache)
        os.replace(tmp_cache, cache_path)

    return out_wav, False


def _wav_duration(wav_path: Path) -> float:
    with wave.open(str(wav_path), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate() or 44100
        return frames / float(rate)


def _stretch_wav_to_fit(src_wav: Path, dst_wav: Path, tempo: float) -> Path:
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(src_wav),
            "-af", _format_atempo_chain(tempo),
            "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le",
            str(dst_wav),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    return dst_wav


def assemble_pcm_timeline(
    events: list[tuple[float, Path, float]],
    *,
    total_duration: float,
    out_wav: Path,
    sample_rate: int = 44100,
) -> Path:
    """Ghép hàng trăm file WAV (thoại từng câu hoặc SFX) đúng mốc mili-giây bằng PCM buffer — siêu nhanh, 0 giới hạn FFmpeg."""
    total_frames = max(1, int(math.ceil(max(0.1, float(total_duration)) * sample_rate)))
    mix_buf = array.array("i", [0] * (total_frames * 2))

    for start_sec, wav_path, gain in events:
        if not wav_path.exists():
            continue
        with wave.open(str(wav_path), "rb") as wf:
            if wf.getframerate() != sample_rate or wf.getnchannels() != 2 or wf.getsampwidth() != 2:
                continue
            raw_bytes = wf.readframes(wf.getnframes())
        samples = array.array("h")
        samples.frombytes(raw_bytes)
        offset = max(0, int(round(float(start_sec) * sample_rate))) * 2
        g = float(gain)
        limit = min(len(samples), len(mix_buf) - offset)
        if limit <= 0:
            continue
        if abs(g - 1.0) < 1e-3:
            for i in range(limit):
                mix_buf[offset + i] += samples[i]
        else:
            for i in range(limit):
                mix_buf[offset + i] += int(samples[i] * g)

    clamped = array.array("h", (max(-32768, min(32767, v)) for v in mix_buf))
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(clamped.tobytes())
    return out_wav


def _prepare_video_base(
    src_mp4: Path,
    dst_mp4: Path,
    *,
    output_cfg: dict[str, Any],
    clips: list[dict[str, Any]],
) -> tuple[Path, float, dict[str, Any]]:
    """Chuẩn hóa video gốc sạch 1080x1920 (hỗ trợ cắt ghép clips, tốc độ, zoom nhẹ, chỉnh màu, xóa metadata)."""
    src_w, src_h, src_dur = _probe_video_geometry(src_mp4)
    out_w = int(output_cfg.get("width") or 1080)
    out_h = int(output_cfg.get("height") or 1920)
    fps = int(output_cfg.get("fps") or 30)
    fit_mode = str(output_cfg.get("fit_mode") or "preserve").lower()
    zoom = max(1.0, min(1.25, float(output_cfg.get("zoom_factor") or 1.0)))
    global_speed = max(0.5, min(2.0, float(output_cfg.get("speed") or 1.0)))
    color_eq = output_cfg.get("color_eq")

    # Tính transform để quy đổi tọa độ OCR từ khung gốc sang khung 1080x1920 chuẩn xác
    if fit_mode == "cover":
        scale_f = max(out_w / max(src_w, 1), out_h / max(src_h, 1)) * zoom
        scaled_w, scaled_h = src_w * scale_f, src_h * scale_f
        off_x = (out_w - scaled_w) / 2.0
        off_y = (out_h - scaled_h) / 2.0
        vf_scale = (
            f"scale={int(round(scaled_w))}:{int(round(scaled_h))}:flags=lanczos,"
            f"crop={out_w}:{out_h}"
        )
    elif fit_mode == "contain_blur":
        scale_f = min(out_w / max(src_w, 1), out_h / max(src_h, 1)) * zoom
        scaled_w = min(out_w, int(round(src_w * scale_f)))
        scaled_h = min(out_h, int(round(src_h * scale_f)))
        off_x = (out_w - scaled_w) / 2.0
        off_y = (out_h - scaled_h) / 2.0
        vf_scale = None  # Xử lý riêng qua split blur bên dưới
    else:
        # "preserve": giữ nguyên tỷ lệ khung gốc sạch (với video dọc 9:16 vừa khít 1080x1920)
        scale_f = min(out_w / max(src_w, 1), out_h / max(src_h, 1)) * zoom
        scaled_w = int(round(src_w * scale_f))
        scaled_h = int(round(src_h * scale_f))
        if scaled_w >= out_w and scaled_h >= out_h:
            off_x = (out_w - scaled_w) / 2.0
            off_y = (out_h - scaled_h) / 2.0
            vf_scale = f"scale={scaled_w}:{scaled_h}:flags=lanczos,crop={out_w}:{out_h}"
        else:
            off_x = (out_w - scaled_w) / 2.0
            off_y = (out_h - scaled_h) / 2.0
            vf_scale = (
                f"scale={scaled_w}:{scaled_h}:flags=lanczos,"
                f"pad={out_w}:{out_h}:(ow-iw)/2:(oh-ih)/2:black"
            )

    eq_filter = ""
    if isinstance(color_eq, dict):
        b = float(color_eq.get("brightness", 0.0))
        c = float(color_eq.get("contrast", 1.0))
        s = float(color_eq.get("saturation", 1.0))
        eq_filter = f",eq=brightness={b:.3f}:contrast={c:.3f}:saturation={s:.3f}"

    # Kiểm tra xem video gốc có audio stream không
    probe_a = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(src_mp4)],
        capture_output=True,
        text=True,
        timeout=15,
    )
    has_audio = bool((probe_a.stdout or "").strip())

    # Trường hợp cắt ghép nhiều đoạn `clips`
    valid_clips = [c for c in (clips or []) if float(c.get("end", 0)) > float(c.get("start", 0))]
    if valid_clips:
        fc_parts: list[str] = []
        concat_in: list[str] = []
        for idx, cl in enumerate(valid_clips):
            t0 = max(0.0, float(cl["start"]))
            t1 = float(cl["end"])
            spd = max(0.5, min(2.0, float(cl.get("speed") or global_speed)))
            fc_parts.append(f"[0:v]trim=start={t0:.3f}:end={t1:.3f},setpts=(PTS-STARTPTS)/{spd:.4f}[v{idx}]")
            if has_audio:
                fc_parts.append(
                    f"[0:a]atrim=start={t0:.3f}:end={t1:.3f},asetpts=PTS-STARTPTS,{_format_atempo_chain(spd)}[a{idx}]"
                )
                concat_in.append(f"[v{idx}][a{idx}]")
            else:
                concat_in.append(f"[v{idx}]")
        n = len(valid_clips)
        if has_audio:
            fc_parts.append(f"{''.join(concat_in)}concat=n={n}:v=1:a=1[vcat][acat]")
        else:
            fc_parts.append(f"{''.join(concat_in)}concat=n={n}:v=1:a=0[vcat]")

        if vf_scale is None:
            fc_parts.append(
                f"[vcat]split=2[bg][fg];"
                f"[bg]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,crop={out_w}:{out_h},boxblur=24:4[bgb];"
                f"[fg]scale={scaled_w}:{scaled_h}:flags=lanczos[fgs];"
                f"[bgb][fgs]overlay=(W-w)/2:(H-h)/2,fps={fps}{eq_filter},format=yuv420p[vout]"
            )
        else:
            fc_parts.append(f"[vcat]{vf_scale},fps={fps}{eq_filter},format=yuv420p[vout]")

        cmd = ["ffmpeg", "-y", "-i", str(src_mp4), "-filter_complex", ";".join(fc_parts), "-map", "[vout]"]
        if has_audio:
            cmd.extend(["-map", "[acat]", "-c:a", "aac", "-b:a", "192k"])
        else:
            cmd.append("-an")
        cmd.extend(["-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-map_metadata", "-1", str(dst_mp4)])
        subprocess.run(cmd, check=True, capture_output=True, timeout=360)
    else:
        pts_part = f"setpts=PTS/{global_speed:.4f}," if abs(global_speed - 1.0) > 1e-3 else ""
        if vf_scale is None:
            fc = (
                f"[0:v]{pts_part}split=2[bg][fg];"
                f"[bg]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,crop={out_w}:{out_h},boxblur=24:4[bgb];"
                f"[fg]scale={scaled_w}:{scaled_h}:flags=lanczos[fgs];"
                f"[bgb][fgs]overlay=(W-w)/2:(H-h)/2,fps={fps}{eq_filter},format=yuv420p[vout]"
            )
            cmd = ["ffmpeg", "-y", "-i", str(src_mp4), "-filter_complex", fc, "-map", "[vout]"]
        else:
            cmd = [
                "ffmpeg", "-y", "-i", str(src_mp4),
                "-map", "0:v:0",
                "-vf", f"{pts_part}{vf_scale},fps={fps}{eq_filter},format=yuv420p",
            ]
        if has_audio:
            if abs(global_speed - 1.0) > 1e-3:
                cmd.extend(["-map", "0:a", "-af", _format_atempo_chain(global_speed), "-c:a", "aac", "-b:a", "192k"])
            else:
                cmd.extend(["-map", "0:a", "-c:a", "aac", "-b:a", "192k"])
        else:
            cmd.append("-an")
        cmd.extend(["-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-map_metadata", "-1", str(dst_mp4)])
        subprocess.run(cmd, check=True, capture_output=True, timeout=360)

    _, _, new_dur = _probe_video_geometry(dst_mp4)
    transform = {
        "src_w": src_w,
        "src_h": src_h,
        "out_w": out_w,
        "out_h": out_h,
        "scale": scale_f,
        "off_x": off_x,
        "off_y": off_y,
        "has_audio": has_audio,
    }
    return dst_mp4, new_dur or src_dur, transform


def _compute_canvas_transform(
    src_w: int,
    src_h: int,
    out_w: int,
    out_h: int,
    *,
    fit_mode: str = "preserve",
    zoom: float = 1.0,
) -> dict[str, Any]:
    if fit_mode == "cover":
        scale_f = max(out_w / max(src_w, 1), out_h / max(src_h, 1)) * zoom
        scaled_w, scaled_h = src_w * scale_f, src_h * scale_f
    else:
        scale_f = min(out_w / max(src_w, 1), out_h / max(src_h, 1)) * zoom
        scaled_w, scaled_h = src_w * scale_f, src_h * scale_f
    return {
        "src_w": src_w,
        "src_h": src_h,
        "out_w": out_w,
        "out_h": out_h,
        "scale": scale_f,
        "off_x": (out_w - scaled_w) / 2.0,
        "off_y": (out_h - scaled_h) / 2.0,
    }


def _transform_box_to_canvas(box: dict[str, Any], tf: dict[str, Any]) -> dict[str, Any]:
    """Quy đổi tọa độ textbox sang khung 1080x1920 — hỗ trợ 3 kiểu: output px (chỉnh tay), pct (%), và source px (OCR gốc)."""
    ow = int(tf["out_w"])
    oh = int(tf["out_h"])
    coord_space = str(box.get("coord_space") or "").strip().lower()

    if coord_space == "pct" or ("x_pct" in box and "x" not in box):
        nx1 = max(0, min(ow - 2, int(round(float(box.get("x_pct", 0.08)) * ow))))
        ny1 = max(0, min(oh - 2, int(round(float(box.get("y_pct", 0.75)) * oh))))
        nw = max(2, int(round(float(box.get("w_pct", 0.84)) * ow)))
        nh = max(2, int(round(float(box.get("h_pct", 0.045)) * oh)))
        nx2 = min(ow, nx1 + nw)
        ny2 = min(oh, ny1 + nh)
    elif coord_space == "output":
        # Đã ở tọa độ khung đầu ra 1080x1920 do biên tập chỉnh tay -> TUYỆT ĐỐI không nhân scale lần 2!
        nx1 = max(0, min(ow - 2, int(round(float(box.get("x", 0))))))
        ny1 = max(0, min(oh - 2, int(round(float(box.get("y", 0))))))
        if "w" in box and box["w"] is not None:
            nx2 = max(nx1 + 2, min(ow, nx1 + int(round(float(box["w"])))))
        else:
            nx2 = max(nx1 + 2, min(ow, int(round(float(box.get("x2", nx1 + 200))))))
        if "h" in box and box["h"] is not None:
            ny2 = max(ny1 + 2, min(oh, ny1 + int(round(float(box["h"])))))
        else:
            ny2 = max(ny1 + 2, min(oh, int(round(float(box.get("y2", ny1 + 60))))))
    else:
        sc = float(tf["scale"])
        ox = float(tf["off_x"])
        oy = float(tf["off_y"])
        rx1 = float(box.get("x", 0))
        ry1 = float(box.get("y", 0))
        rx2 = float(box["x2"]) if "x2" in box and box["x2"] is not None else (rx1 + float(box.get("w", 200)))
        ry2 = float(box["y2"]) if "y2" in box and box["y2"] is not None else (ry1 + float(box.get("h", 60)))
        nx1 = max(0, min(ow - 2, int(round(rx1 * sc + ox))))
        ny1 = max(0, min(oh - 2, int(round(ry1 * sc + oy))))
        nx2 = max(nx1 + 2, min(ow, int(round(rx2 * sc + ox))))
        ny2 = max(ny1 + 2, min(oh, int(round(ry2 * sc + oy))))

    return {
        **box,
        "coord_space": "output",
        "x": nx1,
        "y": ny1,
        "x2": nx2,
        "y2": ny2,
        "w": nx2 - nx1,
        "h": ny2 - ny1,
    }


def _draw_header_banner(base: Image.Image, cfg: dict[str, Any]) -> Image.Image:
    if not cfg.get("enabled"):
        return base
    title = " ".join(str(cfg.get("title") or "").split())
    badge = " ".join(str(cfg.get("badge") or "").split())
    if not title and not badge:
        return base

    w, h = base.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    y_top = int(round(h * float(cfg.get("y_pct", 0.075))))
    max_w = int(round(w * 0.88))
    font_family = str(cfg.get("font_family") or "BeVietnamPro-Black")
    font_size = int(cfg.get("font_size") or 42)
    radius = int(cfg.get("border_radius_px") or 18)

    cur_y = y_top
    if badge:
        b_font = _load_font(font_family, max(20, int(font_size * 0.65)))
        btb = draw.textbbox((0, 0), badge, font=b_font)
        bw, bh = (btb[2] - btb[0]) + 32, (btb[3] - btb[1]) + 16
        bx1 = int((w - bw) / 2)
        draw.rounded_rectangle(
            [bx1, cur_y, bx1 + bw, cur_y + bh],
            radius=min(14, bh // 2),
            fill=_parse_rgba(str(cfg.get("badge_bg_color") or "#EF4444"), 1.0),
        )
        draw.text(
            (bx1 + 16 - btb[0], cur_y + 8 - btb[1]),
            badge,
            font=b_font,
            fill=_parse_rgba(str(cfg.get("badge_text_color") or "#FFFFFF"), 1.0),
        )
        cur_y += bh + 10

    if title:
        pad_x, pad_y = 26, 16
        inner_w = max_w - 2 * pad_x
        cur_sz = font_size
        font = _load_font(font_family, cur_sz)
        lines = _wrap_text_lines(draw, title, font, inner_w)
        while len(lines) > 3 and cur_sz > 22:
            cur_sz -= 2
            font = _load_font(font_family, cur_sz)
            lines = _wrap_text_lines(draw, title, font, inner_w)
        spacing = max(6, int(cur_sz * 0.24))
        bbs = [draw.textbbox((0, 0), ln, font=font) for ln in lines]
        max_lw = max((tb[2] - tb[0]) for tb in bbs)
        lhs = [tb[3] - tb[1] for tb in bbs]
        total_h = sum(lhs) + spacing * max(0, len(lines) - 1)
        box_w = min(max_w, max_lw + 2 * pad_x)
        box_h = total_h + 2 * pad_y
        x1 = int((w - box_w) / 2)
        draw.rounded_rectangle(
            [x1, cur_y, x1 + box_w, cur_y + box_h],
            radius=min(radius, box_h // 2),
            fill=_parse_rgba(str(cfg.get("bg_color") or "#FFFFFF"), 0.96),
        )
        ty_cur = cur_y + pad_y
        txt_rgba = _parse_rgba(str(cfg.get("text_color") or "#111827"), 1.0)
        for ln, tb, lh in zip(lines, bbs, lhs):
            lw = tb[2] - tb[0]
            draw.text((x1 + (box_w - lw) / 2 - tb[0], ty_cur - tb[1]), ln, font=font, fill=txt_rgba)
            ty_cur += lh + spacing

    return Image.alpha_composite(base, overlay)


def _draw_channel_watermark(base: Image.Image, cfg: dict[str, Any]) -> Image.Image:
    if not cfg.get("enabled"):
        return base
    text = str(cfg.get("text") or "").strip()
    if not text:
        return base
    w, h = base.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    font = _load_font("BeVietnamPro-ExtraBold", 26)
    tb = draw.textbbox((0, 0), text, font=font)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    pos = str(cfg.get("position") or "top_right").lower()
    margin = 36
    x = margin if "left" in pos else (w - tw - margin)
    y = (h - th - 140) if "bottom" in pos else 56
    alpha = max(0.1, min(1.0, float(cfg.get("opacity", 0.45))))
    draw.text((x + 2, y + 2), text, font=font, fill=(0, 0, 0, int(alpha * 180)))
    draw.text((x, y), text, font=font, fill=(255, 255, 255, int(alpha * 255)))
    return Image.alpha_composite(base, overlay)


def _draw_subtitle_pill(
    base: Image.Image,
    text: str,
    cfg: dict[str, Any],
    *,
    avoid_boxes: Optional[list[dict[str, Any]]] = None,
) -> Image.Image:
    """Vẽ phụ đề tiếng Việt động — tự né sang vị trí thoáng nếu đụng hộp OCR che chữ cháy."""
    clean = " ".join(str(text or "").split())
    if not clean:
        return base
    w, h = base.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    style_kind = str(cfg.get("style") or "pill").lower()
    font_family = str(cfg.get("font_family") or "BeVietnamPro-ExtraBold")
    cur_sz = int(cfg.get("font_size") or 40)
    allow_wrap = bool(cfg.get("wrap", False))
    max_w = int(round(w * float(cfg.get("max_width_pct", 0.90))))
    pad_x, pad_y = 24, 14
    inner_w = max_w - 2 * pad_x

    font = _load_font(font_family, cur_sz)
    if not allow_wrap:
        # Giữ cố định 1 dòng gọn gàng (chỉ co nhẹ cỡ chữ nếu chạm trần 90% chiều rộng màn hình)
        lines = [clean]
        tb_single = draw.textbbox((0, 0), clean, font=font)
        while (tb_single[2] - tb_single[0]) > inner_w and cur_sz > 20:
            cur_sz -= 2
            font = _load_font(font_family, cur_sz)
            tb_single = draw.textbbox((0, 0), clean, font=font)
    else:
        lines = _wrap_text_lines(draw, clean, font, inner_w)
        while len(lines) > 3 and cur_sz > 22:
            cur_sz -= 2
            font = _load_font(font_family, cur_sz)
            lines = _wrap_text_lines(draw, clean, font, inner_w)

    spacing = max(6, int(cur_sz * 0.24))
    bbs = [draw.textbbox((0, 0), ln, font=font) for ln in lines]
    max_lw = max((tb[2] - tb[0]) for tb in bbs)
    lhs = [tb[3] - tb[1] for tb in bbs]
    total_h = sum(lhs) + spacing * max(0, len(lines) - 1)
    box_w = min(max_w, max_lw + 2 * pad_x)
    box_h = total_h + 2 * pad_y

    x1 = int((w - box_w) / 2)
    y1 = int(round(h * float(cfg.get("y_pct", 0.78)) - box_h / 2))
    y1 = max(80, min(h - box_h - 120, y1))

    # Tự né nếu trùng vùng với hộp OCR che chữ cháy đang hiển thị
    for ab in avoid_boxes or []:
        ay1, ay2 = int(ab["y"]), int(ab["y2"])
        if y1 < ay2 + 12 and (y1 + box_h) > ay1 - 12:
            above = ay1 - box_h - 14
            below = ay2 + 14
            if above >= int(h * 0.20):
                y1 = above
            elif below + box_h <= h - 100:
                y1 = below

    if style_kind == "stroke":
        ty_cur = y1 + pad_y
        for ln, tb, lh in zip(lines, bbs, lhs):
            lw = tb[2] - tb[0]
            tx = x1 + (box_w - lw) / 2 - tb[0]
            ty = ty_cur - tb[1]
            draw.text(
                (tx, ty),
                ln,
                font=font,
                fill=(255, 255, 255, 255),
                stroke_width=4,
                stroke_fill=(0, 0, 0, 240),
            )
            ty_cur += lh + spacing
    else:
        bg_hex = "#111827" if style_kind == "box_dark" else str(cfg.get("bg_color") or "#FFFFFF")
        txt_hex = "#FFFFFF" if style_kind == "box_dark" else str(cfg.get("text_color") or "#111827")
        alpha = 0.85 if style_kind == "box_dark" else float(cfg.get("bg_opacity", 0.96))
        radius = min(int(cfg.get("border_radius_px", 16)), box_h // 2)
        draw.rounded_rectangle(
            [x1, y1, x1 + box_w, y1 + box_h],
            radius=radius,
            fill=_parse_rgba(bg_hex, alpha),
        )
        ty_cur = y1 + pad_y
        txt_rgba = _parse_rgba(txt_hex, 1.0)
        for ln, tb, lh in zip(lines, bbs, lhs):
            lw = tb[2] - tb[0]
            draw.text((x1 + (box_w - lw) / 2 - tb[0], ty_cur - tb[1]), ln, font=font, fill=txt_rgba)
            ty_cur += lh + spacing

    return Image.alpha_composite(base, overlay)


def _split_vietnamese_text_into_balanced_chunks(
    text: str,
    draw: ImageDraw.ImageDraw,
    font: Any,
    *,
    max_width_px: int,
    max_chars: int = 38,
) -> list[str]:
    """Chia câu tiếng Việt dài thành các nhịp ngắn cân đối (ưu tiên dấu câu -> chia đều từ, không rơi đuôi 1 từ)."""
    clean = " ".join(str(text or "").split())
    if not clean:
        return []

    def _fits(s: str) -> bool:
        tb = draw.textbbox((0, 0), s, font=font)
        return (tb[2] - tb[0]) <= max_width_px and len(s) <= max_chars

    if _fits(clean):
        return [clean]

    # Bước 1: Tách tự nhiên theo dấu câu nhưng giữ dấu câu ở cuối vế
    raw_clauses = [c.strip() for c in re.split(r"(?<=[,.;!?…—–:])\s+", clean) if c.strip()]
    if not raw_clauses:
        raw_clauses = [clean]

    # Bước 2: Vế nào vẫn vượt chuẩn -> chia đều thành k cụm cân đối theo bề rộng chữ
    split_clauses: list[str] = []
    for clause in raw_clauses:
        if _fits(clause):
            split_clauses.append(clause)
            continue
        words = clause.split()
        if len(words) <= 1:
            split_clauses.append(clause)
            continue
        tb_all = draw.textbbox((0, 0), clause, font=font)
        total_w = max(1, tb_all[2] - tb_all[0])
        k = max(
            2,
            int(math.ceil(total_w / max(1.0, float(max_width_px) * 0.90))),
            int(math.ceil(len(clause) / max(8.0, float(max_chars) * 0.90))),
        )
        k = min(k, len(words))
        target_w = total_w / float(k)
        target_chars = len(clause) / float(k)
        cur_words: list[str] = []
        sub_chunks: list[str] = []
        for w_i, w in enumerate(words):
            cand = " ".join(cur_words + [w])
            tb_c = draw.textbbox((0, 0), cand, font=font)
            cw = tb_c[2] - tb_c[0]
            remaining_words = len(words) - w_i
            remaining_slots = max(1, k - len(sub_chunks))
            if cur_words and (
                cw > max_width_px
                or len(cand) > max_chars
                or (
                    len(sub_chunks) < k - 1
                    and remaining_words >= remaining_slots
                    and (cw > target_w * 1.12 or len(cand) > target_chars * 1.15)
                )
            ):
                sub_chunks.append(" ".join(cur_words))
                cur_words = [w]
            else:
                cur_words.append(w)
        if cur_words:
            sub_chunks.append(" ".join(cur_words))
        split_clauses.extend(sub_chunks)

    # Bước 3: Gộp các mảnh ngắn liên tiếp nếu gộp lại vẫn vừa đẹp trong (max_width_px, max_chars)
    merged: list[str] = []
    for ch in split_clauses:
        if not merged:
            merged.append(ch)
            continue
        cand = f"{merged[-1]} {ch}"
        if _fits(cand):
            merged[-1] = cand
        else:
            merged.append(ch)

    # Bước 4: Cân bằng đuôi mồ côi (mảnh cuối <= 2 từ & mảnh trước >= 5 từ -> san 1 từ xuống cho cân mắt)
    if len(merged) >= 2:
        last_words = merged[-1].split()
        prev_words = merged[-2].split()
        if len(last_words) <= 2 and len(prev_words) >= 5:
            cand_prev = " ".join(prev_words[:-1])
            cand_last = " ".join([prev_words[-1]] + last_words)
            if _fits(cand_prev) and _fits(cand_last):
                merged[-2] = cand_prev
                merged[-1] = cand_last

    return [m.strip() for m in merged if m.strip()]


def split_visual_cue_by_time(
    text: str,
    start: float,
    end: float,
    *,
    font_family: str = "BeVietnamPro-ExtraBold",
    font_size: int = 42,
    max_width_px: int = 860,
    max_chars: int = 38,
    min_chunk_sec: float = 0.35,
    min_gap_sec: float = 0.015,
) -> list[tuple[float, float, str]]:
    """Tự động chia nhỏ câu tiếng Việt quá dài theo thời gian (TTS vẫn đọc nguyên câu, hình hiện từng nhịp to rõ 42px)."""
    clean = " ".join(str(text or "").split())
    t0 = float(start)
    t1 = float(end)
    dur = t1 - t0
    if not clean or dur <= 0.05:
        return []
    if dur < max(0.65, min_chunk_sec * 2.0):
        return [(round(t0, 3), round(t1, 3), clean)]

    probe_draw = ImageDraw.Draw(Image.new("RGBA", (16, 16), (0, 0, 0, 0)))
    font = _load_font(font_family, int(font_size))
    chunks = _split_vietnamese_text_into_balanced_chunks(
        clean, probe_draw, font, max_width_px=max_width_px, max_chars=max_chars
    )
    if len(chunks) <= 1:
        return [(round(t0, 3), round(t1, 3), clean)]

    max_allowed = max(1, int(dur // max(0.25, min_chunk_sec)))
    if len(chunks) > max_allowed:
        while len(chunks) > max_allowed and len(chunks) > 1:
            best_i = min(range(len(chunks) - 1), key=lambda i: len(chunks[i]) + len(chunks[i + 1]))
            chunks[best_i : best_i + 2] = [f"{chunks[best_i]} {chunks[best_i + 1]}"]

    weights = [
        max(3.0, float(len(re.sub(r"\s+", "", ch))) + (2.0 if ch.endswith((",", ".", "!", "?", ";")) else 0.0))
        for ch in chunks
    ]
    total_w = sum(weights)
    n = len(chunks)
    usable_dur = max(0.1, dur - min_gap_sec * max(0, n - 1))

    out: list[tuple[float, float, str]] = []
    cur_t = t0
    for idx_c, (ch, w_val) in enumerate(zip(chunks, weights)):
        if idx_c == n - 1:
            seg_end = t1
        else:
            seg_dur = usable_dur * (w_val / total_w)
            seg_end = min(t1 - min_gap_sec, cur_t + max(0.18, seg_dur))
        if seg_end > cur_t + 0.03:
            out.append((round(cur_t, 3), round(seg_end, 3), ch))
        cur_t = seg_end + min_gap_sec
    return out or [(round(t0, 3), round(t1, 3), clean)]


def _compute_tight_pill_box(
    box: dict[str, Any],
    text: str,
    *,
    font_family: str,
    font_size: int,
    out_w: int,
    center_x: Optional[float] = None,
    max_width_pct: float = 0.86,
    side_pad_px: Optional[int] = None,
) -> dict[str, Any]:
    """Ôm sát chiều rộng hộp theo đúng độ dài chữ tiếng Việt (không kéo trắng dài hết màn hình!)."""
    clean = " ".join(str(text or "").split())
    if not clean:
        return dict(box)
    probe_draw = ImageDraw.Draw(Image.new("RGBA", (16, 16), (0, 0, 0, 0)))
    font = _load_font(font_family, int(font_size))
    tb = probe_draw.textbbox((0, 0), clean, font=font)
    text_w = max(40, int(math.ceil(tb[2] - tb[0])))
    pad = side_pad_px if side_pad_px is not None else max(48, int(round(font_size * 1.25)))
    margin = max(20, int(round(out_w * 0.03)))
    max_w = min(out_w - 2 * margin, max(240, int(round(out_w * float(max_width_pct)))))
    tight_w = min(max_w, max(120, text_w + pad))
    if center_x is None:
        bx = float(box.get("x", 0))
        bw = float(box.get("w") or (float(box.get("x2", bx + 200)) - bx))
        center_x = bx + bw / 2.0
    nx1 = max(margin, min(out_w - margin - tight_w, int(round(center_x - tight_w / 2.0))))
    nx2 = min(out_w - margin, nx1 + tight_w)
    return {
        **box,
        "coord_space": "output",
        "x": nx1,
        "x2": nx2,
        "w": max(80, nx2 - nx1),
        "auto_expand_width": False,
    }


def _apply_selective_blur_spans(
    base_video: Path,
    blur_spans: list[dict[str, Any]],
    out_video: Path,
    *,
    out_w: int,
    out_h: int,
    blur_strength: int = 14,
    chunk_size: int = 24,
) -> Path:
    """Lớp 1 (Hướng A) SIÊU TỐC 1-PASS: Chỉ chạy ĐÚNG 1 bộ lọc boxblur + mặt nạ alpha ffconcat cho toàn bộ video!

    - Thay vì nối chuỗi 24x boxblur chạy lặp trên từng frame (dễ timeout 600s trên video dài), nay dù có 500 span Dynamic-Y
      vẫn chỉ tính ĐÚNG 1 lần boxblur trên vùng hợp nhất và áp mặt nạ alpha theo từng khoảng thời gian -> nhanh gấp 20-40x!
    - Cảnh trống không có chữ Trung dùng mặt nạ đen (alpha=0) -> giữ 100% khung hình gốc sắc nét, 0 vùng mờ xàm.
    """
    valid_spans: list[tuple[int, int, int, int, float, float]] = []
    for sp in blur_spans or []:
        if not isinstance(sp, dict):
            continue
        t0 = max(0.0, float(sp.get("start", 0.0)))
        t1 = float(sp.get("end", t0))
        if t1 <= t0 + 0.03:
            continue
        x = max(0, min(out_w - 16, int(round(float(sp.get("x", 0))))))
        y = max(0, min(out_h - 16, int(round(float(sp.get("y", 0))))))
        bw = int(round(float(sp.get("w") or (float(sp.get("x2", x + 64)) - x))))
        bh = int(round(float(sp.get("h") or (float(sp.get("y2", y + 32)) - y))))
        x = x - (x % 2)
        y = y - (y % 2)
        bw = max(16, min(out_w - x, bw))
        bh = max(16, min(out_h - y, bh))
        bw = max(16, bw - (bw % 2))
        bh = max(16, bh - (bh % 2))
        if bw >= 16 and bh >= 16:
            valid_spans.append((x, y, bw, bh, t0, t1))

    if not valid_spans:
        shutil.copy2(base_video, out_video)
        return out_video

    _, _, vdur = _probe_video_geometry(base_video)
    if vdur <= 0.1:
        vdur = max(sp[5] for sp in valid_spans) + 0.2

    # 1. Tính 1 vùng hợp nhất (union crop) duy nhất cho toàn bộ các blur span
    ux = min(sp[0] for sp in valid_spans)
    uy = min(sp[1] for sp in valid_spans)
    ux2 = max(sp[0] + sp[2] for sp in valid_spans)
    uy2 = max(sp[1] + sp[3] for sp in valid_spans)
    ux = max(0, ux - (ux % 2))
    uy = max(0, uy - (uy % 2))
    uw = max(16, min(out_w - ux, ux2 - ux))
    uh = max(16, min(out_h - uy, uy2 - uy))
    uw = max(16, uw - (uw % 2))
    uh = max(16, uh - (uh % 2))

    req_blur = max(4, min(30, int(blur_strength or 14)))
    min_dim = min(uw, uh)
    max_lr = max(2, min_dim // 4 - 1)
    lr = max(2, min(req_blur, max_lr))
    max_cr = max(1, min_dim // 8 - 1)
    cr = max(1, min(lr // 2, max_cr))

    # 2. Quét sweep-line tạo các khoảng thời gian rời nhau + sinh ảnh mặt nạ alpha (L grayscale) tái sử dụng theo hình dáng
    pts_set = {0.0, round(vdur, 4)}
    for _, _, _, _, t0, t1 in valid_spans:
        c0 = max(0.0, min(vdur, round(t0, 4)))
        c1 = max(0.0, min(vdur, round(t1, 4)))
        if c1 > c0 + 0.01:
            pts_set.add(c0)
            pts_set.add(c1)
    sorted_pts = sorted(pts_set)

    tmp_dir = out_video.parent / "_blur_masks"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    try:
        mask_cache: dict[tuple[tuple[int, int, int, int], ...], Path] = {}

        def _get_mask_png(rects: tuple[tuple[int, int, int, int], ...]) -> Path:
            if rects in mask_cache:
                return mask_cache[rects]
            mp = tmp_dir / f"mask_{len(mask_cache):04d}.png"
            img = Image.new("L", (uw, uh), 0)
            if rects:
                drw = ImageDraw.Draw(img)
                for rx, ry, rw, rh in rects:
                    lx1 = max(0, rx - ux)
                    ly1 = max(0, ry - uy)
                    lx2 = min(uw - 1, lx1 + rw - 1)
                    ly2 = min(uh - 1, ly1 + rh - 1)
                    if lx2 > lx1 and ly2 > ly1:
                        rad = min(10, (lx2 - lx1) // 4, (ly2 - ly1) // 4)
                        drw.rounded_rectangle([lx1, ly1, lx2, ly2], radius=rad, fill=255)
            img.save(mp)
            mask_cache[rects] = mp
            return mp

        def _ff_escape(p: Path) -> str:
            return str(p.resolve()).replace("'", "'\\''")

        # Gộp các khoảng liền kề có cùng tập hình chữ nhật hoạt động để ffconcat cực gọn
        merged_intervals: list[tuple[float, tuple[tuple[int, int, int, int], ...]]] = []
        for i in range(len(sorted_pts) - 1):
            a, b = sorted_pts[i], sorted_pts[i + 1]
            dur_ab = b - a
            if dur_ab < 0.01:
                continue
            mid = (a + b) / 2.0
            active = tuple(
                sorted(
                    (bx, by, bw, bh)
                    for bx, by, bw, bh, t0, t1 in valid_spans
                    if t0 <= mid < t1
                )
            )
            if merged_intervals and merged_intervals[-1][1] == active:
                merged_intervals[-1] = (merged_intervals[-1][0] + dur_ab, active)
            else:
                merged_intervals.append((dur_ab, active))

        empty_mask = _get_mask_png(())
        concat_lines = ["ffconcat version 1.0"]
        last_mp = empty_mask
        for dur_seg, rects in merged_intervals:
            mp = _get_mask_png(rects)
            concat_lines.append(f"file '{_ff_escape(mp)}'")
            concat_lines.append(f"duration {dur_seg:.4f}")
            last_mp = mp
        concat_lines.append(f"file '{_ff_escape(empty_mask)}'")
        concat_lines.append("duration 0.1000")
        concat_lines.append(f"file '{_ff_escape(empty_mask)}'")

        concat_txt = tmp_dir / "blur_masks.ffconcat"
        concat_txt.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

        fc = (
            f"[0:v]split=2[orig][toblur];"
            f"[toblur]crop={uw}:{uh}:{ux}:{uy},boxblur={lr}:2:{cr}:2,format=rgba[bl];"
            f"[1:v]format=gray[m];"
            f"[bl][m]alphamerge[mb];"
            f"[orig][mb]overlay={ux}:{uy}:eof_action=pass:shortest=0[vout]"
        )
        cmd = [
            "ffmpeg", "-y",
            "-i", str(base_video),
            "-f", "concat", "-safe", "0", "-i", str(concat_txt),
            "-filter_complex", fc,
            "-map", "[vout]", "-map", "0:a?",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
            "-c:a", "copy", "-movflags", "+faststart", "-map_metadata", "-1",
            str(out_video),
        ]
        subprocess.run(cmd, check=True, capture_output=True, timeout=600)
        return out_video
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _apply_overlays_single_pass_concat(
    base_video: Path,
    static_overlays: list[Path],
    timed_overlays: list[tuple[Path, float, float]],
    out_video: Path,
    *,
    tmp_dir: Path,
) -> Path:
    """Ghép hàng trăm PNG overlay theo mốc thời gian trong ĐÚNG 1 LƯỢT ENCODE FFmpeg duy nhất (nhanh gấp 6-15x!).

    Tạo luồng ảnh concat demuxer (chen ảnh trong suốt 100% vào các khoảng nghỉ) rồi overlay 1 lần duy nhất lên base_video.
    """
    vw, vh, vdur = _probe_video_geometry(base_video)
    blank_png = tmp_dir / "_blank_overlay.png"
    Image.new("RGBA", (max(2, vw), max(2, vh)), (0, 0, 0, 0)).save(blank_png)

    def _ff_escape(p: Path) -> str:
        return str(p.resolve()).replace("'", "'\\''")

    ordered = sorted(timed_overlays, key=lambda item: (float(item[1]), float(item[2])))
    concat_lines: list[str] = ["ffconcat version 1.0"]
    cur_t = 0.0
    last_file = blank_png

    for png_path, t0, t1 in ordered:
        s0 = max(cur_t, float(t0))
        s1 = min(max(vdur + 0.5, float(t1)), float(t1))
        if s1 <= s0 + 0.015:
            continue
        gap = s0 - cur_t
        if gap > 0.010:
            concat_lines.append(f"file '{_ff_escape(blank_png)}'")
            concat_lines.append(f"duration {gap:.4f}")
            cur_t += gap
            last_file = blank_png
        seg_dur = s1 - cur_t
        if seg_dur > 0.010:
            concat_lines.append(f"file '{_ff_escape(png_path)}'")
            concat_lines.append(f"duration {seg_dur:.4f}")
            cur_t += seg_dur
            last_file = png_path

    tail_gap = max(0.05, (vdur + 0.25) - cur_t)
    concat_lines.append(f"file '{_ff_escape(blank_png)}'")
    concat_lines.append(f"duration {tail_gap:.4f}")
    # Dòng lặp cuối bắt buộc của FFmpeg concat demuxer để tôn trọng duration của frame áp chót
    concat_lines.append(f"file '{_ff_escape(blank_png)}'")
    last_file = blank_png

    concat_txt = tmp_dir / "overlays.ffconcat"
    concat_txt.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

    inputs: list[str] = ["-i", str(base_video)]
    parts: list[str] = []
    prev = "[0:v]"
    next_idx = 1

    # Chồng các lớp tĩnh (banner, watermark, static OCR) trước
    for spng in static_overlays:
        inputs.extend(["-i", str(spng)])
        lbl = f"[vs{next_idx}]"
        parts.append(f"{prev}[{next_idx}:v]overlay=0:0{lbl}")
        prev = lbl
        next_idx += 1

    # Chồng toàn bộ 100-500 PNG động trong 1 lượt duy nhất!
    if ordered:
        inputs.extend(["-f", "concat", "-safe", "0", "-i", str(concat_txt)])
        ov_idx = next_idx
        parts.append(f"[{ov_idx}:v]format=rgba[ov_rgba]")
        parts.append(f"{prev}[ov_rgba]overlay=0:0:eof_action=pass:shortest=0[vout]")
        prev = "[vout]"

    cmd = [
        "ffmpeg", "-y", *inputs,
        "-filter_complex", ";".join(parts),
        "-map", prev, "-map", "0:a?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
        "-c:a", "copy", "-movflags", "+faststart", "-map_metadata", "-1",
        str(out_video),
    ]
    subprocess.run(cmd, check=True, capture_output=True, timeout=600)
    return out_video


def _apply_overlays_chunked(
    base_video: Path,
    overlays: list[tuple[Path, Optional[float], Optional[float]]],
    out_video: Path,
    *,
    chunk_size: int = 24,
) -> Path:
    """Áp danh sách PNG overlay (tĩnh + động [t0, t1)): ưu tiên 1-pass concat stream (nhanh gấp 6-15x), tự fallback chunked nếu cần."""
    if not overlays:
        shutil.copy2(base_video, out_video)
        return out_video

    tmp_dir = out_video.parent / "_studio_chunks"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    try:
        static_ov: list[Path] = [p for p, t0, t1 in overlays if t0 is None or t1 is None]
        timed_ov: list[tuple[Path, float, float]] = [
            (p, float(t0), float(t1)) for p, t0, t1 in overlays if t0 is not None and t1 is not None
        ]
        # Kiểm tra xem các overlay động có tách rời nhau theo thời gian hay không -> nếu không chồng nhau dùng 1-pass concat siêu nhanh!
        ordered_timed = sorted(timed_ov, key=lambda x: (x[1], x[2]))
        has_overlap = any(
            ordered_timed[i][2] > ordered_timed[i + 1][1] + 0.02
            for i in range(len(ordered_timed) - 1)
        )
        if not has_overlap:
            try:
                return _apply_overlays_single_pass_concat(
                    base_video, static_ov, ordered_timed, out_video, tmp_dir=tmp_dir
                )
            except Exception:
                pass

        # Fallback an toàn (khi có 2 overlay động cố tình chồng thời gian lên nhau)
        cur_in = base_video
        chunks = [overlays[i : i + chunk_size] for i in range(0, len(overlays), chunk_size)]
        for c_idx, batch in enumerate(chunks):
            is_last = c_idx == len(chunks) - 1
            cur_out = out_video if is_last else (tmp_dir / f"chunk_{c_idx:03d}.mp4")
            inputs = ["-i", str(cur_in)]
            parts: list[str] = []
            prev = "[0:v]"
            for idx, (png_path, t0, t1) in enumerate(batch, start=1):
                inputs.extend(["-i", str(png_path)])
                lbl = f"[v{idx}]"
                if t0 is not None and t1 is not None:
                    parts.append(f"{prev}[{idx}:v]overlay=0:0:enable='gte(t,{t0:.3f})*lt(t,{t1:.3f})'{lbl}")
                else:
                    parts.append(f"{prev}[{idx}:v]overlay=0:0{lbl}")
                prev = lbl
            cmd = [
                "ffmpeg", "-y", *inputs,
                "-filter_complex", ";".join(parts),
                "-map", prev, "-map", "0:a?",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
                "-c:a", "copy", "-movflags", "+faststart", "-map_metadata", "-1",
                str(cur_out),
            ]
            subprocess.run(cmd, check=True, capture_output=True, timeout=600)
            cur_in = cur_out
        return out_video
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _median_float(vals: list[float]) -> float:
    s = sorted(vals)
    n = len(s)
    if n == 0:
        return 0.0
    mid = n // 2
    return s[mid] if n % 2 == 1 else (s[mid - 1] + s[mid]) / 2.0


def _find_canonical_subtitle_inliers(
    active_items: list[tuple[dict[str, Any], str, Any]],
    *,
    out_w: int,
    out_h: int,
) -> tuple[list[int], list[int], float, float]:
    """Tìm cụm textbox phụ đề CHUẨN (Consensus Inliers) và loại các hộp Outlier bị phình to/lệch do dính chữ nền.

    Trả về `(inlier_indices, outlier_indices, canonical_cy, canonical_h)`.
    """
    n = len(active_items)
    if n == 0:
        return [], [], out_h * 0.78, 68.0

    feats: list[dict[str, float]] = []
    for b, _, _ in active_items:
        x1 = float(b.get("x", 0))
        y1 = float(b.get("y", 0))
        bw = max(20.0, float(b.get("w") or (float(b.get("x2", x1 + 200)) - x1)))
        bh = max(20.0, float(b.get("h") or (float(b.get("y2", y1 + 60)) - y1)))
        cx = x1 + bw / 2.0
        cy = y1 + bh / 2.0
        # Ưu tiên hộp nằm gần trục giữa ngang (phụ đề narrative chuẩn), giảm trọng số hộp lệch góc/quá khổng lồ
        center_dist = abs(cx - out_w / 2.0) / max(1.0, float(out_w))
        weight = 1.0 if center_dist <= 0.24 else 0.45
        if bh > out_h * 0.18:
            weight *= 0.25
        feats.append({"x1": x1, "y1": y1, "w": bw, "h": bh, "cx": cx, "cy": cy, "weight": weight, "cdist": center_dist})

    if n == 1:
        return [0], [], feats[0]["cy"], feats[0]["h"]

    # Bước 1: Tìm cụm đồng thuận (Consensus Mode) đông câu nhất theo (tâm dọc cy, chiều cao h)
    best_cluster: list[int] = [0]
    best_rank: tuple[float, float, float] = (-1.0, 0.0, 0.0)
    for i in range(n):
        fi = feats[i]
        members: list[int] = []
        w_sum = 0.0
        for j in range(n):
            fj = feats[j]
            h_ratio = max(fi["h"], fj["h"]) / max(1.0, min(fi["h"], fj["h"]))
            cy_diff = abs(fi["cy"] - fj["cy"])
            if h_ratio <= 1.40 and cy_diff <= max(38.0, min(fi["h"], fj["h"]) * 0.90):
                members.append(j)
                w_sum += fj["weight"]
        med_h_c = _median_float([feats[m]["h"] for m in members])
        avg_cdist = sum(feats[m]["cdist"] for m in members) / len(members)
        # Ưu tiên: (1) tổng trọng số đồng thuận lớn nhất -> (2) chiều cao gọn hơn (tránh cụm phình) -> (3) gần tâm ngang hơn
        rank = (round(w_sum, 3), -med_h_c, -avg_cdist)
        if rank > best_rank:
            best_rank = rank
            best_cluster = members

    # Bước 2: Tính Median + MAD từ cụm đồng thuận để phân loại dứt khoát Inlier vs Outlier
    c_cys = [feats[i]["cy"] for i in best_cluster]
    c_hs = [feats[i]["h"] for i in best_cluster]
    med_cy = _median_float(c_cys)
    med_h = _median_float(c_hs)
    mad_cy = _median_float([abs(v - med_cy) for v in c_cys])
    mad_h = _median_float([abs(v - med_h) for v in c_hs])

    h_upper = max(med_h * 1.35 + 12.0, med_h + 3.0 * mad_h + 10.0)
    h_lower = max(20.0, med_h * 0.55)
    cy_tol = max(med_h * 1.20, 3.0 * mad_cy + 24.0, 42.0)

    inliers: list[int] = []
    outliers: list[int] = []
    for i, f in enumerate(feats):
        is_inlier = (h_lower <= f["h"] <= h_upper) and (abs(f["cy"] - med_cy) <= cy_tol)
        if is_inlier:
            inliers.append(i)
        else:
            outliers.append(i)

    if not inliers:
        inliers = list(best_cluster)
        outliers = [i for i in range(n) if i not in inliers]

    canonical_cy = _median_float([feats[i]["cy"] for i in inliers])
    canonical_h = _median_float([feats[i]["h"] for i in inliers])
    return inliers, outliers, canonical_cy, canonical_h


def optimize_global_cue_boxes(
    cue_entries: list[dict[str, Any]],
    *,
    opt_cfg: dict[str, Any],
    base_style: dict[str, Any],
    out_w: int = 1080,
    out_h: int = 1920,
) -> dict[str, Any]:
    """Global Optimization cho video narrative (có lọc Outlier bằng Consensus + Median/MAD):
    - Tự tìm cụm textbox phụ đề CHUẨN (bỏ qua các hộp bị phình to/lệch do dính chữ nền, biển hiệu, bao bì).
    - Đồng bộ TOÀN BỘ hộp đang bật về cùng cỡ chữ, cùng độ cao chuẩn, cùng trục Y chuẩn & cùng màu.
    - Tự nắn các câu Outlier bị phình to về đúng chuẩn `(Y*, H*)` và chiều rộng sạch.
    - Không đụng tới câu đã tắt (`boxes == []`) hoặc hộp có `"pin_custom": true`.
    """
    active_items: list[tuple[dict[str, Any], str, Any]] = []
    for entry in cue_entries:
        txt = str(entry.get("text") or "").strip()
        cue_id = (entry.get("cue") or {}).get("id", entry.get("idx", 0) + 1)
        for b in entry.get("boxes") or []:
            if not isinstance(b, dict) or b.get("pin_custom"):
                continue
            active_items.append((b, str(b.get("text_vi") or txt), cue_id))

    if not active_items:
        return {"enabled": True, "cues_optimized": 0, "inliers_count": 0, "outliers_healed_count": 0, "outliers_healed_cues": []}

    inlier_idxs, outlier_idxs, canonical_cy, canonical_h = _find_canonical_subtitle_inliers(
        active_items, out_w=out_w, out_h=out_h
    )
    outlier_idx_set = set(outlier_idxs)
    outlier_cue_ids = [active_items[i][2] for i in outlier_idxs]

    font_family = str(opt_cfg.get("font_family") or base_style.get("font_family") or "BeVietnamPro-ExtraBold")
    wrap_val = bool(opt_cfg.get("wrap", base_style.get("wrap", False)))
    uniform_font = bool(opt_cfg.get("uniform_font_size", True))
    uniform_h_on = bool(opt_cfg.get("uniform_height", True))
    uniform_y_on = bool(opt_cfg.get("uniform_y", True))
    uniform_colors_on = bool(opt_cfg.get("uniform_colors", True))
    lock_width_on = bool(opt_cfg.get("lock_width", False)) or (opt_cfg.get("w") is not None)
    tight_width_on = bool(opt_cfg.get("tight_width", not lock_width_on))
    max_width_pct = float(opt_cfg.get("max_width_pct", 0.86))

    req_font_sz = int(opt_cfg.get("font_size") or base_style.get("font_size") or 42)
    chosen_font_sz = req_font_sz
    probe_draw = ImageDraw.Draw(Image.new("RGBA", (16, 16), (0, 0, 0, 0)))
    margin = max(16, int(round(out_w * 0.02)))
    max_text_inner_w = out_w - 2 * margin - 48

    # Mặc định KHÔNG tự co nhỏ cỡ chữ xuống 22px (tránh lỗi chữ tí hon khó đọc — câu dài sẽ tự tách theo thời gian!).
    # Chỉ chạy auto_fit_global_font khi biên tập chủ động đặt auto_fit_global_font=True.
    if uniform_font and bool(opt_cfg.get("auto_fit_global_font", False)) and not wrap_val:
        cur_sz = req_font_sz
        while cur_sz > 22:
            fnt = _load_font(font_family, cur_sz)
            fits_all = True
            for _, t_str, _ in active_items:
                s_clean = " ".join(t_str.split())
                if not s_clean:
                    continue
                tb = probe_draw.textbbox((0, 0), s_clean, font=fnt)
                if (tb[2] - tb[0]) > max_text_inner_w:
                    fits_all = False
                    break
            if fits_all:
                break
            cur_sz -= 2
        chosen_font_sz = max(22, cur_sz)

    # Tính độ cao đồng nhất (h) CHỈ TỪ NHÓM INLIERS CHUẨN (không bao giờ bị kéo phình theo outlier!)
    fnt_final = _load_font(font_family, chosen_font_sz)
    sample_tb = probe_draw.textbbox((0, 0), "Phụ đề tiếng Việt chuẩn", font=fnt_final)
    min_font_h = int(math.ceil((sample_tb[3] - sample_tb[1]) + max(28, int(chosen_font_sz * 0.72))))
    if opt_cfg.get("h") is not None:
        chosen_h = max(36, int(round(float(opt_cfg["h"]))))
    else:
        chosen_h = max(int(round(canonical_h)), min_font_h)

    # Tính trục dọc đồng nhất (y) CHỈ TỪ NHÓM INLIERS CHUẨN
    if opt_cfg.get("y") is not None:
        chosen_y = max(0, min(out_h - chosen_h, int(round(float(opt_cfg["y"])))))
    elif opt_cfg.get("y_pct") is not None:
        cy = int(round(float(opt_cfg["y_pct"]) * out_h))
        chosen_y = max(0, min(out_h - chosen_h, cy - chosen_h // 2))
    else:
        chosen_y = max(0, min(out_h - chosen_h, int(round(canonical_cy - chosen_h / 2.0))))

    # Tính tâm ngang chuẩn từ nhóm Inliers (thường nằm ngay tâm màn hình 540px)
    inlier_ws = sorted(
        max(80, int(active_items[i][0].get("w") or 200))
        for i in inlier_idxs
    )
    inlier_ref_w = inlier_ws[min(len(inlier_ws) - 1, int(round(0.85 * (len(inlier_ws) - 1))))] if inlier_ws else 600
    inlier_med_cx = _median_float([
        float(active_items[i][0].get("x", 0)) + max(80.0, float(active_items[i][0].get("w") or 200)) / 2.0
        for i in inlier_idxs
    ]) if inlier_idxs else (out_w / 2.0)

    chosen_w: Optional[int] = None
    if lock_width_on:
        if opt_cfg.get("w") is not None:
            chosen_w = min(out_w - 2 * margin, max(120, int(round(float(opt_cfg["w"])))))
        else:
            max_tw = 0
            for _, t_str, _ in active_items:
                s_clean = " ".join(t_str.split())
                if s_clean:
                    tb = probe_draw.textbbox((0, 0), s_clean, font=fnt_final)
                    max_tw = max(max_tw, int(math.ceil((tb[2] - tb[0]) + max(48, int(chosen_font_sz * 1.3)))))
            chosen_w = min(out_w - 2 * margin, max(inlier_ref_w, max_tw))

    # Màu sắc & style đồng nhất (mặc định nền vàng #F9DD4A, chữ đen thuần #000000)
    bg_color = str(opt_cfg.get("bg_color") or base_style.get("bg_color") or "#F9DD4A")
    bg_opacity = float(opt_cfg.get("bg_opacity", base_style.get("bg_opacity", 1.0)))
    text_color = str(opt_cfg.get("text_color") or base_style.get("text_color") or "#000000")
    radius_px = int(opt_cfg.get("border_radius_px", base_style.get("border_radius_px", 14)))
    border_color = opt_cfg.get("border_color", base_style.get("border_color"))
    border_width = int(opt_cfg.get("border_width", base_style.get("border_width") or 0))

    for item_idx, (b, t_str, _) in enumerate(active_items):
        is_outlier = item_idx in outlier_idx_set
        if uniform_font:
            b["font_size"] = chosen_font_sz
            b["font_family"] = font_family
            b["wrap"] = wrap_val
        if uniform_y_on:
            b["y"] = chosen_y
        if uniform_h_on:
            b["h"] = chosen_h
        b["y2"] = min(out_h, int(b["y"]) + int(b["h"]))

        if chosen_w is not None:
            nx1 = max(margin, min(out_w - margin - chosen_w, int(round(inlier_med_cx - chosen_w / 2.0))))
            b["x"] = nx1
            b["x2"] = min(out_w - margin, nx1 + chosen_w)
            b["w"] = max(80, b["x2"] - b["x"])
            b["auto_expand_width"] = False
        elif tight_width_on:
            # Mặc định Hướng A: KHÔNG optimize width -> hộp tiếng Việt LUÔN ôm sát đúng độ rộng chữ Việt!
            tight_b = _compute_tight_pill_box(
                b,
                t_str,
                font_family=font_family,
                font_size=int(b.get("font_size") or chosen_font_sz),
                out_w=out_w,
                center_x=inlier_med_cx,
                max_width_pct=max_width_pct,
            )
            b["x"] = tight_b["x"]
            b["x2"] = tight_b["x2"]
            b["w"] = tight_b["w"]
            b["auto_expand_width"] = False
            if is_outlier:
                b["healed_from_outlier"] = True
        elif is_outlier:
            # Nếu tắt tight_width thì vẫn tự nắn gọn chiều ngang cho hộp Outlier bị phình
            s_clean = " ".join(t_str.split())
            need_tw = inlier_ref_w
            if s_clean:
                tb = probe_draw.textbbox((0, 0), s_clean, font=fnt_final)
                need_tw = max(inlier_ref_w, int(math.ceil((tb[2] - tb[0]) + max(48, int(chosen_font_sz * 1.3)))))
            healed_w = min(out_w - 2 * margin, max(160, need_tw))
            nx1 = max(margin, min(out_w - margin - healed_w, int(round(inlier_med_cx - healed_w / 2.0))))
            b["x"] = nx1
            b["x2"] = min(out_w - margin, nx1 + healed_w)
            b["w"] = max(80, b["x2"] - b["x"])
            b["healed_from_outlier"] = True

        if uniform_colors_on:
            b["bg_color"] = bg_color
            b["bg_opacity"] = bg_opacity
            b["text_color"] = text_color
            b["border_radius_px"] = radius_px
            if border_color is not None:
                b["border_color"] = border_color
                b["border_width"] = border_width

    return {
        "enabled": True,
        "cues_optimized": len(active_items),
        "inliers_count": len(inlier_idxs),
        "outliers_healed_count": len(outlier_idxs),
        "outliers_healed_cues": outlier_cue_ids,
        "font_size": chosen_font_sz if uniform_font else None,
        "h": chosen_h if uniform_h_on else None,
        "y": chosen_y if uniform_y_on else None,
        "w": chosen_w,
        "tight_width": tight_width_on and (chosen_w is None),
        "canonical_cx": round(inlier_med_cx, 1),
        "bg_color": bg_color if uniform_colors_on else None,
        "text_color": text_color if uniform_colors_on else None,
        "wrap": wrap_val,
    }


def parse_timestamp_sec(raw: Any) -> float:
    """Chuyển chuỗi mốc thời gian (`35`, `12.5`, `0:35`, `01:20.5`) sang số giây float."""
    if isinstance(raw, (int, float)):
        return max(0.0, float(raw))
    txt = str(raw or "").strip()
    if not txt:
        return 0.0
    if ":" not in txt:
        return max(0.0, float(txt))
    parts = [float(p.strip()) for p in txt.split(":")]
    if len(parts) == 2:
        return max(0.0, parts[0] * 60.0 + parts[1])
    if len(parts) == 3:
        return max(0.0, parts[0] * 3600.0 + parts[1] * 60.0 + parts[2])
    return max(0.0, float(parts[-1]))


def render_studio_video(
    spec: dict[str, Any],
    *,
    out_mp4: Path,
    work_dir: Optional[Path] = None,
    gemini_api_key: Optional[str] = None,
    gemini_model: str = "gemini-2.5-flash",
) -> dict[str, Any]:
    """Dựng video thành phẩm TikTok 1080x1920 trọn gói từ edit_spec.json (biên tập ghi đè tuyệt đối OCR, hỗ trợ test_slice cắt nhanh)."""
    src_mp4 = Path(str(spec["source_video"]))
    if not src_mp4.exists():
        raise FileNotFoundError(f"Không tìm thấy video gốc: {src_mp4}")

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = (work_dir or out_mp4.parent) / f"_studio_tmp_{out_mp4.stem}"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir, ignore_errors=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    output_cfg = dict(spec.get("output") or {})
    voice_cfg = dict(spec.get("voice") or {})
    audio_cfg = dict(spec.get("audio") or {})
    ocr_cfg = dict(spec.get("ocr_mask") or {})
    sub_cfg = dict(spec.get("subtitles") or {})
    banner_cfg = dict(spec.get("header_banner") or {})
    wm_cfg = dict(spec.get("watermark") or {})
    raw_cues = [dict(c) for c in (spec.get("cues") or []) if isinstance(c, dict)]
    effective_clips = list(spec.get("clips") or [])

    # CHẾ ĐỘ TEST NHANH (`test_slice`): cắt đúng đoạn [start, end] từ video gốc + dời mốc cues/BGM/SFX về 00:00!
    _, _, full_src_dur = _probe_video_geometry(src_mp4)
    test_slice_cfg = spec.get("test_slice") if isinstance(spec.get("test_slice"), dict) else {}
    test_slice_active = bool(test_slice_cfg.get("enabled")) or (
        test_slice_cfg.get("duration") is not None or test_slice_cfg.get("end") is not None
    )
    slice_meta: Optional[dict[str, Any]] = None
    slice_start = 0.0
    slice_end = full_src_dur
    if test_slice_active and full_src_dur > 0.2:
        slice_start = min(max(0.0, parse_timestamp_sec(test_slice_cfg.get("start", 0.0))), max(0.0, full_src_dur - 0.5))
        if test_slice_cfg.get("end") is not None:
            slice_end = parse_timestamp_sec(test_slice_cfg.get("end"))
        elif test_slice_cfg.get("duration") is not None:
            slice_end = slice_start + max(0.5, parse_timestamp_sec(test_slice_cfg.get("duration")))
        else:
            slice_end = slice_start + 15.0
        slice_end = min(full_src_dur, max(slice_start + 0.5, slice_end))
        slice_dur = slice_end - slice_start
        spd = max(0.5, min(2.0, float(output_cfg.get("speed") or 1.0)))
        effective_clips = [{"start": round(slice_start, 3), "end": round(slice_end, 3), "speed": spd}]

        # Lọc & dời mốc cues chỉ giữ các câu nằm trong đoạn test_slice (dùng lại tts_cache 100%, render chỉ vài giây!)
        sliced_cues: list[dict[str, Any]] = []
        for c in raw_cues:
            c0 = float(c.get("start", 0.0))
            c1 = float(c.get("end", c0))
            if c1 <= slice_start + 0.05 or c0 >= slice_end - 0.05:
                continue
            ns = max(0.0, (c0 - slice_start) / spd)
            ne = min(slice_dur / spd, (c1 - slice_start) / spd)
            if ne <= ns + 0.05:
                continue
            sliced_cues.append({**c, "start": round(ns, 3), "end": round(ne, 3)})
        raw_cues = sliced_cues

        # Dời mốc SFX rời vào trong đoạn test_slice
        if audio_cfg.get("sfx_events"):
            new_sfx = []
            for ev in audio_cfg["sfx_events"]:
                at_s = float(ev.get("at", 0.0))
                if slice_start <= at_s <= slice_end:
                    new_sfx.append({**ev, "at": round((at_s - slice_start) / spd, 3)})
            audio_cfg["sfx_events"] = new_sfx

        # Dời mốc vùng làm mờ chữ Trung (Lớp 1) vào đúng đoạn test_slice
        blur_cfg_pre = ocr_cfg.get("blur_chinese_layer")
        if isinstance(blur_cfg_pre, dict) and blur_cfg_pre.get("spans"):
            sliced_spans: list[dict[str, Any]] = []
            for sp in blur_cfg_pre.get("spans") or []:
                if not isinstance(sp, dict):
                    continue
                s0 = float(sp.get("start", 0.0))
                s1 = float(sp.get("end", s0))
                if s1 <= slice_start + 0.03 or s0 >= slice_end - 0.03:
                    continue
                ns = max(0.0, (s0 - slice_start) / spd)
                ne = min(slice_dur / spd, (s1 - slice_start) / spd)
                if ne > ns + 0.03:
                    sliced_spans.append({**sp, "start": round(ns, 3), "end": round(ne, 3)})
            ocr_cfg["blur_chinese_layer"] = {**blur_cfg_pre, "spans": sliced_spans}

        slice_meta = {
            "enabled": True,
            "start": round(slice_start, 3),
            "end": round(slice_end, 3),
            "duration": round(slice_dur, 3),
            "cues_in_slice": len(raw_cues),
        }

    try:
        # 1. Chuẩn hóa video gốc (hoặc cắt đúng đoạn test_slice siêu nhanh)
        base_mp4 = tmp_dir / "base_video.mp4"
        _, total_dur, tf = _prepare_video_base(
            src_mp4,
            base_mp4,
            output_cfg=output_cfg,
            clips=effective_clips,
        )
        out_w, out_h = int(tf["out_w"]), int(tf["out_h"])

        # Nếu bật OCR auto mà chưa có bất kỳ cấu hình hộp nào (kể cả cues[].box) -> mới tự quét OCR!
        ocr_style = merge_textbox_style(ocr_cfg.get("style") if isinstance(ocr_cfg.get("style"), dict) else None)
        static_ocr_boxes = list(ocr_cfg.get("static_boxes") or [])
        per_cue_ocr = list(ocr_cfg.get("per_cue_boxes") or [])
        blur_layer_cfg = dict(ocr_cfg.get("blur_chinese_layer") or {}) if isinstance(ocr_cfg.get("blur_chinese_layer"), dict) else {}
        raw_blur_spans = list(blur_layer_cfg.get("spans") or [])
        spec_defines_cue_boxes = any(
            any(k in c for k in ("box", "boxes", "hide_box", "box_enabled"))
            for c in raw_cues
            if isinstance(c, dict)
        )
        if ocr_cfg.get("enabled", True) and str(ocr_cfg.get("mode") or "auto").lower() == "auto":
            if not static_ocr_boxes and not per_cue_ocr and not spec_defines_cue_boxes:
                ocr_res = detect_burned_text_mask(
                    video_path=src_mp4,
                    out_dir=tmp_dir / "ocr_auto",
                    segments=raw_cues,
                    sample_fps=1.0,
                    style_overrides=ocr_style,
                    gemini_api_key=gemini_api_key,
                    gemini_model=gemini_model,
                )
                odata = ocr_res.get("data") or {}
                static_ocr_boxes = list(odata.get("red_box_covers") or [])
                per_cue_ocr = list(odata.get("per_cue_boxes") or [])
                if not raw_blur_spans:
                    raw_blur_spans = list(odata.get("chinese_blur_spans") or [])

        # 2. Sinh giọng đọc từng câu theo 6 Persona Threads + khớp mốc giây thông minh (fit_window / sequential)
        clean_cues = resolve_temporal_overlaps(
            raw_cues,
            min_gap_sec=float(ocr_style.get("min_cue_gap_sec", 0.02)),
        )
        voice_mode = str(voice_cfg.get("mode") or "chi_google_speed")
        allowed_voices = list(voice_cfg.get("allowed_voices") or [])
        default_spd = float((STUDIO_VOICE_PERSONAS.get(normalize_studio_voice(voice_mode) or "") or {}).get("default_speed") or 1.15)
        voice_speed = float(voice_cfg.get("speed") if voice_cfg.get("speed") is not None else default_spd)
        voice_pitch_raw = voice_cfg.get("pitch")
        voice_pitch = float(voice_pitch_raw) if voice_pitch_raw is not None else None
        max_fit_atempo = max(1.0, min(2.0, float(voice_cfg.get("max_fit_atempo") or 1.45)))
        sync_mode = str(voice_cfg.get("sync_mode") or "fit_window").lower()
        tts_cache_enabled = bool(voice_cfg.get("cache_enabled", True))
        tts_force_refresh = bool(voice_cfg.get("force_refresh", False))
        tts_cache_dir = (work_dir / "tts_cache") if tts_cache_enabled else None
        tts_cache_hits = 0
        tts_cache_misses = 0

        rng = random.Random(str(spec.get("target") or src_mp4.name))
        prev_voice: Optional[str] = None
        dub_events: list[tuple[float, Path, float]] = []
        sfx_events: list[tuple[float, Path, float]] = []
        voices_used: list[dict[str, Any]] = []
        voice_warnings: list[str] = []
        seq_cursor = 0.0

        # SFX rời do biên tập đặt theo giây
        for ev in audio_cfg.get("sfx_events") or []:
            sf = _resolve_asset_file("sfx", ev.get("sfx"))
            if sf:
                sfx_wav = tmp_dir / f"sfx_custom_{len(sfx_events):03d}.wav"
                subprocess.run(
                    ["ffmpeg", "-y", "-i", str(sf), "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", str(sfx_wav)],
                    check=True,
                    capture_output=True,
                    timeout=30,
                )
                sfx_events.append((float(ev.get("at", 0.0)), sfx_wav, float(ev.get("volume", 0.55))))

        # Gán giọng đọc cố định cho từng câu trước, rồi tổng hợp song song (3 luồng lịch sự) các câu chưa có cache để siêu nhanh!
        resolved_voice_plan: list[tuple[int, dict[str, Any], str, str]] = []
        for idx, cue in enumerate(clean_cues):
            txt = str(cue.get("text_vi") or "").strip()
            if not txt:
                continue
            vid = _resolve_cue_voice_id(
                cue.get("voice"),
                mode=voice_mode,
                allowed_voices=allowed_voices,
                cue_idx=idx,
                prev_voice=prev_voice,
                rng=rng,
            )
            prev_voice = vid
            resolved_voice_plan.append((idx, cue, txt, vid))

        # Tổng hợp TTS: ưu tiên cache -> gộp lô Edge-TTS SentenceBoundary (giảm 95% kết nối!) -> fallback từng câu cho phần sót
        synth_jobs = [(idx, txt, vid) for idx, _, txt, vid in resolved_voice_plan if vid != "no_tts"]
        synth_hits: dict[int, bool] = {}
        if synth_jobs:
            uncached_jobs: list[tuple[int, str, str]] = []
            for j_idx, j_txt, j_vid in synth_jobs:
                cue_out_wav = tmp_dir / f"cue_{j_idx:03d}.wav"
                c_hit = False
                if tts_cache_dir is not None and not tts_force_refresh:
                    cpath = tts_cache_dir / f"{tts_cache_key(j_txt, j_vid, voice_speed, voice_pitch)}.wav"
                    if _is_valid_cached_wav(cpath):
                        shutil.copy2(cpath, cue_out_wav)
                        c_hit = True
                if c_hit:
                    synth_hits[j_idx] = True
                    tts_cache_hits += 1
                else:
                    uncached_jobs.append((j_idx, j_txt, j_vid))

            # Nếu có >= 4 câu Edge-TTS chưa cache -> gộp lô SentenceBoundary (nhanh gấp 10x & 0 bị chặn IP!)
            batched_done: dict[int, Path] = {}
            edge_uncached = [
                j for j in uncached_jobs
                if (STUDIO_VOICE_PERSONAS.get(j[2]) or {}).get("engine") == "edge"
                and abs(_resolve_effective_pitch_mult(j[2], voice_pitch) - 1.0) < 0.01
            ]
            if len(edge_uncached) >= 4:
                try:
                    batched_done = _batch_synthesize_edge_cues(
                        edge_uncached,
                        tmp_dir=tmp_dir,
                        speed_mult=voice_speed,
                        cache_dir=tts_cache_dir,
                    )
                    for done_idx in batched_done:
                        synth_hits[done_idx] = False
                        tts_cache_misses += 1
                except Exception as exc:
                    voice_warnings.append(f"Edge-TTS batch lỗi nhẹ ({str(exc)[:100]}) -> chuyển sang từng câu")

            remaining_jobs = [j for j in uncached_jobs if j[0] not in batched_done]
            if remaining_jobs:
                def _run_one_synth(job: tuple[int, str, str]) -> tuple[int, bool, list[str]]:
                    j_idx, j_txt, j_vid = job
                    local_warns: list[str] = []
                    out_w = tmp_dir / f"cue_{j_idx:03d}.wav"
                    _, is_hit = _synthesize_cue_to_wav(
                        j_txt,
                        j_vid,
                        out_w,
                        speed_mult=voice_speed,
                        pitch_mult=voice_pitch,
                        warnings_out=local_warns,
                        cache_dir=tts_cache_dir,
                        force_refresh=tts_force_refresh,
                    )
                    return j_idx, is_hit, local_warns

                workers = min(2, max(1, len(remaining_jobs)))
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    for j_idx, is_hit, local_warns in pool.map(_run_one_synth, remaining_jobs):
                        synth_hits[j_idx] = is_hit
                        if is_hit:
                            tts_cache_hits += 1
                        else:
                            tts_cache_misses += 1
                        voice_warnings.extend(local_warns)

        prev_dub_end = 0.0
        actual_audio_spans: dict[int, tuple[float, float]] = {}
        for idx, cue, txt, vid in resolved_voice_plan:
            # SFX đính kèm trên từng câu (nếu có)
            if cue.get("sfx"):
                sf = _resolve_asset_file("sfx", cue.get("sfx"))
                if sf:
                    sw = tmp_dir / f"sfx_cue_{idx:03d}.wav"
                    subprocess.run(
                        ["ffmpeg", "-y", "-i", str(sf), "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", str(sw)],
                        check=True,
                        capture_output=True,
                        timeout=30,
                    )
                    sfx_events.append((float(cue["start"]), sw, 0.55))

            if vid == "no_tts":
                voices_used.append({"id": cue.get("id", idx + 1), "voice": "no_tts", "start": cue["start"], "end": cue["end"]})
                continue

            cue_wav = tmp_dir / f"cue_{idx:03d}.wav"
            raw_dur = _wav_duration(cue_wav)

            if sync_mode == "sequential":
                place_at = max(float(cue["start"]), seq_cursor)
                final_wav = cue_wav
                final_dur = raw_dur
                seq_cursor = place_at + final_dur + 0.08
                cue["start"] = round(place_at, 3)
                cue["end"] = round(min(total_dur, place_at + final_dur), 3)
            else:
                orig_start = float(cue["start"])
                # Chống giọng câu sau đè lên đuôi câu trước khi gặp câu ngắn liên tiếp
                place_at = max(orig_start, min(prev_dub_end + 0.03, orig_start + 0.55)) if prev_dub_end > 0 else orig_start
                next_start = float(clean_cues[idx + 1]["start"]) - 0.05 if idx + 1 < len(clean_cues) else total_dur
                avail_dur = max(0.35, min(total_dur - place_at, max(float(cue["end"]) - place_at, next_start - place_at)))
                final_wav = cue_wav
                final_dur = raw_dur
                if raw_dur > avail_dur and avail_dur > 0.2:
                    need_tempo = min(max_fit_atempo, raw_dur / avail_dur)
                    if need_tempo > 1.03:
                        fit_wav = tmp_dir / f"cue_{idx:03d}_fit.wav"
                        _stretch_wav_to_fit(cue_wav, fit_wav, need_tempo)
                        final_wav = fit_wav
                        final_dur = _wav_duration(fit_wav)
                prev_dub_end = place_at + final_dur

            actual_audio_spans[idx] = (round(place_at, 3), round(min(total_dur, place_at + final_dur), 3))
            dub_events.append((place_at, final_wav, float(voice_cfg.get("volume", 1.0))))
            voices_used.append(
                {
                    "id": cue.get("id", idx + 1),
                    "voice": vid,
                    "start": round(place_at, 3),
                    "end": round(place_at + final_dur, 3),
                    "duration": round(final_dur, 3),
                }
            )

        # 3. Ghép ảnh Overlay (cues[].box là NGUỒN SỰ THẬT DUY NHẤT khi đã khai báo — tắt là TẮT HẲN, không fallback OCR cũ!)
        overlays: list[tuple[Path, Optional[float], Optional[float]]] = []
        ocr_enabled = bool(ocr_cfg.get("enabled", True)) and str(ocr_cfg.get("mode") or "auto").lower() != "off"
        per_cue_enabled_flag = bool(ocr_cfg.get("per_cue_enabled", True))
        use_per_cue_ocr = ocr_enabled and per_cue_enabled_flag and (
            spec_defines_cue_boxes
            or any(isinstance(c.get("cover_box"), dict) or bool(c.get("cover_boxes")) for c in per_cue_ocr)
        )

        # Lớp tĩnh (toàn video): chỉ vẽ static_boxes khi biên tập bật tường minh (enabled != False) và không dùng per-cue hoặc mode=custom
        static_canvas = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
        has_static_draw = False
        scaled_static_ocr: list[dict[str, Any]] = []
        allow_static_boxes = (
            ocr_enabled
            and bool(static_ocr_boxes)
            and (
                str(ocr_cfg.get("mode") or "").lower() == "custom"
                or (not spec_defines_cue_boxes and not use_per_cue_ocr)
            )
        )
        if allow_static_boxes:
            for sb in static_ocr_boxes:
                if not isinstance(sb, dict) or sb.get("enabled") is False:
                    continue
                tb = _transform_box_to_canvas(sb, tf)
                scaled_static_ocr.append(tb)
                static_canvas = _draw_rounded_textbox_on_image(
                    static_canvas, tb, str(sb.get("text_vi") or ""), ocr_style, debug_outer_raw=False
                )
                has_static_draw = True

        if banner_cfg.get("enabled"):
            static_canvas = _draw_header_banner(static_canvas, banner_cfg)
            has_static_draw = True
        if wm_cfg.get("enabled") and str(wm_cfg.get("text") or "").strip():
            static_canvas = _draw_channel_watermark(static_canvas, wm_cfg)
            has_static_draw = True

        if has_static_draw:
            static_png = tmp_dir / "overlay_static.png"
            static_canvas.save(static_png)
            overlays.append((static_png, None, None))

        def _merge_canvas_boxes_to_single(boxes: list[dict[str, Any]], *, pad_x: int = 32, pad_y: int = 10) -> dict[str, Any]:
            """Gộp nhiều mảnh hộp OCR trên cùng dải thành 1 hộp duy nhất + bù lề che kín chữ Trung 2 bên."""
            primary = max(boxes, key=lambda b: int(b["w"]))
            p_cy = primary["y"] + primary["h"] / 2.0
            same_band = [
                b for b in boxes
                if abs((b["y"] + b["h"] / 2.0) - p_cy) <= max(140.0, primary["h"] * 2.4)
            ] or [primary]
            x1 = max(16, min(int(b["x"]) for b in same_band) - pad_x)
            y1 = max(0, min(int(b["y"]) for b in same_band) - pad_y)
            x2 = min(out_w - 16, max(int(b["x2"]) for b in same_band) + pad_x)
            y2 = min(out_h, max(int(b["y2"]) for b in same_band) + pad_y)
            return {
                **primary,
                "coord_space": "output",
                "x": x1,
                "y": y1,
                "x2": x2,
                "y2": y2,
                "w": max(80, x2 - x1),
                "h": max(48, y2 - y1),
                "line_count": 1,
            }

        # Lớp động từng câu (2 lượt):
        # Lượt 1: Gom hộp hợp lệ cho từng câu (tắt bằng hide_box=true / box_enabled=false / box=null / box.enabled=false / boxes=[] -> TẮT HẲN!)
        ocr_cue_by_id = {c.get("id"): c for c in per_cue_ocr}
        sub_enabled = bool(sub_cfg.get("enabled", True))
        avoid_dup = bool(sub_cfg.get("avoid_duplicate_when_ocr_active", True))
        cue_boxes_drawn = 0

        sync_sub_to_audio = bool(voice_cfg.get("sync_subtitles_to_audio", True))
        sorted_audio_idxs = sorted(actual_audio_spans.keys())
        next_audio_start_by_idx: dict[int, float] = {}
        for pos, a_idx in enumerate(sorted_audio_idxs):
            if pos + 1 < len(sorted_audio_idxs):
                next_audio_start_by_idx[a_idx] = actual_audio_spans[sorted_audio_idxs[pos + 1]][0]

        resolved_cue_entries: list[dict[str, Any]] = []
        for idx, cue in enumerate(clean_cues):
            orig_t0 = max(0.0, float(cue["start"]))
            orig_t1 = min(total_dur, float(cue["end"]))
            if sync_sub_to_audio and idx in actual_audio_spans:
                # Khóa mốc chữ phụ đề khớp 1-1 từng mili-giây theo đúng thời gian giọng dub thực tế!
                a_t0, a_t1 = actual_audio_spans[idx]
                t0 = max(0.0, a_t0)
                t1 = min(total_dur, a_t1)
                nxt_a0 = next_audio_start_by_idx.get(idx)
                if nxt_a0 is not None and t1 > nxt_a0 - 0.015:
                    t1 = max(t0 + 0.05, nxt_a0 - 0.015)
            else:
                t0, t1 = orig_t0, orig_t1
            if t1 <= t0 + 0.02:
                continue
            txt = str(cue.get("text_vi") or "").strip()

            # BIÊN TẬP GHI ĐÈ TUYỆT ĐỐI 100%:
            # - Nếu có khóa `box` trên cue -> `box` LUÔN THẮNG (bỏ qua mọi `boxes` cũ hay `ocr_mask.per_cue_boxes`!)
            # - Bất kỳ tín hiệu tắt nào (hide_box=true, box_enabled=false, box=null, box.enabled=false, boxes=[]) -> TẮT HẲN 0 HỘP!
            cue_has_box_key = "box" in cue
            cue_has_boxes_key = "boxes" in cue
            cue_explicitly_disabled = (
                bool(cue.get("hide_box"))
                or cue.get("box_enabled") is False
                or (cue_has_box_key and (cue["box"] is None or (isinstance(cue["box"], dict) and cue["box"].get("enabled") is False)))
                or (not cue_has_box_key and cue_has_boxes_key and (not isinstance(cue["boxes"], list) or len(cue["boxes"]) == 0))
            )

            scaled_cboxes: list[dict[str, Any]] = []
            if use_per_cue_ocr and not cue_explicitly_disabled:
                if cue_has_box_key:
                    mb = cue["box"]
                    if isinstance(mb, dict) and mb.get("enabled") is not False:
                        scaled_cboxes = [
                            _transform_box_to_canvas(
                                {**mb, "coord_space": mb.get("coord_space") or ("pct" if ("x_pct" in mb and "x" not in mb) else "output")},
                                tf,
                            )
                        ]
                elif cue_has_boxes_key:
                    manual_list = [b for b in (cue["boxes"] or []) if isinstance(b, dict) and b.get("enabled") is not False]
                    scaled_cboxes = [
                        _transform_box_to_canvas(
                            {**mb, "coord_space": mb.get("coord_space") or ("pct" if ("x_pct" in mb and "x" not in mb) else "output")},
                            tf,
                        )
                        for mb in manual_list
                    ]
                elif not spec_defines_cue_boxes:
                    # Chỉ fallback OCR sơ bộ khi edit_spec hoàn toàn chưa có cấu hình cues[].box; và luôn gộp thành ĐÚNG 1 hộp!
                    matched_ocr = ocr_cue_by_id.get(cue.get("id")) or (per_cue_ocr[idx] if idx < len(per_cue_ocr) else None)
                    raw_cboxes = (
                        (matched_ocr.get("cover_boxes") or ([matched_ocr["cover_box"]] if matched_ocr.get("cover_box") else []))
                        if isinstance(matched_ocr, dict)
                        else []
                    )
                    converted = [
                        _transform_box_to_canvas({**cb, "coord_space": cb.get("coord_space") or "source"}, tf)
                        for cb in raw_cboxes
                        if isinstance(cb, dict)
                    ]
                    if converted:
                        scaled_cboxes = [_merge_canvas_boxes_to_single(converted)]

                if len(scaled_cboxes) > 1 and ocr_style.get("wrap") is False and not cue_has_boxes_key:
                    scaled_cboxes = [_merge_canvas_boxes_to_single(scaled_cboxes, pad_x=0, pad_y=0)]

            resolved_cue_entries.append(
                {
                    "idx": idx,
                    "cue": cue,
                    "t0": t0,
                    "t1": t1,
                    "orig_t0": orig_t0,
                    "orig_t1": orig_t1,
                    "text": txt,
                    "boxes": scaled_cboxes,
                }
            )

        # Global Optimization (option bật cho kênh narrative): đồng bộ cỡ chữ 42px, độ cao, trục Y & màu (KHÔNG ép rộng width!)
        global_opt_cfg = ocr_cfg.get("global_optimize") if isinstance(ocr_cfg.get("global_optimize"), dict) else {}
        global_opt_enabled = bool(global_opt_cfg.get("enabled", False))
        # Chụp nhanh tọa độ hộp OCR gốc trước khi thu gọn chiều rộng -> làm dự phòng cho Lớp 1 blur theo mốc video gốc
        pre_tight_cue_bounds: list[dict[str, Any]] = []
        disabled_intervals: list[tuple[float, float]] = []
        for entry in resolved_cue_entries:
            if entry["boxes"]:
                for b in entry["boxes"]:
                    pre_tight_cue_bounds.append(
                        {
                            "start": entry["orig_t0"],
                            "end": entry["orig_t1"],
                            "x": int(b["x"]),
                            "y": int(b["y"]),
                            "w": int(b["w"]),
                            "h": int(b["h"]),
                            "coord_space": "output",
                        }
                    )
            else:
                disabled_intervals.append((entry["orig_t0"], entry["orig_t1"]))

        global_opt_summary: Optional[dict[str, Any]] = None
        if global_opt_enabled:
            global_opt_summary = optimize_global_cue_boxes(
                resolved_cue_entries,
                opt_cfg=global_opt_cfg,
                base_style=ocr_style,
                out_w=out_w,
                out_h=out_h,
            )

        # Lớp 1 (Hướng A): Làm mờ chọn lọc (boxblur) riêng vùng chữ Trung phụ đề theo mốc [t0, t1)
        blur_enabled = ocr_enabled and bool(blur_layer_cfg.get("enabled", True))
        blur_strength = int(blur_layer_cfg.get("blur_strength") or 14)
        effective_blur_spans: list[dict[str, Any]] = []
        has_any_active_cue_box = any(bool(e["boxes"]) for e in resolved_cue_entries)
        if blur_enabled:
            if raw_blur_spans:
                for sp in raw_blur_spans:
                    if not isinstance(sp, dict):
                        continue
                    s0 = max(0.0, float(sp.get("start", 0.0)))
                    s1 = min(total_dur, float(sp.get("end", s0)))
                    if s1 <= s0 + 0.03:
                        continue
                    # Bỏ qua blur span nếu toàn bộ câu trong khung hình đã bị biên tập tắt hẳn
                    if spec_defines_cue_boxes and not has_any_active_cue_box and not blur_layer_cfg.get("force_all"):
                        continue
                    mid_t = (s0 + s1) / 2.0
                    if any(d0 <= mid_t <= d1 for d0, d1 in disabled_intervals) and not blur_layer_cfg.get("force_all"):
                        continue
                    tb = _transform_box_to_canvas(
                        {**sp, "coord_space": sp.get("coord_space") or "source"},
                        tf,
                    )
                    effective_blur_spans.append({**tb, "start": round(s0, 3), "end": round(s1, 3)})
            elif pre_tight_cue_bounds:
                # Fallback an toàn cho edit_spec cũ chưa có chinese_blur_spans: kẹp đúng dải Y*/H* chuẩn để không chạm bao bì phía trên!
                canon_y = global_opt_summary.get("y") if isinstance(global_opt_summary, dict) else None
                canon_h = global_opt_summary.get("h") if isinstance(global_opt_summary, dict) else None
                for bnd in pre_tight_cue_bounds:
                    by = int(canon_y) if canon_y is not None else int(bnd["y"])
                    bh = int(canon_h) if canon_h is not None else int(bnd["h"])
                    effective_blur_spans.append({**bnd, "y": by, "h": bh, "y2": min(out_h, by + bh)})

        video_after_blur = tmp_dir / "video_blurred.mp4"
        if effective_blur_spans:
            _apply_selective_blur_spans(
                base_mp4,
                effective_blur_spans,
                video_after_blur,
                out_w=out_w,
                out_h=out_h,
                blur_strength=blur_strength,
            )
        else:
            video_after_blur = base_mp4

        # Tham số Tự động tách câu dài theo thời gian + Hộp tiếng Việt ôm sát chữ (Lớp 2)
        split_enabled = bool(
            global_opt_cfg.get("split_long_cues")
            if (global_opt_enabled and "split_long_cues" in global_opt_cfg)
            else ocr_cfg.get("split_long_cues", True)
        )
        split_max_chars = max(
            18,
            int(
                global_opt_cfg.get("max_chars_per_cue")
                if (global_opt_enabled and global_opt_cfg.get("max_chars_per_cue") is not None)
                else (ocr_cfg.get("max_chars_per_cue") or 38)
            ),
        )
        pill_max_width_pct = float(
            global_opt_cfg.get("max_width_pct")
            if (global_opt_enabled and global_opt_cfg.get("max_width_pct") is not None)
            else ocr_cfg.get("max_width_pct", 0.86)
        )
        lock_width_active = global_opt_enabled and (
            bool(global_opt_cfg.get("lock_width", False)) or (global_opt_cfg.get("w") is not None)
        )
        tight_width_active = (not lock_width_active) and bool(
            global_opt_cfg.get("tight_width", True)
            if global_opt_enabled
            else ocr_cfg.get("tight_width", True)
        )
        canonical_cx = (
            float(global_opt_summary["canonical_cx"])
            if isinstance(global_opt_summary, dict) and global_opt_summary.get("canonical_cx") is not None
            else None
        )
        total_visual_chunks = 0

        # Lượt 2: Vẽ PNG overlay Lớp 2 từng nhịp (tự tách câu Việt quá dài theo thời gian, giữ cỡ chữ to rõ & hộp ôm sát chữ!)
        for entry in resolved_cue_entries:
            idx = entry["idx"]
            t0, t1, txt = entry["t0"], entry["t1"], entry["text"]
            scaled_cboxes = entry["boxes"]

            if scaled_cboxes:
                if len(scaled_cboxes) == 1:
                    cb0 = scaled_cboxes[0]
                    raw_text = str(cb0.get("text_vi") or txt)
                    cb_font_family = str(cb0.get("font_family") or ocr_style.get("font_family") or "BeVietnamPro-ExtraBold")
                    cb_font_size = int(cb0.get("font_size") or ocr_style.get("font_size") or 42)
                    cb_wrap = bool(cb0.get("wrap") if cb0.get("wrap") is not None else ocr_style.get("wrap", False))
                    side_pad_px = max(48, int(round(cb_font_size * 1.25)))
                    margin_px = max(20, int(round(out_w * 0.03)))
                    max_pill_w = min(out_w - 2 * margin_px, max(240, int(round(out_w * pill_max_width_pct))))
                    max_text_w = max(160, max_pill_w - side_pad_px)

                    if split_enabled and not cb_wrap and not cb0.get("pin_custom") and raw_text.strip():
                        timed_chunks = split_visual_cue_by_time(
                            raw_text,
                            t0,
                            t1,
                            font_family=cb_font_family,
                            font_size=cb_font_size,
                            max_width_px=max_text_w,
                            max_chars=split_max_chars,
                        )
                    else:
                        timed_chunks = [(t0, t1, raw_text)]

                    box_cx = canonical_cx if (global_opt_enabled and canonical_cx is not None) else (
                        float(cb0["x"]) + float(cb0["w"]) / 2.0
                    )
                    for sub_i, (st0, st1, chunk_txt) in enumerate(timed_chunks):
                        draw_box = dict(cb0)
                        if tight_width_active and not draw_box.get("pin_custom") and not cb_wrap:
                            draw_box = _compute_tight_pill_box(
                                draw_box,
                                chunk_txt,
                                font_family=cb_font_family,
                                font_size=cb_font_size,
                                out_w=out_w,
                                center_x=box_cx,
                                max_width_pct=pill_max_width_pct,
                                side_pad_px=side_pad_px,
                            )
                        cue_canvas = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
                        cue_canvas = _draw_rounded_textbox_on_image(cue_canvas, draw_box, chunk_txt, ocr_style)
                        cue_boxes_drawn += 1
                        total_visual_chunks += 1
                        cpng = tmp_dir / f"overlay_cue_{idx:03d}_{sub_i:02d}.png"
                        cue_canvas.save(cpng)
                        overlays.append((cpng, st0, st1))
                else:
                    cue_canvas = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
                    row_texts = [
                        str(cb.get("text_vi") or rtxt)
                        for cb, rtxt in zip(scaled_cboxes, _split_text_across_rows(txt, scaled_cboxes))
                    ]
                    for cb, rtxt in zip(scaled_cboxes, row_texts):
                        cue_canvas = _draw_rounded_textbox_on_image(cue_canvas, cb, rtxt, ocr_style)
                        cue_boxes_drawn += 1
                    total_visual_chunks += 1
                    cpng = tmp_dir / f"overlay_cue_{idx:03d}.png"
                    cue_canvas.save(cpng)
                    overlays.append((cpng, t0, t1))
            elif sub_enabled and txt:
                sub_font_family = str(sub_cfg.get("font_family") or "BeVietnamPro-ExtraBold")
                sub_font_size = int(sub_cfg.get("font_size") or 42)
                sub_max_w = int(round(out_w * float(sub_cfg.get("max_width_pct", 0.86)))) - 48
                if split_enabled and not bool(sub_cfg.get("wrap", False)):
                    timed_chunks = split_visual_cue_by_time(
                        txt,
                        t0,
                        t1,
                        font_family=sub_font_family,
                        font_size=sub_font_size,
                        max_width_px=max(160, sub_max_w),
                        max_chars=split_max_chars,
                    )
                else:
                    timed_chunks = [(t0, t1, txt)]
                for sub_i, (st0, st1, chunk_txt) in enumerate(timed_chunks):
                    cue_canvas = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
                    cue_canvas = _draw_subtitle_pill(cue_canvas, chunk_txt, sub_cfg, avoid_boxes=list(scaled_static_ocr))
                    total_visual_chunks += 1
                    cpng = tmp_dir / f"overlay_cue_{idx:03d}_{sub_i:02d}.png"
                    cue_canvas.save(cpng)
                    overlays.append((cpng, st0, st1))

        video_composited = tmp_dir / "video_composited.mp4"
        _apply_overlays_chunked(video_after_blur, overlays, video_composited)

        # 4. Mix âm thanh chuẩn phòng thu (Auto-Ducking nền gốc/BGM + Dubbing + SFX + -14 LUFS)
        dub_wav = tmp_dir / "dub_master.wav"
        has_dub = bool(dub_events)
        if has_dub:
            assemble_pcm_timeline(dub_events, total_duration=total_dur, out_wav=dub_wav)

        sfx_wav = tmp_dir / "sfx_master.wav"
        has_sfx = bool(sfx_events)
        if has_sfx:
            assemble_pcm_timeline(sfx_events, total_duration=total_dur, out_wav=sfx_wav)

        # Nguồn nền gốc (ưu tiên Demucs bgm.wav nếu bật và tồn tại)
        bgm_demucs_path = Path(str(spec["bgm_wav"])) if spec.get("bgm_wav") else None
        use_demucs = bool(audio_cfg.get("use_demucs_bgm", True)) and bgm_demucs_path and bgm_demucs_path.exists()
        orig_vol = max(0.0, float(audio_cfg.get("original_volume", 0.35)))
        extra_bgm_path = _resolve_asset_file("bgm", audio_cfg.get("bgm_track"))
        bgm_vol = max(0.0, float(audio_cfg.get("bgm_volume", 0.14)))
        bgm_start = max(0.0, float(audio_cfg.get("bgm_start_sec", 0.0)))
        duck_on = bool(audio_cfg.get("ducking_enabled", True)) and has_dub
        duck_ratio = max(2.0, min(16.0, float(audio_cfg.get("ducking_ratio", 6.0))))
        target_lufs = float(audio_cfg.get("normalize_lufs") or -14.0)

        a_inputs: list[str] = ["-i", str(video_composited)]
        fc_audio: list[str] = []
        bed_labels: list[str] = []
        next_in = 1

        if use_demucs and orig_vol > 0:
            a_inputs.extend(["-i", str(bgm_demucs_path)])
            if slice_meta:
                bgm_trim = f"atrim=start={slice_start:.3f}:end={slice_end:.3f},asetpts=PTS-STARTPTS"
                spd = max(0.5, min(2.0, float(output_cfg.get("speed") or 1.0)))
                if abs(spd - 1.0) > 1e-3:
                    bgm_trim += f",{_format_atempo_chain(spd)}"
            else:
                bgm_trim = f"atrim=0:{total_dur:.3f},asetpts=PTS-STARTPTS"
            fc_audio.append(
                f"[{next_in}:a]{bgm_trim},volume={orig_vol:.3f},aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[bed_orig]"
            )
            bed_labels.append("[bed_orig]")
            next_in += 1
        elif tf["has_audio"] and orig_vol > 0:
            fc_audio.append(
                f"[0:a]volume={orig_vol:.3f},aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[bed_orig]"
            )
            bed_labels.append("[bed_orig]")

        if extra_bgm_path and bgm_vol > 0:
            a_inputs.extend(["-stream_loop", "-1", "-ss", f"{bgm_start:.2f}", "-i", str(extra_bgm_path)])
            fc_audio.append(
                f"[{next_in}:a]atrim=0:{total_dur:.3f},asetpts=PTS-STARTPTS,volume={bgm_vol:.3f},aformat=sample_fmts=fltp:sample_rates=44100:channel_layouts=stereo[bed_bgm]"
            )
            bed_labels.append("[bed_bgm]")
            next_in += 1

        dub_idx: Optional[int] = None
        if has_dub:
            a_inputs.extend(["-i", str(dub_wav)])
            dub_idx = next_in
            next_in += 1

        sfx_idx: Optional[int] = None
        if has_sfx:
            a_inputs.extend(["-i", str(sfx_wav)])
            sfx_idx = next_in
            next_in += 1

        final_mix_labels: list[str] = []
        if bed_labels:
            if len(bed_labels) == 1:
                fc_audio.append(f"{bed_labels[0]}acopy[bed_sum]")
            else:
                fc_audio.append(f"{''.join(bed_labels)}amix=inputs={len(bed_labels)}:duration=first:normalize=0[bed_sum]")
            if duck_on and dub_idx is not None:
                fc_audio.append(f"[{dub_idx}:a]asplit=2[dub_key][dub_main]")
                fc_audio.append(
                    f"[bed_sum][dub_key]sidechaincompress=threshold=0.02:ratio={duck_ratio:.1f}:attack=40:release=350[bed_ducked]"
                )
                final_mix_labels.extend(["[bed_ducked]", "[dub_main]"])
            else:
                final_mix_labels.append("[bed_sum]")
                if dub_idx is not None:
                    final_mix_labels.append(f"[{dub_idx}:a]")
        elif dub_idx is not None:
            final_mix_labels.append(f"[{dub_idx}:a]")

        if sfx_idx is not None:
            final_mix_labels.append(f"[{sfx_idx}:a]")

        if final_mix_labels:
            if len(final_mix_labels) == 1:
                fc_audio.append(
                    f"{final_mix_labels[0]}loudnorm=I={target_lufs:.1f}:TP=-1.5:LRA=11[aout]"
                )
            else:
                fc_audio.append(
                    f"{''.join(final_mix_labels)}amix=inputs={len(final_mix_labels)}:duration=longest:normalize=0,"
                    f"loudnorm=I={target_lufs:.1f}:TP=-1.5:LRA=11[aout]"
                )
            cmd_final = [
                "ffmpeg", "-y", *a_inputs,
                "-filter_complex", ";".join(fc_audio),
                "-map", "0:v", "-map", "[aout]",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                "-shortest", "-movflags", "+faststart", "-map_metadata", "-1",
                str(out_mp4),
            ]
            subprocess.run(cmd_final, check=True, capture_output=True, timeout=300)
        else:
            shutil.copy2(video_composited, out_mp4)

        # 5. Xuất 1 khung ảnh đại diện + render_manifest.json để Muse & chủ kênh duyệt nhanh
        preview_jpg = out_mp4.with_name(f"{out_mp4.stem}_preview.jpg")
        snap_t = min(max(0.5, total_dur * 0.25), max(0.1, total_dur - 0.2))
        subprocess.run(
            ["ffmpeg", "-y", "-ss", f"{snap_t:.2f}", "-i", str(out_mp4), "-frames:v", "1", "-q:v", "3", str(preview_jpg)],
            capture_output=True,
            timeout=30,
        )

        final_w, final_h, final_dur = _probe_video_geometry(out_mp4)
        manifest = {
            "status": "ok",
            "target": spec.get("target"),
            "output_mp4": str(out_mp4),
            "preview_jpg": str(preview_jpg) if preview_jpg.exists() else None,
            "file_size_mb": round(out_mp4.stat().st_size / (1024 * 1024), 2),
            "video": {"width": final_w, "height": final_h, "duration_seconds": round(final_dur, 3)},
            "voice_mode": voice_mode,
            "cues_rendered": len(voices_used),
            "voices_used": voices_used,
            "voice_warnings": voice_warnings,
            "tts_cache": {
                "enabled": tts_cache_enabled,
                "hits": tts_cache_hits,
                "misses": tts_cache_misses,
                "cache_dir": str(tts_cache_dir) if tts_cache_dir else None,
            },
            "ocr_boxes_applied": len(scaled_static_ocr) + cue_boxes_drawn,
            "static_boxes_drawn": len(scaled_static_ocr),
            "cue_boxes_drawn": cue_boxes_drawn,
            "blur_chinese_layer": {
                "enabled": blur_enabled,
                "blur_strength": blur_strength,
                "spans_applied": len(effective_blur_spans),
            },
            "visual_cues_split": {
                "enabled": split_enabled,
                "max_chars": split_max_chars,
                "tight_width": tight_width_active,
                "input_cues": len(resolved_cue_entries),
                "rendered_chunks": total_visual_chunks,
            },
            "global_optimize": global_opt_summary,
            "test_slice": slice_meta,
            "audio_ducking": duck_on,
            "extra_bgm": str(extra_bgm_path.name) if extra_bgm_path else None,
            "sfx_count": len(sfx_events),
        }
        manifest_path = out_mp4.with_name(f"{out_mp4.stem}_manifest.json")
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        manifest["manifest_path"] = str(manifest_path)
        return manifest
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
