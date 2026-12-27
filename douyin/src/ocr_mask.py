"""OCR nhận diện vùng chữ cháy (siết lọc chữ UI nhỏ) & tạo Textbox bo tròn nền trắng chữ đen ôm SÁT VÁCH khung đỏ OCR."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any, Optional

import httpx
from PIL import Image, ImageColor, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FONT_PATH = REPO_ROOT / "assets" / "fonts" / "BeVietnamPro-ExtraBold.ttf"

# Style mặc định của Textbox (biên tập viên / Muse AI chỉnh thoải mái toàn cục hoặc từng hộp trong edit_spec.json)
DEFAULT_TEXTBOX_STYLE: dict[str, Any] = {
    "layout_mode": "row_by_row", # "row_by_row" (mỗi dòng chữ cháy 1 hộp riêng) | "block"
    "bg_color": "#F9DD4A",       # Nền vàng nổi bật RGB(249, 221, 74) mặc định
    "bg_opacity": 1.0,           # 0.0 -> 1.0 (1.0 = che kín tuyệt đối chữ cháy bên dưới)
    "text_color": "#000000",     # Chữ đen thuần mặc định
    "border_radius_px": 14,      # Bo tròn góc gọn tự nhiên cho từng dòng
    "border_color": None,        # Tùy chọn màu viền (vd "#E2E8F0"), None = không viền
    "border_width": 0,
    "pad_x": 16,                 # Lề ngang rộng an toàn (16px mỗi bên) tránh lộ viền chữ Trung hai bên
    "pad_y": 8,                  # Lề dọc an toàn (8px mỗi bên)
    "min_gap_px": 2,             # Khe hở tối thiểu giữa 2 hộp dòng kế nhau để không bao giờ chồng đè
    "max_merge_height_pct": 0.22,  # Trần chiều cao tối đa khi dùng layout_mode="block"
    "min_cue_gap_sec": 0.02,     # Khoảng nghỉ tối thiểu (giây) giữa 2 câu SRT liên tiếp tránh chồng chữ theo thời gian
    "text_align": "auto",        # "auto" | "center" | "left"
    "wrap": False,               # False = giữ gọn 1 dòng (không tự dàn 2 dòng thừa); True = cho phép xuống dòng
    "auto_expand_width": True,   # Tự mở rộng ngang hộp bo tròn (vẫn che kín 100% chữ gốc) để giữ CỐ ĐỊNH cỡ chữ giữa các câu
    "translate_preview": True,   # Tự dịch chữ Trung OCR -> Việt theo ngữ cảnh liền mạch trên ảnh preview
    "font_family": "BeVietnamPro-ExtraBold",
    "font_size": 36,             # Cỡ chữ cố định đồng đều giữa mọi câu (đặt null nếu muốn tự tính theo chiều cao dòng)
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
    sample_fps: float = 1.5,
    max_frames: int = 450,
    max_width: int = 480,
) -> list[tuple[float, Path]]:
    """Trích khung hình bằng ffmpeg (thu gọn <=480px giúp RapidOCR quét dày 1.5fps nhanh gấp 3-4 lần!)."""
    frames_dir.mkdir(parents=True, exist_ok=True)
    _, _, duration = _probe_video_geometry(video_path)
    eff_fps = float(sample_fps)
    if duration > 0 and duration * eff_fps > max_frames:
        eff_fps = max(0.25, max_frames / duration)

    vf = f"fps={eff_fps:.4f}"
    if max_width and int(max_width) > 0:
        vf += f",scale='min({int(max_width)},iw)':-2"

    pattern = str(frames_dir / "frame_%04d.jpg")
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(video_path),
            "-vf",
            vf,
            "-q:v",
            "3",
            pattern,
        ],
        check=True,
        capture_output=True,
        timeout=240,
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


def _boxes_overlap_or_too_close(a: dict[str, int], b: dict[str, int], min_gap: int) -> bool:
    return (
        a["x"] < b["x2"] + min_gap
        and b["x"] < a["x2"] + min_gap
        and a["y"] < b["y2"] + min_gap
        and b["y"] < a["y2"] + min_gap
    )


def _rebuild_cover_metrics(
    item: dict[str, Any],
    *,
    frame_w: int,
    frame_h: int,
) -> dict[str, Any]:
    """Cập nhật lại toàn bộ chỉ số w/h/pct/coverage sau khi cắt gọt lề tránh chồng lấn."""
    x1 = max(0, min(frame_w - 1, int(item["x"])))
    y1 = max(0, min(frame_h - 1, int(item["y"])))
    x2 = max(x1 + 1, min(frame_w, int(item["x2"])))
    y2 = max(y1 + 1, min(frame_h, int(item["y2"])))
    bw = max(1, x2 - x1)
    bh = max(1, y2 - y1)
    raw = item["raw_text_bbox"]
    raw_area = max(1.0, float(raw["area_px"]))
    box_area = bw * bh
    line_count = max(1, int(item.get("line_count", 1)))
    per_line_h = float(raw["h"]) / line_count
    rec_font = max(18, min(72, int(round(per_line_h * 0.62))))
    return {
        **item,
        "x": x1,
        "y": y1,
        "x2": x2,
        "y2": y2,
        "w": bw,
        "h": bh,
        "x_pct": round(x1 / max(frame_w, 1), 4),
        "y_pct": round(y1 / max(frame_h, 1), 4),
        "w_pct": round(bw / max(frame_w, 1), 4),
        "h_pct": round(bh / max(frame_h, 1), 4),
        "box_area_px": int(box_area),
        "coverage_ratio": round(box_area / raw_area, 3),
        "recommended_font_size": rec_font,
    }


def resolve_box_overlaps(
    raw_boxes: list[dict[str, Any]],
    *,
    frame_w: int,
    frame_h: int,
    pad_x: int = 8,
    pad_y: int = 4,
    min_gap_px: int = 2,
    max_merge_height_pct: float = 0.22,
    layout_mode: str = "row_by_row",
) -> list[dict[str, Any]]:
    """Thuật toán xử lý chống chồng lấn textbox/chữ theo từng dòng (row_by_row mặc định):
    - row_by_row: GIỮ RIÊNG TỪNG DÒNG chữ cháy (mỗi dòng 1 hộp ôm đúng chiều ngang dòng đó, không gộp nhiều dòng
      thành khối chữ nhật to). Chỉ gộp các mảnh bị tách/trùng trên CÙNG 1 DÒNG, còn giữa 2 dòng xếp trên-dưới
      sẽ gọt lề / chia ranh giới tại trung điểm để tuyệt đối 0px chồng lấn mà vẫn che kín chữ gốc.
    - block: gộp các dòng xếp sát thành 1 khối đoạn văn (nếu biên tập chủ động chọn qua JSON).
    """
    if not raw_boxes:
        return []

    max_merge_h = frame_h * float(max_merge_height_pct)
    gap = max(0, int(min_gap_px))
    is_row_mode = str(layout_mode or "row_by_row").lower() != "block"

    # Bước 1: Chuẩn hóa & gộp các mảnh/trùng (row_by_row: CHỈ gộp trên CÙNG 1 DÒNG!)
    groups: list[dict[str, Any]] = []
    for b in raw_boxes:
        x1, y1, x2, y2 = float(b["x1"]), float(b["y1"]), float(b["x2"]), float(b["y2"])
        if x2 <= x1 or y2 <= y1:
            continue
        txt = str(b.get("text") or "").strip()
        groups.append(
            {
                "x1": x1,
                "y1": y1,
                "x2": x2,
                "y2": y2,
                "lines": [txt] if txt else [],
                "merged_count": 1,
                "line_count": 1,
            }
        )

    def _merge_two(a: dict[str, Any], b: dict[str, Any], same_line: bool) -> dict[str, Any]:
        if same_line:
            ordered = [a, b] if a["x1"] <= b["x1"] else [b, a]
            # Nếu 2 box trên cùng dòng trùng đè nặng nhau (detect đúp), giữ text rõ hơn thay vì nhân đôi
            x_ov_m = min(a["x2"], b["x2"]) - max(a["x1"], b["x1"])
            min_w_m = max(1.0, min(a["x2"] - a["x1"], b["x2"] - b["x1"]))
            if (x_ov_m / min_w_m) >= 0.55:
                la = " ".join(ordered[0]["lines"]).strip()
                lb = " ".join(ordered[1]["lines"]).strip()
                merged_lines = ordered[0]["lines"] if len(la) >= len(lb) else ordered[1]["lines"]
            else:
                left_lines = list(ordered[0]["lines"])
                right_lines = list(ordered[1]["lines"])
                if left_lines and right_lines:
                    merged_lines = left_lines[:-1] + [f"{left_lines[-1]} {right_lines[0]}".strip()] + right_lines[1:]
                else:
                    merged_lines = left_lines + right_lines
            line_cnt = max(a["line_count"], b["line_count"])
        else:
            ordered = [a, b] if a["y1"] <= b["y1"] else [b, a]
            y_ov = min(a["y2"], b["y2"]) - max(a["y1"], b["y1"])
            min_h = max(1.0, min(a["y2"] - a["y1"], b["y2"] - b["y1"]))
            if (y_ov / min_h) >= 0.55:
                la = " ".join(ordered[0]["lines"]).strip()
                lb = " ".join(ordered[1]["lines"]).strip()
                merged_lines = ordered[0]["lines"] if len(la) >= len(lb) else ordered[1]["lines"]
                line_cnt = max(a["line_count"], b["line_count"])
            else:
                merged_lines = ordered[0]["lines"] + ordered[1]["lines"]
                line_cnt = a["line_count"] + b["line_count"]
        return {
            "x1": min(a["x1"], b["x1"]),
            "y1": min(a["y1"], b["y1"]),
            "x2": max(a["x2"], b["x2"]),
            "y2": max(a["y2"], b["y2"]),
            "lines": merged_lines,
            "merged_count": a["merged_count"] + b["merged_count"],
            "line_count": line_cnt,
        }

    changed = True
    while changed and len(groups) > 1:
        changed = False
        groups.sort(key=lambda g: (g["y1"], g["x1"]))
        i = 0
        while i < len(groups) and not changed:
            j = i + 1
            while j < len(groups):
                a, b = groups[i], groups[j]
                aw, ah = max(1.0, a["x2"] - a["x1"]), max(1.0, a["y2"] - a["y1"])
                bw, bh = max(1.0, b["x2"] - b["x1"]), max(1.0, b["y2"] - b["y1"])
                x_ov = min(a["x2"], b["x2"]) - max(a["x1"], b["x1"])
                y_ov = min(a["y2"], b["y2"]) - max(a["y1"], b["y1"])
                inter = max(0.0, x_ov) * max(0.0, y_ov)
                iom = inter / max(1.0, min(aw * ah, bw * bh))

                merged_h = max(a["y2"], b["y2"]) - min(a["y1"], b["y1"])
                same_line_y = (y_ov / max(1.0, min(ah, bh))) >= 0.55
                h_gap = max(b["x1"] - a["x2"], a["x1"] - b["x2"])
                v_gap = max(b["y1"] - a["y2"], a["y1"] - b["y2"])

                should_merge = False
                is_same_line = False
                if is_row_mode:
                    # CHẾ ĐỘ ROW-BY-ROW: chỉ gộp hộp trùng/lồng trên cùng 1 dòng hoặc 2 mảnh trên cùng 1 dòng ngang
                    if iom >= 0.70 or (same_line_y and (iom >= 0.40 or x_ov > 0)):
                        should_merge = True
                        is_same_line = True
                    elif same_line_y and h_gap <= max(ah, bh) * 1.15:
                        should_merge = True
                        is_same_line = True
                else:
                    # CHẾ ĐỘ BLOCK: gộp cả các dòng xếp sát thành 1 khối
                    if iom >= 0.40 or (x_ov > 0 and y_ov > 0):
                        should_merge = True
                        is_same_line = same_line_y
                    elif same_line_y and h_gap <= max(ah, bh) * 1.15:
                        should_merge = True
                        is_same_line = True
                    elif x_ov > 0 and 0 <= v_gap < gap and merged_h <= max_merge_h:
                        should_merge = True
                        is_same_line = False

                if should_merge:
                    groups[i] = _merge_two(a, b, same_line=is_same_line)
                    groups.pop(j)
                    changed = True
                    break
                j += 1
            i += 1

    # Bước 2: Dựng cover box sát vách (pad_x, pad_y) cho từng dòng độc lập
    covers: list[dict[str, Any]] = []
    for g in groups:
        c = compute_tight_cover_box(
            [{"x1": g["x1"], "y1": g["y1"], "x2": g["x2"], "y2": g["y2"]}],
            frame_w=frame_w,
            frame_h=frame_h,
            pad_x=pad_x,
            pad_y=pad_y,
        )
        if not c:
            continue
        c["source_lines"] = [ln for ln in g["lines"] if ln]
        c["source_text"] = "\n".join(c["source_lines"]).strip()
        c["merged_count"] = g["merged_count"]
        c["line_count"] = g["line_count"]
        c["overlap_resolved"] = g["merged_count"] > 1
        covers.append(_rebuild_cover_metrics(c, frame_w=frame_w, frame_h=frame_h))

    # Bước 3: Gọt lề / chia ranh giới sạch giữa các dòng kế nhau (KHÔNG gộp thành khối, 0px chồng lấn!)
    for _ in range(16):
        any_fix = False
        n = len(covers)
        for i in range(n):
            for j in range(i + 1, n):
                a, b = covers[i], covers[j]
                if not _boxes_overlap_or_too_close(a, b, gap):
                    continue

                ra, rb = a["raw_text_bbox"], b["raw_text_bbox"]
                ra_x1, ra_y1, ra_x2, ra_y2 = ra["x"], ra["y"], ra["x"] + ra["w"], ra["y"] + ra["h"]
                rb_x1, rb_y1, rb_x2, rb_y2 = rb["x"], rb["y"], rb["x"] + rb["w"], rb["y"] + rb["h"]
                cy_a = (ra_y1 + ra_y2) / 2.0
                cy_b = (rb_y1 + rb_y2) / 2.0
                cx_a = (ra_x1 + ra_x2) / 2.0
                cx_b = (rb_x1 + rb_x2) / 2.0

                # 3a. Hai dòng nằm trên-dưới nhau có khoảng hở gốc >= 0
                if ra_y2 <= rb_y1 or rb_y2 <= ra_y1:
                    top, bot = (a, b) if ra_y2 <= rb_y1 else (b, a)
                    rtop, rbot = top["raw_text_bbox"], bot["raw_text_bbox"]
                    rtop_y2 = rtop["y"] + rtop["h"]
                    rbot_y1 = rbot["y"]
                    raw_gap_y = rbot_y1 - rtop_y2
                    eff_gap = min(gap, max(0, raw_gap_y))
                    mid_y = (rtop_y2 + rbot_y1) / 2.0
                    new_top_y2 = max(rtop_y2, int(math.floor(mid_y - eff_gap / 2.0)))
                    new_bot_y1 = min(rbot_y1, int(math.ceil(mid_y + eff_gap / 2.0)))
                    if new_top_y2 > new_bot_y1:
                        split_y = max(rtop_y2, min(rbot_y1, int(round(mid_y))))
                        new_top_y2 = split_y
                        new_bot_y1 = split_y
                    if top["y2"] > new_top_y2 or bot["y"] < new_bot_y1:
                        top["y2"] = min(top["y2"], new_top_y2)
                        bot["y"] = max(bot["y"], new_bot_y1)
                        top["overlap_resolved"] = True
                        bot["overlap_resolved"] = True
                        any_fix = True
                # 3b. Hai hộp nằm trái-phải nhau có khoảng hở gốc >= 0
                elif ra_x2 <= rb_x1 or rb_x2 <= ra_x1:
                    left, right = (a, b) if ra_x2 <= rb_x1 else (b, a)
                    rl, rr = left["raw_text_bbox"], right["raw_text_bbox"]
                    rl_x2 = rl["x"] + rl["w"]
                    rr_x1 = rr["x"]
                    raw_gap_x = rr_x1 - rl_x2
                    eff_gap = min(gap, max(0, raw_gap_x))
                    mid_x = (rl_x2 + rr_x1) / 2.0
                    new_l_x2 = max(rl_x2, int(math.floor(mid_x - eff_gap / 2.0)))
                    new_r_x1 = min(rr_x1, int(math.ceil(mid_x + eff_gap / 2.0)))
                    if new_l_x2 > new_r_x1:
                        split_x = max(rl_x2, min(rr_x1, int(round(mid_x))))
                        new_l_x2 = split_x
                        new_r_x1 = split_x
                    if left["x2"] > new_l_x2 or right["x"] < new_r_x1:
                        left["x2"] = min(left["x2"], new_l_x2)
                        right["x"] = max(right["x"], new_r_x1)
                        left["overlap_resolved"] = True
                        right["overlap_resolved"] = True
                        any_fix = True
                # 3c. Chế độ row_by_row: 2 dòng riêng biệt có khung OCR gốc hơi cọ nhẹ vài px -> chia ranh giới ngay trung điểm
                elif abs(cy_a - cy_b) >= abs(cx_a - cx_b) * 0.25 or True:
                    top, bot = (a, b) if cy_a <= cy_b else (b, a)
                    rtop, rbot = top["raw_text_bbox"], bot["raw_text_bbox"]
                    rtop_y2 = rtop["y"] + rtop["h"]
                    rbot_y1 = rbot["y"]
                    # Chia đúng giữa vùng cọ nhau để 2 dòng áp sát liền mạch, 0px chồng lấn và giữ nguyên chiều ngang từng dòng
                    mid_y = int(round((rtop_y2 + rbot_y1) / 2.0))
                    min_top_y2 = top["y"] + 10
                    max_bot_y1 = bot["y2"] - 10
                    split_y = max(min_top_y2, min(max_bot_y1, mid_y))
                    if top["y2"] > split_y or bot["y"] < split_y:
                        top["y2"] = min(top["y2"], split_y)
                        bot["y"] = max(bot["y"], split_y)
                        top["overlap_resolved"] = True
                        bot["overlap_resolved"] = True
                        any_fix = True
        if not any_fix:
            break

    covers = [_rebuild_cover_metrics(c, frame_w=frame_w, frame_h=frame_h) for c in covers]
    covers.sort(key=lambda c: (c["y"], c["x"]))
    return covers


def resolve_temporal_overlaps(
    cues: list[dict[str, Any]],
    *,
    min_gap_sec: float = 0.02,
) -> list[dict[str, Any]]:
    """Chống chồng lấn thời gian giữa các câu phụ đề liên tiếp (tránh 2 textbox đè lên nhau ở ranh giới giây)."""
    if not cues:
        return []
    ordered = sorted((dict(c) for c in cues), key=lambda c: (float(c.get("start", 0.0)), float(c.get("end", 0.0))))
    gap = max(0.0, float(min_gap_sec))
    resolved: list[dict[str, Any]] = []
    for cue in ordered:
        start_s = float(cue.get("start", 0.0))
        end_s = float(cue.get("end", start_s))
        if end_s <= start_s:
            continue
        if resolved:
            prev = resolved[-1]
            prev_end = float(prev["end"])
            if prev_end > start_s - gap:
                # Ưu tiên cắt gọn đuôi câu trước để giữ đúng nhịp vào thoại của câu sau
                trimmed_prev_end = round(start_s - gap, 3)
                if trimmed_prev_end >= float(prev["start"]) + 0.04:
                    prev["end"] = trimmed_prev_end
                    prev["temporal_trimmed"] = True
                else:
                    # Nếu câu trước quá ngắn hoặc trùng mốc mở đầu -> đẩy mốc đầu câu sau ra sau prev
                    start_s = round(prev_end + gap, 3)
                    cue["temporal_shifted"] = True
        if end_s <= start_s + 0.02:
            continue
        cue["start"] = round(start_s, 3)
        cue["end"] = round(end_s, 3)
        resolved.append(cue)
    return resolved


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

    # Nếu hiếm khi header_zone_box và subtitle_zone_box đứng sát nhau -> gọt lề giữa để không bao giờ chồng lên nhau
    min_gap_px = int(st.get("min_gap_px", 4))
    if isinstance(header_box, dict) and isinstance(subtitle_box, dict):
        if _boxes_overlap_or_too_close(header_box, subtitle_box, min_gap_px):
            rh = header_box["raw_text_bbox"]
            rs = subtitle_box["raw_text_bbox"]
            rh_y2 = rh["y"] + rh["h"]
            rs_y1 = rs["y"]
            if rh_y2 <= rs_y1:
                eff_gap = min(min_gap_px, max(0, rs_y1 - rh_y2))
                mid_y = (rh_y2 + rs_y1) / 2.0
                header_box["y2"] = min(header_box["y2"], max(rh_y2, int(math.floor(mid_y - eff_gap / 2.0))))
                subtitle_box["y"] = max(subtitle_box["y"], min(rs_y1, int(math.ceil(mid_y + eff_gap / 2.0))))
                header_box["overlap_resolved"] = True
                subtitle_box["overlap_resolved"] = True
                header_box = _rebuild_cover_metrics(header_box, frame_w=frame_w, frame_h=frame_h)
                subtitle_box = _rebuild_cover_metrics(subtitle_box, frame_w=frame_w, frame_h=frame_h)

    sub_frame_count = len({fi for fi, b in sub_tagged if b in sub_main}) if sub_main else 0
    hdr_frame_count = len({fi for fi, b in hdr_tagged if b in hdr_main}) if hdr_main else 0

    return {
        "subtitle_zone_box": subtitle_box,
        "header_zone_box": header_box,
        "subtitle_frame_ratio": round(sub_frame_count / max(len(frame_detections), 1), 3),
        "header_frame_ratio": round(hdr_frame_count / max(len(frame_detections), 1), 3),
        "filtered_detections": filtered_per_frame,
    }


_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _extract_cjk(text: str) -> str:
    return "".join(_CJK_RE.findall(str(text or "")))


def _ocr_matches_whisper_zh(ocr_text: str, whisper_zh: str) -> tuple[bool, float]:
    """Khớp chéo chữ OCR trên khung hình với lời thoại tiếng Trung từ Whisper (loại chữ bao bì/biển hiệu/UI!)."""
    o_cjk = _extract_cjk(ocr_text)
    w_cjk = _extract_cjk(whisper_zh)
    if not o_cjk or not w_cjk:
        return False, 0.0

    # Kiểm tra trùng cụm 2 chữ liên tiếp (cực kỳ chính xác, bao bì sản phẩm hầu như không bao giờ trùng lời nói lúc đó)
    has_bigram = False
    if len(o_cjk) >= 2:
        for i in range(len(o_cjk) - 1):
            if o_cjk[i : i + 2] in w_cjk:
                has_bigram = True
                break

    w_set = set(w_cjk)
    matched = sum(1 for ch in o_cjk if ch in w_set)
    denom = max(1, min(len(o_cjk), len(w_cjk)))
    ratio = matched / float(denom)

    if has_bigram:
        return True, round(max(ratio, 0.5), 3)
    if len(o_cjk) >= 2 and matched >= 2 and ratio >= 0.30:
        return True, round(ratio, 3)
    return False, round(ratio, 3)


def align_ocr_with_whisper(
    frame_detections: list[dict[str, Any]],
    segments: list[dict[str, Any]],
    *,
    frame_w: int,
    frame_h: int,
    style: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Khớp chéo OCR × Whisper theo từng giây để tách phụ đề cháy thật khỏi chữ bao bì sản phẩm / biển hiệu / UI.

    - Bước 1: So từng hộp OCR ở giây `ts` với câu tiếng Trung Whisper (`text_zh`) quanh giây `ts` (±0.6s & ±1 câu kế cận).
    - Bước 2: Dùng toàn bộ hộp đã khớp Whisper làm mỏ neo khóa dải tọa độ `Y` đặc trưng của phụ đề cả video.
    - Bước 3: Loại sạch mọi hộp ngoài dải `Y` hoặc không liên quan lời thoại.
    """
    st = merge_textbox_style(style)
    min_h_pct = float(st.get("min_line_height_pct", 0.022))

    has_zh_segments = any(bool(_extract_cjk(str(s.get("text_zh") or ""))) for s in (segments or []))
    if not has_zh_segments:
        return {
            "enabled": False,
            "reason": "no_whisper_zh_segments",
            "confirmed_boxes": 0,
            "rejected_scene_boxes": 0,
            "locked_y_band": None,
            "aligned_detections": frame_detections,
        }

    # Chuẩn bị danh sách (start, end, text_zh) từ Whisper
    seg_list = [
        (
            float(s.get("start", 0.0)),
            float(s.get("end", s.get("start", 0.0))),
            str(s.get("text_zh") or ""),
        )
        for s in (segments or [])
    ]

    def _window_zh_at(ts: float) -> str:
        chunks: list[str] = []
        for idx_s, (s0, s1, zt) in enumerate(seg_list):
            if (s0 - 0.65) <= ts <= (s1 + 0.65):
                chunks.append(zt)
                if idx_s > 0:
                    chunks.append(seg_list[idx_s - 1][2])
                if idx_s + 1 < len(seg_list):
                    chunks.append(seg_list[idx_s + 1][2])
        return " ".join(chunks)

    confirmed_y_centers: list[float] = []
    confirmed_heights: list[float] = []
    per_frame_tagged: list[tuple[dict[str, Any], list[tuple[dict[str, Any], bool, float]]]] = []

    for fd in frame_detections:
        ts = float(fd.get("ts", 0.0))
        zh_win = _window_zh_at(ts)
        clean = filter_ui_noise_boxes(
            fd.get("boxes") or [],
            frame_w=frame_w,
            frame_h=frame_h,
            min_line_height_pct=min_h_pct,
        )
        tagged: list[tuple[dict[str, Any], bool, float]] = []
        for b in clean:
            ok, score = _ocr_matches_whisper_zh(str(b.get("text") or ""), zh_win)
            tagged.append((b, ok, score))
            if ok:
                cy = (float(b["y1"]) + float(b["y2"])) / 2.0
                bh = max(1.0, float(b["y2"]) - float(b["y1"]))
                confirmed_y_centers.append(cy)
                confirmed_heights.append(bh)
        per_frame_tagged.append((fd, tagged))

    # Nếu không có khung nào khớp Whisper (vd video không có chữ cháy hoặc chữ quá mờ) -> không ép xóa trắng dữ liệu
    if not confirmed_y_centers:
        return {
            "enabled": True,
            "reason": "no_whisper_matches_found",
            "confirmed_boxes": 0,
            "rejected_scene_boxes": 0,
            "locked_y_band": None,
            "aligned_detections": frame_detections,
        }

    sorted_y = sorted(confirmed_y_centers)
    sorted_h = sorted(confirmed_heights)
    med_y = sorted_y[len(sorted_y) // 2]
    med_h = sorted_h[len(sorted_h) // 2]
    band_half = max(med_h * 2.4, frame_h * 0.065)
    band_y1 = max(0.0, med_y - band_half)
    band_y2 = min(float(frame_h), med_y + band_half)

    aligned_detections: list[dict[str, Any]] = []
    kept_total = 0
    rejected_total = 0
    dynamic_y_jumps = 0
    for fd, tagged in per_frame_tagged:
        ts = float(fd.get("ts", 0.0))
        zh_win = _window_zh_at(ts)
        w_cjk_set = set(_extract_cjk(zh_win))
        frame_has_in_band_match = any(
            ok and (band_y1 <= ((float(b["y1"]) + float(b["y2"])) / 2.0) <= band_y2)
            for b, ok, _ in tagged
        )
        kept_boxes: list[dict[str, Any]] = []
        for b, ok, score in tagged:
            bx1, by1, bx2, by2 = float(b["x1"]), float(b["y1"]), float(b["x2"]), float(b["y2"])
            bw = max(1.0, bx2 - bx1)
            bh = max(1.0, by2 - by1)
            cx_pct = ((bx1 + bx2) / 2.0) / max(frame_w, 1)
            cy = (by1 + by2) / 2.0
            cy_pct = cy / max(frame_h, 1)
            in_band = band_y1 <= cy <= band_y2
            in_tight_core = abs(cy - med_y) <= max(med_h * 1.25, frame_h * 0.035)
            is_centered_subtitle_shape = (
                0.08 <= cy_pct <= 0.90
                and abs(cx_pct - 0.5) <= 0.36
                and bw >= bh * 1.05
            )
            o_cjk = _extract_cjk(str(b.get("text") or ""))
            char_overlap_ratio = (
                sum(1 for ch in o_cjk if ch in w_cjk_set) / float(len(o_cjk))
                if o_cjk
                else 0.0
            )
            # 1. Nằm trong dải Y* và khớp Whisper -> GIỮ
            # 2. Nhảy trục Y (Dynamic-Y): CHỈ giữ khi frame đó không có phụ đề trong dải Y* VÀ khớp thật mạnh (>= 55% ký tự)
            #    (loại tuyệt đối bao bì như "康师傅红烧牛肉面" chỉ tình cờ trùng 2 chữ "牛肉" với lời nói!)
            # 3. Nằm chặt trong lõi dải Y* đã khóa (căn giữa, có >= 2 chữ Hán) -> GIỮ để cứu đoạn Whisper sót!
            if ok and in_band:
                kept_boxes.append({**b, "whisper_matched": True, "whisper_score": score, "dynamic_y_jump": False})
                kept_total += 1
            elif ok and (not frame_has_in_band_match) and char_overlap_ratio >= 0.55 and is_centered_subtitle_shape:
                dynamic_y_jumps += 1
                kept_boxes.append({**b, "whisper_matched": True, "whisper_score": score, "dynamic_y_jump": True})
                kept_total += 1
            elif in_tight_core and is_centered_subtitle_shape and len(o_cjk) >= 2:
                kept_boxes.append({**b, "whisper_matched": False, "whisper_score": score, "dynamic_y_jump": False})
                kept_total += 1
            else:
                rejected_total += 1
        aligned_detections.append({**fd, "boxes": kept_boxes})

    return {
        "enabled": True,
        "reason": "aligned",
        "confirmed_boxes": kept_total,
        "rejected_scene_boxes": rejected_total,
        "dynamic_y_jumps": dynamic_y_jumps,
        "locked_y_band": [round(band_y1, 1), round(band_y2, 1)],
        "aligned_detections": aligned_detections,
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
    """Tính ĐÚNG 1 khung che thống nhất cho mỗi câu phụ đề (ưu tiên hộp đã khớp chéo Whisper, loại sạch chữ bao bì)."""
    st = merge_textbox_style(style)
    min_h_pct = float(st.get("min_line_height_pct", 0.022))
    pad_x = int(st.get("pad_x", 16))
    pad_y = int(st.get("pad_y", 8))

    ref_y1 = float(reference_band["y"]) - frame_h * 0.04 if isinstance(reference_band, dict) else frame_h * 0.38
    ref_y2 = float(reference_band["y2"]) + frame_h * 0.04 if isinstance(reference_band, dict) else frame_h * 0.90

    cues: list[dict[str, Any]] = []
    for seg in segments:
        start_s = float(seg.get("start", 0.0))
        end_s = float(seg.get("end", start_s))
        seg_zh = str(seg.get("text_zh") or "")
        has_seg_zh = bool(_extract_cjk(seg_zh))
        matched_boxes: list[dict[str, Any]] = []
        whisper_exact_boxes: list[dict[str, Any]] = []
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
                        if has_seg_zh:
                            ok_w, _ = _ocr_matches_whisper_zh(str(b.get("text") or ""), seg_zh)
                            if ok_w or b.get("whisper_matched"):
                                whisper_exact_boxes.append(b)

        chosen_boxes = whisper_exact_boxes or matched_boxes
        unified_box = (
            compute_tight_cover_box(chosen_boxes, frame_w=frame_w, frame_h=frame_h, pad_x=pad_x, pad_y=pad_y)
            if chosen_boxes
            else None
        )
        cues.append(
            {
                "id": seg.get("id"),
                "start": start_s,
                "end": end_s,
                "text_vi": seg.get("text_vi") or seg.get("text_zh") or "",
                "text_zh": seg_zh,
                "cover_box": unified_box,
                "cover_boxes": [unified_box] if unified_box else [],
                "whisper_aligned": bool(whisper_exact_boxes),
            }
        )
    return resolve_temporal_overlaps(cues, min_gap_sec=float(st.get("min_cue_gap_sec", 0.02)))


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
                return ImageFont.truetype(str(path), size=max(8, int(size)))
            except Exception:
                continue
    return ImageFont.load_default()


def _parse_rgba(hex_color: str, opacity: float = 1.0) -> tuple[int, int, int, int]:
    rgb = ImageColor.getrgb(hex_color or "#FFFFFF")
    alpha = max(0, min(255, int(round(float(opacity) * 255))))
    return (rgb[0], rgb[1], rgb[2], alpha)


def _wrap_text_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: float,
) -> list[str]:
    """Tự ngắt dòng thông minh (giữ ngắt đoạn \\n nếu có) để chữ Việt gọn đẹp trong hộp, không tràn hay chồng."""
    paragraphs = [p.strip() for p in str(text or "").splitlines() if p.strip()]
    if not paragraphs:
        return []
    lines: list[str] = []
    for para in paragraphs:
        words = para.split()
        if not words:
            continue
        cur = words[0]
        for w in words[1:]:
            cand = f"{cur} {w}"
            tb = draw.textbbox((0, 0), cand, font=font)
            if (tb[2] - tb[0]) <= max_width:
                cur = cand
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
    return lines


def _split_text_across_rows(text: str, row_boxes: list[dict[str, Any]]) -> list[str]:
    """Chia câu tiếng Việt sang từng hộp dòng theo tỷ lệ chiều rộng từng dòng (giữ tự nhiên như chữ gốc)."""
    clean = " ".join(str(text or "").split())
    n = len(row_boxes)
    if n == 0:
        return []
    if n == 1 or not clean:
        return [clean] + [""] * (n - 1)

    words = clean.split()
    if len(words) <= 1:
        return [clean] + [""] * (n - 1)

    weights = [max(1.0, float(b.get("w") or 100)) for b in row_boxes]
    total_w = sum(weights)
    total_chars = sum(len(w) + 1 for w in words)

    out: list[str] = []
    w_idx = 0
    for r_i in range(n):
        if r_i == n - 1:
            out.append(" ".join(words[w_idx:]))
            break
        target_chars = total_chars * (weights[r_i] / total_w)
        chunk: list[str] = []
        acc = 0
        # Chừa ít nhất 1 từ cho các dòng phía sau nếu còn đủ từ
        remaining_rows = n - 1 - r_i
        while w_idx < len(words) - remaining_rows:
            w = words[w_idx]
            if chunk and (acc + len(w) + 1) > target_chars * 1.15:
                break
            chunk.append(w)
            acc += len(w) + 1
            w_idx += 1
        out.append(" ".join(chunk))
    return out


def _build_proportional_placeholder(box: dict[str, Any], idx: int) -> str:
    """Sinh chữ mẫu khớp đúng số dòng (row_by_row: 1 dòng gọn theo bề rộng hộp)."""
    line_count = max(1, int(box.get("line_count", 1)))
    bw = int(box.get("w", 200))
    if line_count >= 2:
        sample_pool = [
            "Dòng 1: Nội dung tiếng Việt ôm khít đúng vùng chữ cháy gốc",
            "Dòng 2: Tự động căn đủ số dòng và giãn dòng gọn gàng",
            "Dòng 3: Không bị trống hộp hay chồng chữ sang khung kế bên",
            "Dòng 4: Biên tập viên có thể sửa chữ và màu qua JSON",
        ]
        if bw < 320:
            sample_pool = [f"Dòng {i + 1} tiếng Việt" for i in range(6)]
        return "\n".join(sample_pool[i % len(sample_pool)] for i in range(line_count))
    if bw < 160:
        return "Nhãn"
    if bw < 280:
        return "Chữ Việt"
    if bw < 440:
        return "Phụ đề tiếng Việt" if idx == 0 else "Dòng chữ tiếng Việt"
    return "Phụ đề tiếng Việt bám sát đúng dòng gốc" if idx == 0 else "Dòng nội dung tiếng Việt thay chữ gốc"


def translate_ocr_covers(
    covers: list[dict[str, Any]],
    *,
    gemini_api_key: Optional[str] = None,
    gemini_model: str = "gemini-2.5-flash",
) -> list[dict[str, Any]]:
    """Dịch chữ Trung OCR theo ngữ cảnh liền mạch rồi phân bổ trả về ĐÚNG TỪNG DÒNG (row-by-row) khớp độ rộng từng hộp."""
    api_key = (gemini_api_key or os.getenv("GEMINI_API_KEY") or "").strip()
    need = [
        {
            "idx": i,
            "y_px": int(c.get("y", 0)),
            "width_px": int(c.get("w", 0)),
            "lines": max(1, int(c.get("line_count", 1))),
            "text_zh": str(c.get("source_text") or "").strip()[:300],
        }
        for i, c in enumerate(covers)
        if str(c.get("source_text") or "").strip() and not str(c.get("text_vi") or "").strip()
    ]
    if not api_key or not need:
        return covers

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{gemini_model}:generateContent"
    prompt = (
        "Dịch tự nhiên sang tiếng Việt các dòng chữ OCR xuất hiện trên màn hình video Douyin (xếp từ trên xuống dưới).\n"
        "- Quy tắc ROW-BY-ROW: Nếu nhiều dòng xếp liền nhau (y_px sát nhau) tạo thành 1 câu/đoạn văn tiếng Trung liên tục, "
        "hãy hiểu nghĩa CẢ ĐOẠN rồi chia câu tiếng Việt tự nhiên trả về đúng từng idx tương ứng!\n"
        "- Độ dài mỗi dòng tiếng Việt phải TỶ LỆ THUẬN với width_px và độ dài text_zh của dòng đó: "
        "dòng nào ngắn/hẹp (ví dụ đuôi câu cuối width_px nhỏ hoặc nút 2 chữ) chỉ viết thật gọn 1–3 từ; "
        "dòng nào rộng thì viết 1 dòng đầy đặn tương đương.\n"
        "- Mỗi mục có lines == 1 PHẢI là 1 dòng đơn (không chứa ký tự xuống dòng \\n).\n"
        '- Trả về DUY NHẤT JSON object dạng {"0": "<dòng 0>", "1": "<dòng 1>", ...}.\n'
        f"Danh sách:\n{json.dumps(need, ensure_ascii=False)}"
    )
    try:
        with httpx.Client(timeout=25.0) as client:
            resp = client.post(
                url,
                params={"key": api_key},
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
                },
            )
            resp.raise_for_status()
            raw_text = (
                resp.json()
                .get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [{}])[0]
                .get("text", "{}")
            )
            parsed = json.loads(raw_text)
            if isinstance(parsed, dict):
                for k, v in parsed.items():
                    try:
                        ci = int(k)
                    except (TypeError, ValueError):
                        continue
                    if 0 <= ci < len(covers) and str(v).strip():
                        val = str(v).strip()
                        if int(covers[ci].get("line_count", 1)) == 1:
                            val = " ".join(val.splitlines()).strip()
                        covers[ci]["text_vi"] = val
    except Exception:
        pass
    return covers


