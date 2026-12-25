"""OCR nhận diện vùng chữ cháy (siết lọc chữ UI nhỏ) & tạo Textbox bo tròn nền trắng chữ đen ôm SÁT VÁCH khung đỏ OCR."""

from __future__ import annotations

import json
import math
from pathlib import Path
import shutil
import subprocess
from typing import Any, Optional

from PIL import Image, ImageColor, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FONT_PATH = REPO_ROOT / "assets" / "fonts" / "BeVietnamPro-ExtraBold.ttf"

# Style mặc định của Textbox (biên tập viên / Muse AI chỉnh thoải mái qua JSON override)
DEFAULT_TEXTBOX_STYLE: dict[str, Any] = {
    "bg_color": "#FFFFFF",       # Nền trắng mặc định
    "bg_opacity": 1.0,           # 0.0 -> 1.0 (1.0 = che kín tuyệt đối chữ cháy bên dưới)
    "text_color": "#111827",     # Chữ đen mặc định
    "border_radius_px": 16,      # Bo tròn góc (pad_x=8, pad_y=6 đảm bảo không lẹm góc khung đỏ)
    "border_color": None,        # Tùy chọn màu viền (vd "#E2E8F0"), None = không viền
    "border_width": 0,
    "pad_x": 8,                  # Lề ngang sát vách khung đỏ OCR (px)
    "pad_y": 6,                  # Lề dọc sát vách khung đỏ OCR (px)
    "font_family": "BeVietnamPro-ExtraBold",
    "font_size": None,           # None = tự tính vừa khít chiều cao khung đỏ
    "min_line_height_pct": 0.022,  # Chặn chữ UI nhỏ (< 2.2% chiều cao khung hình, ~42px trên 1920p)
}


def merge_textbox_style(overrides: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    style = dict(DEFAULT_TEXTBOX_STYLE)
    if isinstance(overrides, dict):
        for k in DEFAULT_TEXTBOX_STYLE:
            if k in overrides and overrides[k] is not None:
                style[k] = overrides[k]
            elif k in overrides and k in ("border_color", "font_size"):
                style[k] = overrides[k]
    return style


def _probe_video_geometry(video_path: Path) -> tuple[int, int, float]:
    """Đọc width, height và duration (giây) của video gốc bằng ffprobe."""
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height:format=duration",
            "-of",
            "json",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        timeout=20,
    )
    data = json.loads(proc.stdout or "{}")
    streams = data.get("streams") or [{}]
    width = int(streams[0].get("width") or 1080)
    height = int(streams[0].get("height") or 1920)
    duration = float((data.get("format") or {}).get("duration") or 0.0)
    return width, height, duration


def sample_video_frames(
    video_path: Path,
    frames_dir: Path,
    *,
    sample_fps: float = 1.0,
    max_frames: int = 80,
) -> list[tuple[float, Path]]:
    """Trích các khung hình đại diện bằng ffmpeg (tự giãn fps nếu video quá dài)."""
    frames_dir.mkdir(parents=True, exist_ok=True)
    _, _, duration = _probe_video_geometry(video_path)
    eff_fps = float(sample_fps)
    if duration > 0 and duration * eff_fps > max_frames:
        eff_fps = max(0.15, max_frames / duration)

    pattern = str(frames_dir / "frame_%04d.jpg")
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(video_path),
            "-vf",
            f"fps={eff_fps:.4f}",
            "-q:v",
            "3",
            pattern,
        ],
        check=True,
        capture_output=True,
        timeout=180,
    )
    files = sorted(frames_dir.glob("frame_*.jpg"))
    step = 1.0 / max(eff_fps, 0.01)
    return [(round(idx * step, 3), fp) for idx, fp in enumerate(files)]


def _polygon_to_bbox(poly: Any) -> Optional[tuple[float, float, float, float]]:
    if not isinstance(poly, (list, tuple)) or len(poly) < 4:
        return None
    try:
        xs = [float(pt[0]) for pt in poly]
        ys = [float(pt[1]) for pt in poly]
        return min(xs), min(ys), max(xs), max(ys)
    except (TypeError, ValueError, IndexError):
        return None


