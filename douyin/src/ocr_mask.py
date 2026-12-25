"""OCR nhận diện vùng chữ cháy (hardsub tiếng Trung) & sinh khung Textbox che phủ (area >= burned_text) cho Template biên tập."""

from __future__ import annotations

import json
import math
from pathlib import Path
import shutil
import subprocess
from typing import Any, Optional

from PIL import Image, ImageDraw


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
    max_frames: int = 90,
) -> list[tuple[float, Path]]:
    """Trích các khung hình đại diện bằng ffmpeg (tự giãn fps nếu video quá dài để luôn chạy nhanh trên CPU)."""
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


def compute_safe_cover_box(
    boxes: list[dict[str, float]],
    *,
    frame_w: int,
    frame_h: int,
    pad_x_ratio: float = 0.035,
    pad_y_ratio: float = 0.018,
    center_horizontally: bool = True,
    min_width_ratio: float = 0.45,
) -> Optional[dict[str, Any]]:
    """Tính khung Textbox che phủ đảm bảo TUYỆT ĐỐI bao trọn 100% vùng chữ cháy (area_box >= area_text)."""
    if not boxes:
        return None

    raw_x1 = min(b["x1"] for b in boxes)
    raw_y1 = min(b["y1"] for b in boxes)
    raw_x2 = max(b["x2"] for b in boxes)
    raw_y2 = max(b["y2"] for b in boxes)

    raw_w = max(1.0, raw_x2 - raw_x1)
    raw_h = max(1.0, raw_y2 - raw_y1)
    raw_area = raw_w * raw_h

    pad_x = max(16.0, frame_w * pad_x_ratio)
    pad_y = max(12.0, frame_h * pad_y_ratio)

    x1 = max(0.0, raw_x1 - pad_x)
    y1 = max(0.0, raw_y1 - pad_y)
    x2 = min(float(frame_w), raw_x2 + pad_x)
    y2 = min(float(frame_h), raw_y2 + pad_y)

    # Căn đối xứng trục ngang & mở rộng tối thiểu theo template để chữ Việt đẹp mắt mà vẫn >= vùng chữ gốc
    if center_horizontally:
        half_span = max(
            abs(frame_w / 2.0 - x1),
            abs(x2 - frame_w / 2.0),
            (frame_w * min_width_ratio) / 2.0,
        )
        x1 = max(16.0, frame_w / 2.0 - half_span)
        x2 = min(float(frame_w) - 16.0, frame_w / 2.0 + half_span)
        # Bảo vệ lần cuối: không bao giờ hẹp hơn vùng chữ cháy gốc
        x1 = min(x1, max(0.0, raw_x1 - 8.0))
        x2 = max(x2, min(float(frame_w), raw_x2 + 8.0))

    ix1 = int(math.floor(x1))
    iy1 = int(math.floor(y1))
    ix2 = int(math.ceil(x2))
    iy2 = int(math.ceil(y2))
    bw = max(1, ix2 - ix1)
    bh = max(1, iy2 - iy1)
    box_area = bw * bh

    # Gợi ý cỡ chữ tiếng Việt cân đối theo chiều cao hộp che
    recommended_font_size = max(36, min(84, int(round(bh * 0.42))))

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


def cluster_burned_text_zones(
    frame_detections: list[dict[str, Any]],
    *,
    frame_w: int,
    frame_h: int,
    min_frame_hits: int = 2,
) -> dict[str, Any]:
    """Phân tách vùng chữ cháy cố định (phụ đề dưới + banner trên), loại bỏ chữ biển hiệu nền lướt qua."""
    sub_boxes: list[dict[str, float]] = []
    hdr_boxes: list[dict[str, float]] = []
    sub_frames: set[int] = set()
    hdr_frames: set[int] = set()

    for f_idx, fd in enumerate(frame_detections):
        for b in fd.get("boxes") or []:
            cy_pct = ((b["y1"] + b["y2"]) / 2.0) / max(frame_h, 1)
            bw_pct = (b["x2"] - b["x1"]) / max(frame_w, 1)
            # Bỏ qua nhiễu quá nhỏ (icon góc) hoặc text dọc lệch mép ngoài
            if bw_pct < 0.08:
                continue
            if 0.50 <= cy_pct <= 0.94:
                sub_boxes.append(b)
                sub_frames.add(f_idx)
            elif 0.04 <= cy_pct <= 0.32:
                hdr_boxes.append(b)
                hdr_frames.add(f_idx)

    # Chỉ coi là vùng chữ cháy thật nếu xuất hiện lặp lại >= min_frame_hits khung hình (trừ khi chỉ có 1 frame)
    eff_min = 1 if len(frame_detections) <= 2 else min_frame_hits
    subtitle_box = (
        compute_safe_cover_box(sub_boxes, frame_w=frame_w, frame_h=frame_h)
        if len(sub_frames) >= eff_min
        else None
    )
    header_box = (
        compute_safe_cover_box(hdr_boxes, frame_w=frame_w, frame_h=frame_h, min_width_ratio=0.55)
        if len(hdr_frames) >= eff_min
        else None
    )
    return {
        "subtitle_zone_box": subtitle_box,
        "header_zone_box": header_box,
        "subtitle_frame_ratio": round(len(sub_frames) / max(len(frame_detections), 1), 3),
        "header_frame_ratio": round(len(hdr_frames) / max(len(frame_detections), 1), 3),
    }