def _draw_rounded_textbox_on_image(
    base_rgba: Image.Image,
    box: dict[str, Any],
    text: str,
    style: dict[str, Any],
    *,
    debug_outer_raw: bool = False,
) -> Image.Image:
    """Vẽ hộp bo tròn nền trắng chữ đen hỗ trợ chỉnh tay từng hộp (x, y, w, h, font_size cố định, wrap bật/tắt, mở rộng ngang)."""
    frame_w, frame_h = base_rgba.size
    eff = dict(style or {})
    # Cho phép biên tập ghi đè trực tiếp ngay trên từng object box!
    for key in (
        "bg_color",
        "bg_opacity",
        "text_color",
        "border_radius_px",
        "border_color",
        "border_width",
        "font_family",
        "font_size",
        "wrap",
        "auto_expand_width",
        "text_align",
    ):
        if key in box and box[key] is not None:
            eff[key] = box[key]

    x1 = int(box["x"])
    y1 = int(box["y"])
    x2 = int(box["x2"]) if "x2" in box else x1 + int(box.get("w", 100))
    y2 = int(box["y2"]) if "y2" in box else y1 + int(box.get("h", 48))
    bw, bh = max(1, x2 - x1), max(1, y2 - y1)

    raw_str = str(text or "").strip()
    line_count = max(1, int(box.get("line_count", 1)))
    # Tôn trọng tuyệt đối wrap=False khi biên tập tắt xuống dòng (không tự bật lại do line_count cũ từ OCR!)
    if "wrap" in box and box["wrap"] is not None:
        allow_wrap = bool(box["wrap"])
    elif "wrap" in eff and eff["wrap"] is not None:
        allow_wrap = bool(eff["wrap"])
    else:
        allow_wrap = (line_count >= 2) or ("\n" in raw_str)
    if not allow_wrap:
        raw_str = " ".join(raw_str.split())
    auto_expand_w = bool(eff.get("auto_expand_width", True))
    fixed_sz_raw = eff.get("font_size")
    per_line_h = float(bh) / (line_count if allow_wrap else 1)
    target_font_size = int(fixed_sz_raw) if fixed_sz_raw is not None else max(12, min(72, int(round(per_line_h * 0.66))))
    font_family = str(eff.get("font_family") or "BeVietnamPro-ExtraBold")

    # Nếu giữ cố định cỡ chữ & không xuống dòng -> mở rộng bề rộng/cao hộp để GIỮ ĐÚNG cỡ chữ cố định và che kín 100% chữ gốc
    probe_draw = ImageDraw.Draw(Image.new("RGBA", (16, 16), (0, 0, 0, 0)))
    if raw_str and not allow_wrap and auto_expand_w:
        single_probe = " ".join(raw_str.split())
        probe_font = _load_font(font_family, target_font_size)
        ptb = probe_draw.textbbox((0, 0), single_probe, font=probe_font)
        # Bù dư lề ngang 2 bên để text không bị ép co font khi đã tính inner_pad_x
        need_w = int(math.ceil((ptb[2] - ptb[0]) + max(44, int(target_font_size * 1.25))))
        need_h = int(math.ceil((ptb[3] - ptb[1]) + max(24, int(target_font_size * 0.65))))
        margin = max(16, int(round(frame_w * 0.02)))
        max_w_cap = max(bw, frame_w - 2 * margin)
        if need_w > bw:
            new_bw = min(max_w_cap, need_w)
            cx = (x1 + x2) / 2.0
            nx1 = int(round(cx - new_bw / 2.0))
            nx2 = nx1 + new_bw
            if nx1 < margin:
                nx1 = margin
                nx2 = min(frame_w - margin, nx1 + new_bw)
            elif nx2 > frame_w - margin:
                nx2 = frame_w - margin
                nx1 = max(margin, nx2 - new_bw)
            # Đảm bảo tuyệt đối không bao giờ thu hẹp hơn khung chữ gốc ban đầu
            x1 = min(x1, nx1)
            x2 = max(x2, nx2)
            bw = max(1, x2 - x1)
        if need_h > bh and fixed_sz_raw is not None:
            cy = (y1 + y2) / 2.0
            ny1 = max(0, int(round(cy - need_h / 2.0)))
            ny2 = min(frame_h, ny1 + need_h)
            y1 = min(y1, ny1)
            y2 = max(y2, ny2)
            bh = max(1, y2 - y1)

    radius = min(int(eff.get("border_radius_px", 14)), bh // 2, bw // 2)
    fill_rgba = _parse_rgba(str(eff.get("bg_color") or "#FFFFFF"), float(eff.get("bg_opacity", 1.0)))
    border_col = eff.get("border_color")
    border_w = int(eff.get("border_width") or 0)
    outline_rgba = _parse_rgba(str(border_col), 1.0) if border_col and border_w > 0 else None

    # Vẽ trên canvas riêng đúng kích thước hộp (bw x bh) để chữ TUYỆT ĐỐI không tràn ra ngoài
    box_canvas = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    draw = ImageDraw.Draw(box_canvas)

    draw.rounded_rectangle([0, 0, bw - 1, bh - 1], radius=radius, fill=fill_rgba, outline=outline_rgba, width=border_w)

    # Ảnh preview: kẻ 1 viền đỏ mảnh đúng chu vi ngoài vùng chữ gốc (DƯỚI lớp chữ, KHÔNG cắt ngang mặt chữ)
    if debug_outer_raw and isinstance(box.get("raw_text_bbox"), dict):
        rb = box["raw_text_bbox"]
        rx1 = max(0, int(rb["x"]) - x1)
        ry1 = max(0, int(rb["y"]) - y1)
        rx2 = min(bw - 1, int(rb["x"]) + int(rb["w"]) - x1)
        ry2 = min(bh - 1, int(rb["y"]) + int(rb["h"]) - y1)
        if rx2 > rx1 and ry2 > ry1:
            draw.rectangle([rx1, ry1, rx2, ry2], outline=(239, 68, 68, 175), width=2)

    if raw_str:
        inner_pad_x = max(6, min(18, bw // 14))
        inner_pad_y = max(3, min(10, bh // 12))
        inner_w = max(10, bw - 2 * inner_pad_x)
        inner_h = max(8, bh - 2 * inner_pad_y)

        chosen_font = _load_font(font_family, target_font_size)
        chosen_lines = [raw_str]
        chosen_spacing = max(2, int(target_font_size * 0.20))

        if not allow_wrap:
            # BẮT BUỘC 1 DÒNG (wrap=False): giữ đúng target_font_size, chỉ co nhẹ nếu chạm trần 92% chiều rộng khung
            single_txt = " ".join(raw_str.split())
            cur_size = target_font_size
            while cur_size >= 8:
                font = _load_font(font_family, cur_size)
                tb = draw.textbbox((0, 0), single_txt, font=font)
                lw, lh = tb[2] - tb[0], tb[3] - tb[1]
                chosen_font, chosen_lines, chosen_spacing = font, [single_txt], 2
                if lw <= inner_w and lh <= inner_h:
                    break
                cur_size -= 2 if cur_size > 16 else 1
        else:
            # Cho phép xuống dòng (wrap=True): giữ cỡ chữ cố định trước, chỉ giảm nếu vượt chiều cao hộp
            cur_size = target_font_size
            while cur_size >= 8:
                font = _load_font(font_family, cur_size)
                lines = _wrap_text_lines(draw, raw_str, font, inner_w)
                spacing = max(2, int(cur_size * 0.20))
                line_bboxes = [draw.textbbox((0, 0), ln, font=font) for ln in lines]
                max_lw = max((tb[2] - tb[0]) for tb in line_bboxes) if line_bboxes else 0
                total_lh = (
                    sum((tb[3] - tb[1]) for tb in line_bboxes) + spacing * max(0, len(lines) - 1)
                    if line_bboxes
                    else 0
                )
                chosen_font, chosen_lines, chosen_spacing = font, lines, spacing
                if max_lw <= inner_w and total_lh <= inner_h:
                    break
                cur_size -= 2 if cur_size > 16 else 1

        line_bboxes = [draw.textbbox((0, 0), ln, font=chosen_font) for ln in chosen_lines]
        line_heights = [tb[3] - tb[1] for tb in line_bboxes]
        total_h = sum(line_heights) + chosen_spacing * max(0, len(chosen_lines) - 1)
        cur_y = max(float(inner_pad_y), (bh - total_h) / 2.0)
        txt_rgba = _parse_rgba(str(eff.get("text_color") or "#111827"), 1.0)

        align_mode = str(eff.get("text_align") or "auto").lower()
        if align_mode == "auto":
            use_left = (len(chosen_lines) >= 2 and bw >= 240 and line_count >= 2)
        else:
            use_left = align_mode == "left"

        for ln, tb, lh in zip(chosen_lines, line_bboxes, line_heights):
            lw = tb[2] - tb[0]
            tx = (float(inner_pad_x) - tb[0]) if use_left else ((bw - lw) / 2.0 - tb[0])
            ty = cur_y - tb[1]
            draw.text((tx, ty), ln, font=chosen_font, fill=txt_rgba)
            cur_y += lh + chosen_spacing

    overlay = Image.new("RGBA", base_rgba.size, (0, 0, 0, 0))
    overlay.paste(box_canvas, (x1, y1), box_canvas)
    return Image.alpha_composite(base_rgba, overlay)


def _draw_preview_image(
    sample_frame: Path,
    filtered_boxes: list[dict[str, Any]],
    style: dict[str, Any],
    out_jpg: Path,
    *,
    gemini_api_key: Optional[str] = None,
    gemini_model: str = "gemini-2.5-flash",
) -> tuple[Path, list[dict[str, Any]]]:
    """Ảnh duyệt trực quan: render ROW-BY-ROW từng dòng chữ cháy một hộp riêng sát vách + dịch ngữ cảnh liền mạch."""
    base = Image.open(sample_frame).convert("RGBA")
    frame_w, frame_h = base.size
    pad_x = int(style.get("pad_x", 8))
    pad_y = int(style.get("pad_y", 4))
    min_gap_px = int(style.get("min_gap_px", 2))
    max_merge_h_pct = float(style.get("max_merge_height_pct", 0.22))
    layout_mode = str(style.get("layout_mode", "row_by_row"))

    red_covers = resolve_box_overlaps(
        filtered_boxes,
        frame_w=frame_w,
        frame_h=frame_h,
        pad_x=pad_x,
        pad_y=pad_y,
        min_gap_px=min_gap_px,
        max_merge_height_pct=max_merge_h_pct,
        layout_mode=layout_mode,
    )
    if style.get("translate_preview", True):
        red_covers = translate_ocr_covers(
            red_covers,
            gemini_api_key=gemini_api_key,
            gemini_model=gemini_model,
        )

    for idx, tight in enumerate(red_covers):
        display_txt = str(tight.get("text_vi") or "").strip() or _build_proportional_placeholder(tight, idx)
        tight["preview_text"] = display_txt
        base = _draw_rounded_textbox_on_image(base, tight, display_txt, style, debug_outer_raw=True)

    base.convert("RGB").save(out_jpg, quality=90)
    return out_jpg, red_covers


def _run_rapidocr_on_frames(
    frames: list[tuple[float, Path]],
    *,
    min_confidence: float = 0.55,
    target_w: Optional[int] = None,
    target_h: Optional[int] = None,
) -> tuple[list[dict[str, Any]], str]:
    """Chạy RapidOCR (ONNX CPU siêu nhẹ) trên danh sách frame và tự quy đổi tọa độ về khung video gốc."""
    try:
        from rapidocr_onnxruntime import RapidOCR  # type: ignore
    except ImportError:
        return [], "missing_rapidocr"

    engine = RapidOCR()
    detections: list[dict[str, Any]] = []
    sx, sy = 1.0, 1.0
    if frames and target_w and target_h:
        try:
            with Image.open(frames[0][1]) as probe_im:
                pw, ph = probe_im.size
            if pw > 0 and ph > 0:
                sx = float(target_w) / float(pw)
                sy = float(target_h) / float(ph)
        except Exception:
            sx, sy = 1.0, 1.0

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
            boxes.append(
                {
                    "x1": round(x1 * sx, 1),
                    "y1": round(y1 * sy, 1),
                    "x2": round(x2 * sx, 1),
                    "y2": round(y2 * sy, 1),
                    "text": text,
                    "conf": round(conf, 3),
                }
            )
        detections.append({"ts": ts, "frame": str(fp), "boxes": boxes})
    return detections, "rapidocr_onnx"


def _cjk_similarity(a: str, b: str) -> float:
    ca, cb = _extract_cjk(a), _extract_cjk(b)
    if not ca or not cb:
        return 0.0
    if ca in cb or cb in ca:
        return 1.0
    sa, sb = set(ca), set(cb)
    return len(sa & sb) / float(max(1, min(len(sa), len(sb))))


def rescue_whisper_gaps_with_ocr(
    segments_zh: list[dict[str, Any]],
    aligned_detections: list[dict[str, Any]],
    *,
    video_duration: float = 0.0,
    min_gap_sec: float = 2.0,
    sample_fps: float = 1.5,
) -> tuple[list[dict[str, Any]], int]:
    """Cứu các đoạn hội thoại hiện trường mà Groq Whisper bỏ sót bằng chính chữ cháy OCR đọc được trên dải phụ đề.

    Xử lý cả 2 trường hợp:
    1. Khoảng trống giữa 2 câu Whisper >= min_gap_sec.
    2. Câu Whisper bị kéo dài bất thường (vd 12 chữ mà kéo 14.3 giây) che lấp thoại hiện trường ở phần đuôi!
    """
    if not aligned_detections:
        return list(segments_zh or []), 0

    step_sec = 1.0 / max(0.25, float(sample_fps))
    sorted_dets = sorted(aligned_detections, key=lambda d: float(d.get("ts", 0.0)))
    ordered_segs = sorted((dict(s) for s in (segments_zh or [])), key=lambda s: float(s.get("start", 0.0)))

    # Gom danh sách các khoảng thời gian cần kiểm tra cứu hộ: (win_start, win_end, owner_seg_idx_or_None)
    windows: list[tuple[float, float, Optional[int]]] = []
    cursor = 0.0
    for s_idx, seg in enumerate(ordered_segs):
        s0 = float(seg.get("start", 0.0))
        s1 = float(seg.get("end", s0))
        if s0 - cursor >= min_gap_sec:
            windows.append((cursor, s0, None))
        # Phát hiện câu Whisper bị giãn đuôi bất thường (chứa thoại bị bỏ sót ở phần sau)
        cjk_len = len(_extract_cjk(str(seg.get("text_zh") or "")))
        est_speech = max(2.2, cjk_len / 3.5)
        if (s1 - s0) > max(6.0, est_speech + 3.0):
            tail_start = s0 + est_speech + 0.45
            if s1 - tail_start >= min_gap_sec:
                windows.append((tail_start, s1 - 0.15, s_idx))
        cursor = max(cursor, s1)

    if video_duration > 0 and video_duration - cursor >= min_gap_sec:
        windows.append((cursor, video_duration, None))

    if not windows:
        return ordered_segs, 0

    rescued: list[dict[str, Any]] = []
    for w0, w1, owner_idx in windows:
        owner_zh = str(ordered_segs[owner_idx].get("text_zh") or "") if owner_idx is not None else ""
        # Gom các câu OCR liên tiếp có chữ Hán trong [w0, w1]
        runs: list[dict[str, Any]] = []
        for fd in sorted_dets:
            ts = float(fd.get("ts", 0.0))
            if ts < w0 or ts > w1:
                continue
            cjk_boxes = [b for b in (fd.get("boxes") or []) if len(_extract_cjk(str(b.get("text") or ""))) >= 2]
            if not cjk_boxes:
                continue
            # Sắp từ trái sang phải ghép dòng chữ phụ đề tại giây ts
            cjk_boxes.sort(key=lambda b: (float(b["y1"]), float(b["x1"])))
            line_txt = " ".join(str(b.get("text") or "").strip() for b in cjk_boxes).strip()
            if len(_extract_cjk(line_txt)) < 2:
                continue
            # Nếu vẫn là chữ của chính câu Whisper chủ (owner_zh) thì không cứu trùng
            if owner_zh and _cjk_similarity(line_txt, owner_zh) >= 0.45:
                continue
            if runs and (ts - runs[-1]["last_ts"] <= step_sec * 1.8) and _cjk_similarity(line_txt, runs[-1]["text"]) >= 0.55:
                runs[-1]["last_ts"] = ts
                runs[-1]["hits"] += 1
                if len(_extract_cjk(line_txt)) > len(_extract_cjk(runs[-1]["text"])):
                    runs[-1]["text"] = line_txt
            else:
                runs.append({"first_ts": ts, "last_ts": ts, "hits": 1, "text": line_txt})

        valid_runs = [
            r for r in runs
            if r["hits"] >= 2 or (len(_extract_cjk(r["text"])) >= 4 and step_sec >= 0.85)
        ]
        if not valid_runs:
            continue

        # Nếu đây là đuôi bị kéo dài của câu Whisper -> cắt gọn đuôi câu Whisper ngay trước câu cứu hộ đầu tiên!
        if owner_idx is not None:
            first_r_start = max(float(ordered_segs[owner_idx]["start"]) + 1.5, valid_runs[0]["first_ts"] - step_sec * 0.4)
            ordered_segs[owner_idx]["end"] = round(min(float(ordered_segs[owner_idx]["end"]), first_r_start - 0.05), 3)

        for r_i, run in enumerate(valid_runs):
            r_start = max(w0, round(run["first_ts"] - step_sec * 0.35, 3))
            next_limit = (valid_runs[r_i + 1]["first_ts"] - step_sec * 0.35 - 0.03) if r_i + 1 < len(valid_runs) else w1
            r_end = min(w1, next_limit, round(run["last_ts"] + max(step_sec * 0.85, 0.9), 3))
            if r_end <= r_start + 0.35:
                r_end = min(w1, next_limit, round(r_start + 1.2, 3))
            if r_end > r_start + 0.25:
                rescued.append(
                    {
                        "id": 0,
                        "start": round(r_start, 3),
                        "end": round(r_end, 3),
                        "text_zh": run["text"],
                        "ocr_rescued": True,
                    }
                )

    if not rescued:
        return ordered_segs, 0

    combined = sorted(ordered_segs + rescued, key=lambda s: (float(s["start"]), float(s["end"])))
    for new_id, seg in enumerate(combined, start=1):
        seg["id"] = new_id
    return combined, len(rescued)


def build_chinese_blur_spans(
    frame_detections: list[dict[str, Any]],
    *,
    frame_w: int,
    frame_h: int,
    locked_y_band: Optional[list[float]] = None,
    reference_band: Optional[dict[str, Any]] = None,
    sample_fps: float = 1.5,
    pad_x: int = 20,
    pad_y: int = 10,
) -> list[dict[str, Any]]:
    """Tạo danh sách khoảng làm mờ chữ Trung gốc (Lớp 1) bám sát đúng giây & hỗ trợ Dynamic-Y (sub gốc nhảy vị trí Y!).

    - Giữ các hộp trong dải Y* đã khóa HOẶC các hộp khớp chéo Whisper dù nhảy sang trục Y khác.
    - Không bao giờ kéo 1 vệt mờ mù quáng xuyên qua các cảnh trống không có chữ Trung!
    - Tách riêng các dải Y khác nhau trên cùng 1 frame và chỉ gộp các frame liên tiếp trùng tọa độ (x, y).
    """
    if not frame_detections:
        return []
    if locked_y_band and len(locked_y_band) == 2:
        y_lo, y_hi = float(locked_y_band[0]), float(locked_y_band[1])
    elif isinstance(reference_band, dict):
        y_lo = float(reference_band["y"]) - frame_h * 0.03
        y_hi = float(reference_band["y2"]) + frame_h * 0.03
    else:
        y_lo, y_hi = frame_h * 0.55, frame_h * 0.90

    step_sec = 1.0 / max(0.25, float(sample_fps))
    raw_spans: list[dict[str, Any]] = []
    sorted_dets = sorted(frame_detections, key=lambda d: float(d.get("ts", 0.0)))

    for idx, fd in enumerate(sorted_dets):
        ts = float(fd.get("ts", 0.0))
        next_ts = float(sorted_dets[idx + 1].get("ts", ts + step_sec)) if idx + 1 < len(sorted_dets) else (ts + step_sec)
        t0 = max(0.0, ts - step_sec * 0.35)
        t1 = max(t0 + 0.15, min(next_ts, ts + step_sec * 1.05))

        valid_boxes = [
            b for b in (fd.get("boxes") or [])
            if (y_lo <= ((float(b["y1"]) + float(b["y2"])) / 2.0) <= y_hi) or bool(b.get("whisper_matched"))
        ]
        if not valid_boxes:
            continue

        # Gom theo cụm dọc Y để nếu có 2 dải Y khác nhau sẽ mờ riêng từng dải thay vì kéo 1 hộp khổng lồ!
        valid_boxes.sort(key=lambda b: (float(b["y1"]) + float(b["y2"])) / 2.0)
        y_groups: list[list[dict[str, Any]]] = []
        for b in valid_boxes:
            b_cy = (float(b["y1"]) + float(b["y2"])) / 2.0
            b_h = max(12.0, float(b["y2"]) - float(b["y1"]))
            placed = False
            for grp in y_groups:
                g_cy = sum((float(x["y1"]) + float(x["y2"])) / 2.0 for x in grp) / len(grp)
                g_h = max(max(12.0, float(x["y2"]) - float(x["y1"])) for x in grp)
                if abs(b_cy - g_cy) <= max(b_h, g_h) * 1.8:
                    grp.append(b)
                    placed = True
                    break
            if not placed:
                y_groups.append([b])

        for grp in y_groups:
            x1 = max(0, int(math.floor(min(float(b["x1"]) for b in grp))) - pad_x)
            y1 = max(0, int(math.floor(min(float(b["y1"]) for b in grp))) - pad_y)
            x2 = min(frame_w, int(math.ceil(max(float(b["x2"]) for b in grp))) + pad_x)
            y2 = min(frame_h, int(math.ceil(max(float(b["y2"]) for b in grp))) + pad_y)
            if x2 - x1 < 16 or y2 - y1 < 16:
                continue
            src_text = " ".join(str(b.get("text") or "").strip() for b in grp if str(b.get("text") or "").strip())
            raw_spans.append(
                {
                    "start": round(t0, 3),
                    "end": round(t1, 3),
                    "coord_space": "source",
                    "x": x1,
                    "y": y1,
                    "x2": x2,
                    "y2": y2,
                    "w": x2 - x1,
                    "h": y2 - y1,
                    "source_text": src_text,
                    "dynamic_y": any(bool(b.get("dynamic_y_jump")) for b in grp),
                }
            )

    # Gộp các khoảng liên tiếp có tọa độ (x, y) gần trùng nhau (tránh nháy & giảm số filter FFmpeg)
    merged: list[dict[str, Any]] = []
    for sp in raw_spans:
        merged_into = False
        # Tìm span kết thúc gần nhất trùng dải Y để gộp mượt
        for prev in reversed(merged[-3:]):
            close_time = sp["start"] <= prev["end"] + step_sec * 0.70 and sp["start"] >= prev["start"] - 0.05
            close_geo = (
                abs(sp["x"] - prev["x"]) <= 44
                and abs(sp["x2"] - prev["x2"]) <= 44
                and abs(sp["y"] - prev["y"]) <= 24
                and abs(sp["y2"] - prev["y2"]) <= 24
            )
            if close_time and close_geo:
                prev["end"] = max(prev["end"], sp["end"])
                prev["x"] = min(prev["x"], sp["x"])
                prev["y"] = min(prev["y"], sp["y"])
                prev["x2"] = max(prev["x2"], sp["x2"])
                prev["y2"] = max(prev["y2"], sp["y2"])
                prev["w"] = prev["x2"] - prev["x"]
                prev["h"] = prev["y2"] - prev["y"]
                if sp.get("source_text") and sp["source_text"] not in prev.get("source_text", ""):
                    prev["source_text"] = (prev.get("source_text", "") + " | " + sp["source_text"]).strip(" |")[:160]
                merged_into = True
                break
        if not merged_into:
            merged.append(sp)
    return merged


def detect_burned_text_mask(
    *,
    video_path: Path,
    out_dir: Path,
    segments: Optional[list[dict[str, Any]]] = None,
    sample_fps: float = 1.5,
    max_frames: int = 450,
    style_overrides: Optional[dict[str, Any]] = None,
    gemini_api_key: Optional[str] = None,
    gemini_model: str = "gemini-2.5-flash",
) -> dict[str, Any]:
    """Quét OCR dày 1.5fps (thu gọn 480px siêu nhanh) + Dynamic-Y + OCR-Gap Rescue -> xuất ocr_mask.json & preview."""
    out_dir.mkdir(parents=True, exist_ok=True)
    style = merge_textbox_style(style_overrides)
    frame_w, frame_h, duration = _probe_video_geometry(video_path)
    frames_tmp = out_dir / "_ocr_frames"
    preview_path = out_dir / "ocr_mask_preview.jpg"
    mask_json_path = out_dir / "ocr_mask.json"

    try:
        frames = sample_video_frames(
            video_path,
            frames_tmp,
            sample_fps=sample_fps,
            max_frames=max_frames,
            max_width=480,
        )
        eff_fps = (len(frames) / duration) if (duration > 0.2 and frames) else float(sample_fps)
        detections, engine_name = _run_rapidocr_on_frames(
            frames,
            target_w=frame_w,
            target_h=frame_h,
        )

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

        # Khớp chéo OCR × Whisper theo giây (hỗ trợ Dynamic-Y khi sub gốc nhảy lên/xuống & loại sạch chữ bao bì/sticker!)
        whisper_align = align_ocr_with_whisper(
            detections,
            segments or [],
            frame_w=frame_w,
            frame_h=frame_h,
            style=style,
        )
        source_dets = whisper_align["aligned_detections"]
        zones = cluster_burned_text_zones(source_dets, frame_w=frame_w, frame_h=frame_h, style=style)
        filtered_dets = zones["filtered_detections"]
        per_cue = compute_per_cue_boxes(
            filtered_dets,
            segments or [],
            frame_w=frame_w,
            frame_h=frame_h,
            reference_band=zones["subtitle_zone_box"],
            style=style,
        )
        # Dùng source_dets (đã giữ cả hộp Dynamic-Y khớp Whisper) để build blur spans chính xác từng giây!
        chinese_blur_spans = build_chinese_blur_spans(
            source_dets,
            frame_w=frame_w,
            frame_h=frame_h,
            locked_y_band=whisper_align.get("locked_y_band"),
            reference_band=zones["subtitle_zone_box"],
            sample_fps=eff_fps,
        )

        # Trích đúng 1 frame độ phân giải gốc tại mốc rõ nhất để vẽ ảnh preview sắc nét
        best_frame_rec = max(filtered_dets, key=lambda d: len(d.get("boxes") or []), default=None)
        preview_written: Optional[str] = None
        red_box_covers: list[dict[str, Any]] = []
        if best_frame_rec:
            fullres_frame = frames_tmp / "_preview_fullres.jpg"
            try:
                subprocess.run(
                    [
                        "ffmpeg", "-y",
                        "-ss", f"{float(best_frame_rec.get('ts', 0.0)):.3f}",
                        "-i", str(video_path),
                        "-frames:v", "1", "-q:v", "2",
                        str(fullres_frame),
                    ],
                    check=True,
                    capture_output=True,
                    timeout=30,
                )
            except Exception:
                fullres_frame = Path(best_frame_rec["frame"])
            if fullres_frame.exists():
                _, red_box_covers = _draw_preview_image(
                    fullres_frame,
                    best_frame_rec.get("boxes") or [],
                    style,
                    preview_path,
                    gemini_api_key=gemini_api_key,
                    gemini_model=gemini_model,
                )
                preview_written = str(preview_path)

        payload = {
            "engine": engine_name,
            "status": "ok",
            "video": {"width": frame_w, "height": frame_h, "duration_seconds": round(duration, 3)},
            "sampled_frames": len(frames),
            "effective_fps": round(eff_fps, 3),
            "whisper_alignment": {
                "enabled": whisper_align["enabled"],
                "reason": whisper_align["reason"],
                "confirmed_boxes": whisper_align["confirmed_boxes"],
                "rejected_scene_boxes": whisper_align["rejected_scene_boxes"],
                "dynamic_y_jumps": whisper_align.get("dynamic_y_jumps", 0),
                "locked_y_band": whisper_align["locked_y_band"],
            },
            "chinese_blur_spans": chinese_blur_spans,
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
        # Đính kèm aligned_detections (chỉ trong bộ nhớ, không ghi phình file JSON) để predub cứu đoạn Whisper sót!
        return {
            "mask_path": str(mask_json_path),
            "preview_path": preview_written,
            "data": payload,
            "aligned_detections": [
                {"ts": d["ts"], "boxes": d.get("boxes") or []} for d in source_dets
            ],
        }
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
    static_boxes: Optional[list[dict[str, Any]]] = None,
) -> Path:
    """Render video đã đè Textbox bo tròn nền trắng chữ đen (hoặc tùy chỉnh biên tập) ôm sát vách vùng chữ cháy."""
    st = merge_textbox_style(textbox_style)
    frame_w, frame_h, _ = _probe_video_geometry(src_mp4)
    tmp_dir = dst_mp4.parent / "_mask_overlays"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    try:
        # Chế độ mặc định 'rounded': vẽ PNG bo tròn sắc nét bằng Pillow (đã chống chồng thời gian + không gian)
        if style == "rounded":
            active_cues = resolve_temporal_overlaps(
                [c for c in (cues or []) if isinstance(c.get("cover_box"), dict)],
                min_gap_sec=float(st.get("min_cue_gap_sec", 0.02)),
            )
            if active_cues:
                inputs = ["-i", str(src_mp4)]
                filter_parts: list[str] = []
                prev_stream = "[0:v]"
                for idx, cue in enumerate(active_cues, start=1):
                    png_path = tmp_dir / f"cue_{idx:03d}.png"
                    canvas = Image.new("RGBA", (frame_w, frame_h), (0, 0, 0, 0))
                    cue_boxes = cue.get("cover_boxes") or [cue["cover_box"]]
                    # Chia câu tiếng Việt trải đều theo từng dòng row-by-row tỷ lệ với chiều rộng từng hộp
                    row_texts = _split_text_across_rows(str(cue.get("text_vi") or ""), cue_boxes)
                    drawn = canvas
                    for cbox, rtxt in zip(cue_boxes, row_texts):
                        drawn = _draw_rounded_textbox_on_image(drawn, cbox, rtxt, st)
                    drawn.save(png_path)
                    inputs.extend(["-i", str(png_path)])
                    out_label = f"[v{idx}]"
                    t0 = float(cue["start"])
                    t1 = float(cue["end"])
                    # Dùng khoảng nửa mở [t0, t1) để tuyệt đối không đè 2 câu lên nhau ở frame chuyển tiếp!
                    filter_parts.append(
                        f"{prev_stream}[{idx}:v]overlay=0:0:enable='gte(t,{t0:.3f})*lt(t,{t1:.3f})'{out_label}"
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
                boxes_to_draw = static_boxes or [box]
                drawn = canvas
                for sb in boxes_to_draw:
                    drawn = _draw_rounded_textbox_on_image(drawn, sb, str(sb.get("text_vi") or ""), st)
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