def _has_cjk_or_text(text: str) -> bool:
    s = (text or "").strip()
    if len(s) < 2:
        return False
    return any("\u4e00" <= ch <= "\u9fff" or ch.isalnum() for ch in s)


def filter_ui_noise_boxes(
    boxes: list[dict[str, Any]],
    *,
    frame_w: int,
    frame_h: int,
    min_line_height_pct: float = 0.022,
) -> list[dict[str, Any]]:
    """Loại sạch chữ giao diện điện thoại nhỏ (status bar, nút bấm, icon, mép dưới cùng, ký hiệu đơn lẻ)."""
    min_h = max(14.0, frame_h * float(min_line_height_pct))
    max_h = frame_h * 0.16  # 1 dòng chữ đơn không thể cao quá 16% màn hình
    kept: list[dict[str, Any]] = []
    for b in boxes:
        x1, y1, x2, y2 = float(b["x1"]), float(b["y1"]), float(b["x2"]), float(b["y2"])
        bw = x2 - x1
        bh = y2 - y1
        if bw <= 0 or bh <= 0:
            continue
        # Loại chữ UI quá nhỏ (chữ điện thoại/comment/watermark nhỏ) hoặc box rác méo
        if bh < min_h or bh > max_h:
            continue
        if bw / max(frame_w, 1) < 0.08:
            continue
        # Loại dòng chữ sát mép trên cùng (thanh pin/giờ điện thoại) và sát đáy (thanh home/nav bar)
        cy_pct = ((y1 + y2) / 2.0) / max(frame_h, 1)
        if cy_pct < 0.05 or cy_pct > 0.90:
            continue
        # Loại chữ dọc lệch hẳn sang mép trái/phải (cột icon tim/comment/share quay dính màn hình)
        cx_pct = ((x1 + x2) / 2.0) / max(frame_w, 1)
        if cx_pct > 0.88 and (bw / max(frame_w, 1)) < 0.18:
            continue
        kept.append(b)
    return kept


def compute_tight_cover_box(
    boxes: list[dict[str, float]],
    *,
    frame_w: int,
    frame_h: int,
    pad_x: int = 8,
    pad_y: int = 6,
) -> Optional[dict[str, Any]]:
    """Đè SÁT VÁCH đúng khung đỏ OCR (KHÔNG phình rộng thành khung xanh, vẫn cam kết area_box >= area_text)."""
    if not boxes:
        return None

    raw_x1 = min(float(b["x1"]) for b in boxes)
    raw_y1 = min(float(b["y1"]) for b in boxes)
    raw_x2 = max(float(b["x2"]) for b in boxes)
    raw_y2 = max(float(b["y2"]) for b in boxes)

    raw_w = max(1.0, raw_x2 - raw_x1)
    raw_h = max(1.0, raw_y2 - raw_y1)
    raw_area = raw_w * raw_h

    px = max(0, int(pad_x))
    py = max(0, int(pad_y))

    ix1 = max(0, int(math.floor(raw_x1 - px)))
    iy1 = max(0, int(math.floor(raw_y1 - py)))
    ix2 = min(frame_w, int(math.ceil(raw_x2 + px)))
    iy2 = min(frame_h, int(math.ceil(raw_y2 + py)))

    bw = max(1, ix2 - ix1)
    bh = max(1, iy2 - iy1)
    box_area = bw * bh

    recommended_font_size = max(24, min(72, int(round(raw_h * 0.62))))

    return {
        "x": ix1,
        "y": iy1,
        "w": bw,
        "h": bh,
        "x2": ix2,
        "y2": iy2,
        "x_pct": round(ix1 / max(frame_w, 1), 4),
        "y_pct": round(iy1 / max(frame_h, 1), 4),
        "w_pct": round(bw / max(frame_w, 1), 4),
        "h_pct": round(bh / max(frame_h, 1), 4),
        "raw_text_bbox": {
            "x": int(math.floor(raw_x1)),
            "y": int(math.floor(raw_y1)),
            "w": int(math.ceil(raw_w)),
            "h": int(math.ceil(raw_h)),
            "area_px": int(round(raw_area)),
        },
        "box_area_px": int(box_area),
        "coverage_ratio": round(box_area / max(raw_area, 1.0), 3),
        "recommended_font_size": recommended_font_size,
        "sample_hits": len(boxes),
    }