def compute_per_cue_boxes(
    frame_detections: list[dict[str, Any]],
    segments: list[dict[str, Any]],
    *,
    frame_w: int,
    frame_h: int,
) -> list[dict[str, Any]]:
    """Tính khung che sát từng câu thoại trong script_vi.srt (câu nào không có chữ cháy thì box=null)."""
    cues: list[dict[str, Any]] = []
    for seg in segments:
        start_s = float(seg.get("start", 0.0))
        end_s = float(seg.get("end", start_s))
        matched_boxes: list[dict[str, float]] = []
        for fd in frame_detections:
            ts = float(fd.get("ts", 0.0))
            if (start_s - 0.35) <= ts <= (end_s + 0.35):
                for b in fd.get("boxes") or []:
                    cy_pct = ((b["y1"] + b["y2"]) / 2.0) / max(frame_h, 1)
                    if 0.50 <= cy_pct <= 0.94:
                        matched_boxes.append(b)
        box = compute_safe_cover_box(matched_boxes, frame_w=frame_w, frame_h=frame_h) if matched_boxes else None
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


def _draw_preview_image(
    sample_frame: Path,
    raw_boxes: list[dict[str, float]],
    zones: dict[str, Any],
    out_jpg: Path,
) -> Path:
    """Vẽ ảnh kiểm chứng: khung ĐỎ = vùng chữ cháy OCR thấy, khung XANH LÁ = vùng Textbox che phủ (>= chữ cháy)."""
    img = Image.open(sample_frame).convert("RGB")
    draw = ImageDraw.Draw(img)

    for b in raw_boxes:
        draw.rectangle([b["x1"], b["y1"], b["x2"], b["y2"]], outline=(239, 68, 68), width=3)

    for key, label in (("subtitle_zone_box", "SUBTITLE TEXTBOX"), ("header_zone_box", "HEADER TEXTBOX")):
        z = zones.get(key)
        if isinstance(z, dict):
            draw.rectangle([z["x"], z["y"], z["x2"], z["y2"]], outline=(34, 197, 94), width=6)
            draw.text((z["x"] + 8, max(4, z["y"] - 22)), f"{label} ({z['w']}x{z['h']})", fill=(34, 197, 94))

    img.save(out_jpg, quality=88)
    return out_jpg


def _run_rapidocr_on_frames(
    frames: list[tuple[float, Path]],
    *,
    min_confidence: float = 0.5,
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
) -> dict[str, Any]:
    """Chạy trọn quy trình OCR nhận diện chữ cháy -> xuất ocr_mask.json + ocr_mask_preview.jpg cho Muse AI."""
    out_dir.mkdir(parents=True, exist_ok=True)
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
                "subtitle_zone_box": None,
                "header_zone_box": None,
                "per_cue_boxes": [],
            }
            mask_json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            return {"mask_path": str(mask_json_path), "preview_path": None, "data": payload}

        zones = cluster_burned_text_zones(detections, frame_w=frame_w, frame_h=frame_h)
        per_cue = compute_per_cue_boxes(detections, segments or [], frame_w=frame_w, frame_h=frame_h)

        # Chọn frame có nhiều chữ nhất làm ảnh kiểm chứng trực quan
        best_frame_rec = max(detections, key=lambda d: len(d.get("boxes") or []), default=None)
        preview_written: Optional[str] = None
        if best_frame_rec and Path(best_frame_rec["frame"]).exists():
            _draw_preview_image(
                Path(best_frame_rec["frame"]),
                best_frame_rec.get("boxes") or [],
                zones,
                preview_path,
            )
            preview_written = str(preview_path)

        payload = {
            "engine": engine_name,
            "status": "ok",
            "video": {"width": frame_w, "height": frame_h, "duration_seconds": round(duration, 3)},
            "sampled_frames": len(frames),
            "subtitle_zone_box": zones["subtitle_zone_box"],
            "header_zone_box": zones["header_zone_box"],
            "subtitle_frame_ratio": zones["subtitle_frame_ratio"],
            "header_frame_ratio": zones["header_frame_ratio"],
            "template_defaults": {
                "style": "frosted_pill",
                "bg_color": "#0F172AE6",
                "border_radius_px": 22,
                "font_family": "BeVietnamPro-ExtraBold",
                "text_color": "#FFFFFF",
                "highlight_color": "#FACC15",
            },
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
    style: str = "solid",
    color: str = "0x0F172A@0.92",
) -> Path:
    """Tạo sẵn video đã che phủ đúng vùng chữ cháy (frosted blur hoặc hộp màu template) bằng FFmpeg."""
    x, y, w, h = int(box["x"]), int(box["y"]), int(box["w"]), int(box["h"])
    if style == "frosted":
        vf = (
            f"[0:v]split=2[base][blur];"
            f"[blur]crop={w}:{h}:{x}:{y},boxblur=18:3[fg];"
            f"[base][fg]overlay={x}:{y},"
            f"drawbox=x={x}:y={y}:w={w}:h={h}:color=0x0F172A@0.55:t=fill"
        )
        cmd = [
            "ffmpeg", "-y", "-i", str(src_mp4),
            "-filter_complex", vf,
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
            "-c:a", "copy", "-movflags", "+faststart",
            str(dst_mp4),
        ]
    else:
        cmd = [
            "ffmpeg", "-y", "-i", str(src_mp4),
            "-vf", f"drawbox=x={x}:y={y}:w={w}:h={h}:color={color}:t=fill",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
            "-c:a", "copy", "-movflags", "+faststart",
            str(dst_mp4),
        ]
    subprocess.run(cmd, check=True, capture_output=True, timeout=300)
    return dst_mp4