def _pick_dominant_band(
    tagged_boxes: list[tuple[int, dict[str, Any]]],
    *,
    frame_h: int,
    min_frame_hits: int,
) -> list[dict[str, Any]]:
    """Gom các box theo dải tọa độ dọc `y` (tách riêng phụ đề chính khỏi chữ giao diện/chữ nền nằm lệch dải)."""
    if not tagged_boxes:
        return []

    # Sắp theo tâm dọc cy để gom các dòng liền kề nhau thành từng cụm (band)
    ordered = sorted(tagged_boxes, key=lambda pair: (float(pair[1]["y1"]) + float(pair[1]["y2"])) / 2.0)
    bands: list[list[tuple[int, dict[str, Any]]]] = []
    for f_idx, box in ordered:
        bh = max(1.0, float(box["y2"]) - float(box["y1"]))
        cy = (float(box["y1"]) + float(box["y2"])) / 2.0
        placed = False
        for band in bands:
            ys = [(float(b["y1"]) + float(b["y2"])) / 2.0 for _, b in band]
            hs = [max(1.0, float(b["y2"]) - float(b["y1"])) for _, b in band]
            band_cy = sum(ys) / len(ys)
            band_h = max(hs)
            # Chỉ gom chung nếu cách nhau <= 1.75x chiều cao dòng (1–2 dòng phụ đề sát nhau, không nối tới nửa màn hình!)
            if abs(cy - band_cy) <= max(band_h, bh) * 1.75 and (
                max(float(b["y2"]) for _, b in band) - min(float(b["y1"]) for _, b in band)
            ) <= frame_h * 0.18:
                band.append((f_idx, box))
                placed = True
                break
        if not placed:
            bands.append([(f_idx, box)])

    # Chọn dải chữ cháy CHÍNH: xuất hiện ổn định trên nhiều frame nhất × cỡ chữ lớn rõ
    valid_bands = [b for b in bands if len({fi for fi, _ in b}) >= min_frame_hits]
    if not valid_bands:
        return []

    def _band_rank(band: list[tuple[int, dict[str, Any]]]) -> tuple[int, float]:
        unique_frames = len({fi for fi, _ in band})
        avg_h = sum(float(b["y2"]) - float(b["y1"]) for _, b in band) / len(band)
        return (unique_frames, avg_h)

    best_band = max(valid_bands, key=_band_rank)
    return [b for _, b in best_band]


def cluster_burned_text_zones(
    frame_detections: list[dict[str, Any]],
    *,
    frame_w: int,
    frame_h: int,
    min_frame_hits: int = 2,
    style: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Chỉ bắt đúng dải chữ cháy chính (loại chữ UI nhỏ và không gộp lan tỏa nửa màn hình)."""
    st = merge_textbox_style(style)
    min_h_pct = float(st.get("min_line_height_pct", 0.022))
    pad_x = int(st.get("pad_x", 8))
    pad_y = int(st.get("pad_y", 6))

    sub_tagged: list[tuple[int, dict[str, Any]]] = []
    hdr_tagged: list[tuple[int, dict[str, Any]]] = []
    filtered_per_frame: list[dict[str, Any]] = []

    for f_idx, fd in enumerate(frame_detections):
        clean_boxes = filter_ui_noise_boxes(
            fd.get("boxes") or [],
            frame_w=frame_w,
            frame_h=frame_h,
            min_line_height_pct=min_h_pct,
        )
        filtered_per_frame.append({**fd, "boxes": clean_boxes})
        for b in clean_boxes:
            cy_pct = ((float(b["y1"]) + float(b["y2"])) / 2.0) / max(frame_h, 1)
            if 0.38 <= cy_pct <= 0.90:
                sub_tagged.append((f_idx, b))
            elif 0.05 <= cy_pct < 0.38:
                hdr_tagged.append((f_idx, b))

    eff_min = 1 if len(frame_detections) <= 2 else min_frame_hits
    sub_main = _pick_dominant_band(sub_tagged, frame_h=frame_h, min_frame_hits=eff_min)
    hdr_main = _pick_dominant_band(hdr_tagged, frame_h=frame_h, min_frame_hits=eff_min)

    subtitle_box = compute_tight_cover_box(sub_main, frame_w=frame_w, frame_h=frame_h, pad_x=pad_x, pad_y=pad_y)
    header_box = compute_tight_cover_box(hdr_main, frame_w=frame_w, frame_h=frame_h, pad_x=pad_x, pad_y=pad_y)

    sub_frame_count = len({fi for fi, b in sub_tagged if b in sub_main}) if sub_main else 0
    hdr_frame_count = len({fi for fi, b in hdr_tagged if b in hdr_main}) if hdr_main else 0

    return {
        "subtitle_zone_box": subtitle_box,
        "header_zone_box": header_box,
        "subtitle_frame_ratio": round(sub_frame_count / max(len(frame_detections), 1), 3),
        "header_frame_ratio": round(hdr_frame_count / max(len(frame_detections), 1), 3),
        "filtered_detections": filtered_per_frame,
    }


def compute_per_cue_boxes(
    frame_detections: list[dict[str, Any]],
    segments: list[dict[str, Any]],
    *,
    frame_w: int,
    frame_h: int,
    reference_band: Optional[dict[str, Any]] = None,
    style: Optional[dict[str, Any]] = None,
) -> list[dict[str, Any]]:
    """Tính khung che SÁT VÁCH từng câu phụ đề trong script_vi.srt (chỉ bám đúng dải phụ đề chính)."""
    st = merge_textbox_style(style)
    min_h_pct = float(st.get("min_line_height_pct", 0.022))
    pad_x = int(st.get("pad_x", 8))
    pad_y = int(st.get("pad_y", 6))

    ref_y1 = float(reference_band["y"]) - frame_h * 0.04 if isinstance(reference_band, dict) else frame_h * 0.38
    ref_y2 = float(reference_band["y2"]) + frame_h * 0.04 if isinstance(reference_band, dict) else frame_h * 0.90

    cues: list[dict[str, Any]] = []
    for seg in segments:
        start_s = float(seg.get("start", 0.0))
        end_s = float(seg.get("end", start_s))
        matched_boxes: list[dict[str, Any]] = []
        for fd in frame_detections:
            ts = float(fd.get("ts", 0.0))
            if (start_s - 0.35) <= ts <= (end_s + 0.35):
                clean = filter_ui_noise_boxes(
                    fd.get("boxes") or [],
                    frame_w=frame_w,
                    frame_h=frame_h,
                    min_line_height_pct=min_h_pct,
                )
                for b in clean:
                    cy = (float(b["y1"]) + float(b["y2"])) / 2.0
                    if ref_y1 <= cy <= ref_y2:
                        matched_boxes.append(b)
        box = (
            compute_tight_cover_box(matched_boxes, frame_w=frame_w, frame_h=frame_h, pad_x=pad_x, pad_y=pad_y)
            if matched_boxes
            else None
        )
        cues.append(
            {
                "id": seg.get("id"),
                "start": start_s,
                "end": end_s,
                "text_vi": seg.get("text_vi") or seg.get("text_zh") or "",
                "cover_box": box,
            }
        )
    return cues


def _load_font(font_family: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        REPO_ROOT / "assets" / "fonts" / f"{font_family}.ttf",
        DEFAULT_FONT_PATH,
        Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ]
    for path in candidates:
        if path.exists():
            try:
                return ImageFont.truetype(str(path), size=max(14, int(size)))
            except Exception:
                continue
    return ImageFont.load_default()


def _parse_rgba(hex_color: str, opacity: float = 1.0) -> tuple[int, int, int, int]:
    rgb = ImageColor.getrgb(hex_color or "#FFFFFF")
    alpha = max(0, min(255, int(round(float(opacity) * 255))))
    return (rgb[0], rgb[1], rgb[2], alpha)


def _draw_rounded_textbox_on_image(
    base_rgba: Image.Image,
    box: dict[str, Any],
    text: str,
    style: dict[str, Any],
) -> Image.Image:
    """Vẽ hộp bo tròn nền trắng chữ đen (hoặc màu biên tập chỉnh) đè SÁT VÁCH đúng tọa độ khung đỏ."""
    overlay = Image.new("RGBA", base_rgba.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    x1, y1, x2, y2 = int(box["x"]), int(box["y"]), int(box["x2"]), int(box["y2"])
    bw, bh = max(1, x2 - x1), max(1, y2 - y1)
    radius = min(int(style.get("border_radius_px", 18)), bh // 2, bw // 2)

    fill_rgba = _parse_rgba(str(style.get("bg_color") or "#FFFFFF"), float(style.get("bg_opacity", 1.0)))
    border_col = style.get("border_color")
    border_w = int(style.get("border_width") or 0)
    outline_rgba = _parse_rgba(str(border_col), 1.0) if border_col and border_w > 0 else None

    draw.rounded_rectangle([x1, y1, x2, y2], radius=radius, fill=fill_rgba, outline=outline_rgba, width=border_w)

    clean_text = " ".join(str(text or "").split())
    if clean_text:
        font_size = int(style.get("font_size") or box.get("recommended_font_size") or max(24, int(bh * 0.52)))
        font_family = str(style.get("font_family") or "BeVietnamPro-ExtraBold")
        # Tự thu nhẹ cỡ chữ nếu câu tiếng Việt hơi dài hơn chiều rộng hộp
        max_text_w = max(20, bw - 16)
        font = _load_font(font_family, font_size)
        while font_size > 16:
            tb = draw.textbbox((0, 0), clean_text, font=font)
            if (tb[2] - tb[0]) <= max_text_w and (tb[3] - tb[1]) <= max(14, bh - 8):
                break
            font_size -= 2
            font = _load_font(font_family, font_size)

        tb = draw.textbbox((0, 0), clean_text, font=font)
        tw, th = tb[2] - tb[0], tb[3] - tb[1]
        tx = x1 + (bw - tw) / 2.0 - tb[0]
        ty = y1 + (bh - th) / 2.0 - tb[1]
        txt_rgba = _parse_rgba(str(style.get("text_color") or "#111827"), 1.0)
        draw.text((tx, ty), clean_text, font=font, fill=txt_rgba)

    return Image.alpha_composite(base_rgba, overlay)


def _draw_preview_image(
    sample_frame: Path,
    filtered_boxes: list[dict[str, Any]],
    style: dict[str, Any],
    out_jpg: Path,
) -> tuple[Path, list[dict[str, Any]]]:
    """Ảnh duyệt trực quan: vẽ hộp trắng bo tròn chữ đen đè SÁT VÁCH 1-1 lên TỪNG khung đỏ OCR (KHÔNG có khung xanh)."""
    base = Image.open(sample_frame).convert("RGBA")
    frame_w, frame_h = base.size
    pad_x = int(style.get("pad_x", 8))
    pad_y = int(style.get("pad_y", 6))

    red_covers: list[dict[str, Any]] = []
    for idx, b in enumerate(filtered_boxes):
        tight = compute_tight_cover_box([b], frame_w=frame_w, frame_h=frame_h, pad_x=pad_x, pad_y=pad_y)
        if not tight:
            continue
        tight["source_text"] = str(b.get("text") or "")
        red_covers.append(tight)
        sample_txt = "Phụ đề tiếng Việt" if idx == 0 else "Chữ tiếng Việt"
        base = _draw_rounded_textbox_on_image(base, tight, sample_txt, style)

    # Viền mảnh màu đỏ đúng tọa độ khung đỏ OCR gốc để kiểm chứng hộp bo tròn ôm sát 100%
    draw = ImageDraw.Draw(base)
    for b in filtered_boxes:
        draw.rectangle([b["x1"], b["y1"], b["x2"], b["y2"]], outline=(239, 68, 68, 220), width=2)

    base.convert("RGB").save(out_jpg, quality=90)
    return out_jpg, red_covers


def _run_rapidocr_on_frames(
    frames: list[tuple[float, Path]],
    *,
    min_confidence: float = 0.55,
) -> tuple[list[dict[str, Any]], str]:
    """Chạy RapidOCR (ONNX CPU siêu nhẹ) trên danh sách frame."""
    try:
        from rapidocr_onnxruntime import RapidOCR  # type: ignore
    except ImportError:
        return [], "missing_rapidocr"

    engine = RapidOCR()
    detections: list[dict[str, Any]] = []
    for ts, fp in frames:
        res, _ = engine(str(fp))
        boxes: list[dict[str, Any]] = []
        for item in res or []:
            if not isinstance(item, (list, tuple)) or len(item) < 3:
                continue
            poly, text, conf = item[0], str(item[1] or ""), float(item[2] or 0.0)
            if conf < min_confidence or not _has_cjk_or_text(text):
                continue
            bbox = _polygon_to_bbox(poly)
            if bbox is None:
                continue
            x1, y1, x2, y2 = bbox
            boxes.append({"x1": x1, "y1": y1, "x2": x2, "y2": y2, "text": text, "conf": round(conf, 3)})
        detections.append({"ts": ts, "frame": str(fp), "boxes": boxes})
    return detections, "rapidocr_onnx"


def detect_burned_text_mask(
    *,
    video_path: Path,
    out_dir: Path,
    segments: Optional[list[dict[str, Any]]] = None,
    sample_fps: float = 1.0,
    max_frames: int = 80,
    style_overrides: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Quét OCR siết chặt (loại UI nhỏ) -> xuất ocr_mask.json + ocr_mask_preview.jpg (hộp trắng bo tròn sát khung đỏ)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    style = merge_textbox_style(style_overrides)
    frame_w, frame_h, duration = _probe_video_geometry(video_path)
    frames_tmp = out_dir / "_ocr_frames"
    preview_path = out_dir / "ocr_mask_preview.jpg"
    mask_json_path = out_dir / "ocr_mask.json"

    try:
        frames = sample_video_frames(video_path, frames_tmp, sample_fps=sample_fps, max_frames=max_frames)
        detections, engine_name = _run_rapidocr_on_frames(frames)

        if engine_name == "missing_rapidocr":
            payload = {
                "engine": "missing_rapidocr",
                "status": "skipped",
                "note": "Cài `pip install rapidocr-onnxruntime` trên VM để bật OCR nhận diện vùng chữ cháy.",
                "video": {"width": frame_w, "height": frame_h, "duration_seconds": round(duration, 3)},
                "textbox_style": style,
                "subtitle_zone_box": None,
                "header_zone_box": None,
                "per_cue_boxes": [],
            }
            mask_json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            return {"mask_path": str(mask_json_path), "preview_path": None, "data": payload}

        zones = cluster_burned_text_zones(detections, frame_w=frame_w, frame_h=frame_h, style=style)
        filtered_dets = zones["filtered_detections"]
        per_cue = compute_per_cue_boxes(
            filtered_dets,
            segments or [],
            frame_w=frame_w,
            frame_h=frame_h,
            reference_band=zones["subtitle_zone_box"],
            style=style,
        )

        # Chọn frame có chữ phụ đề thật rõ nhất làm ảnh preview (đè sát từng khung đỏ OCR)
        best_frame_rec = max(filtered_dets, key=lambda d: len(d.get("boxes") or []), default=None)
        preview_written: Optional[str] = None
        red_box_covers: list[dict[str, Any]] = []
        if best_frame_rec and Path(best_frame_rec["frame"]).exists():
            _, red_box_covers = _draw_preview_image(
                Path(best_frame_rec["frame"]),
                best_frame_rec.get("boxes") or [],
                style,
                preview_path,
            )
            preview_written = str(preview_path)

        payload = {
            "engine": engine_name,
            "status": "ok",
            "video": {"width": frame_w, "height": frame_h, "duration_seconds": round(duration, 3)},
            "sampled_frames": len(frames),
            "red_box_covers": red_box_covers,
            "subtitle_zone_box": zones["subtitle_zone_box"],
            "header_zone_box": zones["header_zone_box"],
            "subtitle_frame_ratio": zones["subtitle_frame_ratio"],
            "header_frame_ratio": zones["header_frame_ratio"],
            "textbox_style": style,
            "per_cue_boxes": per_cue,
            "preview_image": preview_written,
        }
        mask_json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"mask_path": str(mask_json_path), "preview_path": preview_written, "data": payload}
    finally:
        shutil.rmtree(frames_tmp, ignore_errors=True)


def render_masked_video(
    *,
    src_mp4: Path,
    dst_mp4: Path,
    box: dict[str, Any],
    style: str = "rounded",
    textbox_style: Optional[dict[str, Any]] = None,
    cues: Optional[list[dict[str, Any]]] = None,
) -> Path:
    """Render video đã đè Textbox bo tròn nền trắng chữ đen (hoặc tùy chỉnh biên tập) ôm sát vách vùng chữ cháy."""
    st = merge_textbox_style(textbox_style)
    frame_w, frame_h, _ = _probe_video_geometry(src_mp4)
    tmp_dir = dst_mp4.parent / "_mask_overlays"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    try:
        # Chế độ mặc định 'rounded': vẽ PNG bo tròn sắc nét bằng Pillow (hỗ trợ cả per-cue từng câu SRT lẫn 1 hộp tĩnh)
        if style == "rounded":
            active_cues = [c for c in (cues or []) if isinstance(c.get("cover_box"), dict)]
            if active_cues:
                inputs = ["-i", str(src_mp4)]
                filter_parts: list[str] = []
                prev_stream = "[0:v]"
                for idx, cue in enumerate(active_cues, start=1):
                    png_path = tmp_dir / f"cue_{idx:03d}.png"
                    canvas = Image.new("RGBA", (frame_w, frame_h), (0, 0, 0, 0))
                    drawn = _draw_rounded_textbox_on_image(
                        canvas, cue["cover_box"], str(cue.get("text_vi") or ""), st
                    )
                    drawn.save(png_path)
                    inputs.extend(["-i", str(png_path)])
                    out_label = f"[v{idx}]"
                    t0 = float(cue["start"])
                    t1 = float(cue["end"])
                    filter_parts.append(
                        f"{prev_stream}[{idx}:v]overlay=0:0:enable='between(t,{t0:.3f},{t1:.3f})'{out_label}"
                    )
                    prev_stream = out_label

                cmd = [
                    "ffmpeg", "-y", *inputs,
                    "-filter_complex", ";".join(filter_parts),
                    "-map", prev_stream, "-map", "0:a?",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
                    "-c:a", "copy", "-movflags", "+faststart",
                    str(dst_mp4),
                ]
            else:
                png_path = tmp_dir / "static_box.png"
                canvas = Image.new("RGBA", (frame_w, frame_h), (0, 0, 0, 0))
                drawn = _draw_rounded_textbox_on_image(canvas, box, "", st)
                drawn.save(png_path)
                cmd = [
                    "ffmpeg", "-y", "-i", str(src_mp4), "-i", str(png_path),
                    "-filter_complex", "[0:v][1:v]overlay=0:0[vout]",
                    "-map", "[vout]", "-map", "0:a?",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
                    "-c:a", "copy", "-movflags", "+faststart",
                    str(dst_mp4),
                ]
            subprocess.run(cmd, check=True, capture_output=True, timeout=360)
            return dst_mp4

        x, y, w, h = int(box["x"]), int(box["y"]), int(box["w"]), int(box["h"])
        if style == "frosted":
            vf = (
                f"[0:v]split=2[base][blur];"
                f"[blur]crop={w}:{h}:{x}:{y},boxblur=18:3[fg];"
                f"[base][fg]overlay={x}:{y},"
                f"drawbox=x={x}:y={y}:w={w}:h={h}:color=0xFFFFFF@0.72:t=fill"
            )
            cmd = [
                "ffmpeg", "-y", "-i", str(src_mp4),
                "-filter_complex", vf,
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
                "-c:a", "copy", "-movflags", "+faststart",
                str(dst_mp4),
            ]
        else:
            hex_col = str(st.get("bg_color") or "#FFFFFF").lstrip("#")
            alpha = float(st.get("bg_opacity", 1.0))
            cmd = [
                "ffmpeg", "-y", "-i", str(src_mp4),
                "-vf", f"drawbox=x={x}:y={y}:w={w}:h={h}:color=0x{hex_col}@{alpha:.2f}:t=fill",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
                "-c:a", "copy", "-movflags", "+faststart",
                str(dst_mp4),
            ]
        subprocess.run(cmd, check=True, capture_output=True, timeout=300)
        return dst_mp4
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
