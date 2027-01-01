"""Engine tạo animation xếp hàng thẻ (card_stack) mượt với vật lý lò xo giảm chấn.

Áp dụng trực tiếp nguyên tắc từ 2 bộ skill motion design trên GitHub:
- LottieFiles/motion-design-skill: card entrance 300-420ms, vật liệu giấy overshoot nhẹ 3.5-4.5%,
  exit bằng ~70% thời gian entrance, thứ tự chiều sâu rõ ràng.
- kylezantos/design-motion-principles (Emil Kowalski / Sonner stack): KHÔNG bao giờ scale từ 0
  (bắt đầu từ scale 0.91 -> 1.00), thẻ mới nổi bật phía trước, thẻ cũ trượt lùi ra sau thu nhỏ
  và phủ tối mượt theo từng bậc chiều sâu.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import subprocess
from typing import Optional

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from .config import FFMPEG_BIN

FPS = 30
FRAME_W = 1080
STACK_CANVAS_H = 1520
STACK_CANVAS_Y = 160  # Vùng an toàn 9:16 (tránh thanh trạng thái trên & cụm nút TikTok dưới)

TRANSITION_DUR = 0.42
IMAGE_POP_DUR = 0.22
IMAGE_EXIT_DUR = 0.18
MAX_VISIBLE_BEHIND = 2  # Tổng 3 thẻ cùng lúc: 1 thẻ chính sáng phía trước + 2 thẻ cũ xếp hàng sau

# Cấu hình hình học & chiều sâu kiểu Apple/Sonner Soft Depth:
# - slot 0: thẻ chính sắc nét ở trước
# - slot 1, 2: GIỮ NGUYÊN alpha=1.00 (đặc hoàn toàn, không xuyên thấu nền video phía sau),
#              chỉ phủ tối mượt bằng lớp scrim than chì + làm dịu biên quang học (depth blur nhẹ)
# - slot 3: trạng thái trượt thoát hẳn khỏi hàng (mới mờ dần alpha -> 0)
SLOT_CONFIGS = [
    {"dy": 0.0, "scale": 1.00, "dim": 0.00, "blur": 0.00, "alpha": 1.00},
    {"dy": -92.0, "scale": 0.94, "dim": 0.32, "blur": 0.55, "alpha": 1.00},
    {"dy": -172.0, "scale": 0.88, "dim": 0.54, "blur": 1.15, "alpha": 1.00},
    {"dy": -232.0, "scale": 0.82, "dim": 0.68, "blur": 1.80, "alpha": 0.00},
]


@dataclass
class StackClipSegment:
    """Một đoạn overlay (clip chuyển cảnh RGBA ngắn hoặc ảnh tĩnh đứng yên) cho FFmpeg."""

    file_path: Path
    start_t: float
    end_t: float
    is_animated_video: bool
    y_pos: int = STACK_CANVAS_Y


def _spring_underdamped(u: float, stiffness: float = 240.0, damping: float = 18.5, mass: float = 1.0) -> float:
    """
    Dao động điều hòa tắt dần (underdamped spring) chuẩn vật lý cho độ nảy nhẹ ~4% của thẻ giấy.
    Chuẩn hóa để p(0) = 0 và p(1) = 1 mượt không khựng ở khung cuối.
    """
    if u <= 0.0:
        return 0.0
    if u >= 1.0:
        return 1.0

    # Quy đổi u in [0, 1] sang thời gian vật lý t in [0, 0.56s]
    t_max = 0.56
    t = u * t_max
    w0 = math.sqrt(stiffness / mass)
    zeta = damping / (2.0 * math.sqrt(stiffness * mass))

    def _raw(tv: float) -> float:
        if zeta < 1.0:
            wd = w0 * math.sqrt(1.0 - zeta * zeta)
            return 1.0 - math.exp(-zeta * w0 * tv) * (
                math.cos(wd * tv) + (zeta * w0 / wd) * math.sin(wd * tv)
            )
        return 1.0 - math.exp(-w0 * tv) * (1.0 + w0 * tv)

    val = _raw(t)
    end_val = _raw(t_max)
    if abs(end_val) > 1e-6:
        val = val / end_val
    # Blend nhẹ ở 12% cuối để khớp tuyệt đối 1.0 tại u=1
    if u > 0.88:
        blend = (u - 0.88) / 0.12
        val = val * (1.0 - blend) + 1.0 * blend
    return val


def _ease_out_cubic(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return 1.0 - (1.0 - u) ** 3


def _ease_out_quart(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return 1.0 - (1.0 - u) ** 4


def _ease_in_cubic(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return u ** 3


def _ease_in_quad(u: float) -> float:
    u = max(0.0, min(1.0, u))
    return u * u


def _smoothstep(u: float) -> float:
    """Đường cong S-curve đạo hàm 0 ở 2 đầu cho chuyển đổi shade/blur/shadow mượt không khựng."""
    u = max(0.0, min(1.0, u))
    return u * u * (3.0 - 2.0 * u)


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _transform_card_rgba(
    card_img: Image.Image,
    scale: float,
    dim: float,
    alpha: float,
    blur: float = 0.0,
) -> Optional[Image.Image]:
    """
    Scale sắc nét (BICUBIC), phủ tối mượt kiểu Apple/Sonner bằng lớp scrim than chì (#08090D)
    chỉ áp trên thân thẻ (giữ sạch quầng bóng ngoài), tùy chọn depth-blur quang học nhẹ và áp opacity.
    """
    if alpha <= 0.01 or scale <= 0.1:
        return None

    orig_w, orig_h = card_img.size
    new_w = max(8, int(round(orig_w * scale)))
    new_h = max(8, int(round(orig_h * scale)))

    if new_w != orig_w or new_h != orig_h:
        im = card_img.resize((new_w, new_h), Image.Resampling.BICUBIC)
    else:
        im = card_img.copy()

    if dim > 0.005:
        scrim_a = max(0, min(235, int(round(dim * 255))))
        # Chỉ phủ scrim tối lên phần thân thẻ đặc (alpha > 200), không làm đục quầng bóng mềm bên ngoài
        orig_a = im.getchannel("A")
        body_mask = orig_a.point(lambda px: scrim_a if px >= 220 else int(px * scrim_a / 220) if px >= 160 else 0)
        scrim = Image.new("RGBA", im.size, (8, 9, 13, 0))
        scrim.putalpha(body_mask)
        im = Image.alpha_composite(im, scrim)

    if blur > 0.15:
        # Chỉ làm dịu nhẹ nội dung RGB bên trong, GIỮ NGUYÊN kênh alpha sắc nét để viền thẻ không bị nhòe
        r, g, b, a_sharp = im.split()
        rgb_soft = Image.merge("RGB", (r, g, b)).filter(ImageFilter.GaussianBlur(radius=min(3.0, float(blur))))
        sr, sg, sb = rgb_soft.split()
        im = Image.merge("RGBA", (sr, sg, sb, a_sharp))

    if alpha < 0.995:
        r, g, b, a = im.split()
        a = a.point(lambda px: int(px * alpha))
        im = Image.merge("RGBA", (r, g, b, a))

    return im


def _paste_centered(
    canvas: Image.Image,
    layer: Optional[Image.Image],
    y_top: float,
    add_elevation_shadow: bool = False,
    shadow_alpha: float = 1.0,
    max_canvas_bottom: Optional[int] = None,
) -> None:
    if layer is None:
        return
    x = (FRAME_W - layer.width) // 2
    y = int(round(y_top))
    bottom_limit = min(canvas.height, int(max_canvas_bottom)) if max_canvas_bottom is not None else canvas.height
    if add_elevation_shadow and shadow_alpha > 0.02:
        # Bóng tách tầng mềm kiểu Apple chỉ bám theo đúng thân thẻ đặc (KHÔNG vẽ tràn ra vùng pad ngoài!)
        core_bbox = layer.getchannel("A").point(lambda px: 255 if px >= 220 else 0).getbbox()
        if core_bbox:
            cx0, cy0, cx1, cy1 = core_bbox
            cw = max(8, cx1 - cx0)
            ch = max(8, cy1 - cy0)
            sh_pad = 44
            sw = cw + sh_pad * 2
            sh = ch + sh_pad * 2
            shadow = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
            sd = ImageDraw.Draw(shadow)
            sd.rounded_rectangle(
                [sh_pad, sh_pad + 8, sh_pad + cw, sh_pad + ch + 10],
                radius=28,
                fill=(0, 0, 0, int(round(88 * max(0.0, min(1.0, shadow_alpha))))),
            )
            shadow = shadow.filter(ImageFilter.GaussianBlur(radius=24))
            sx = x + cx0 - sh_pad
            sy = y + cy0 - sh_pad
            src_x0 = max(0, -sx)
            src_y0 = max(0, -sy)
            dst_x = max(0, sx)
            dst_y = max(0, sy)
            src_x1 = min(sw, canvas.width - sx)
            src_y1 = min(sh, bottom_limit - sy)
            if src_x1 > src_x0 and src_y1 > src_y0:
                canvas.alpha_composite(shadow, dest=(dst_x, dst_y), source=(src_x0, src_y0, src_x1, src_y1))

    src_x0 = max(0, -x)
    src_y0 = max(0, -y)
    dst_x = max(0, x)
    dst_y = max(0, y)
    src_x1 = min(layer.width, canvas.width - x)
    src_y1 = min(layer.height, bottom_limit - y)
    if src_x1 > src_x0 and src_y1 > src_y0:
        canvas.alpha_composite(layer, dest=(dst_x, dst_y), source=(src_x0, src_y0, src_x1, src_y1))


def _min_local_y(back_cards_count: int = 0) -> float:
    """Chừa đúng khoảng trống phía trên cho số thẻ cũ đang xếp lùi (0 thẻ sau -> mở rộng tối đa cho bài dài)."""
    if back_cards_count <= 0:
        return 24.0
    if back_cards_count == 1:
        return 116.0
    return 196.0


def _limit_canvas_bottom(max_bottom_screen_y: Optional[int] = None) -> int:
    return (
        min(STACK_CANVAS_H - 24, int(max_bottom_screen_y) - STACK_CANVAS_Y)
        if max_bottom_screen_y is not None
        else (STACK_CANVAS_H - 24)
    )


def _available_card_height(
    max_bottom_screen_y: Optional[int] = None,
    back_cards_count: int = 0,
) -> int:
    return max(320, int(_limit_canvas_bottom(max_bottom_screen_y) - _min_local_y(back_cards_count)))


def _compute_active_y_local(
    card_h: int,
    preferred_screen_y: int,
    max_bottom_screen_y: Optional[int] = None,
    back_cards_count: int = 0,
) -> float:
    """Tính tọa độ Y trong canvas stack sao cho thẻ nằm gọn vùng an toàn, giãn theo nội dung và không đè phụ đề dưới."""
    preferred_local = float(preferred_screen_y - STACK_CANVAS_Y)
    min_local = _min_local_y(back_cards_count)
    limit_bottom = _limit_canvas_bottom(max_bottom_screen_y)
    max_local = max(min_local, float(limit_bottom - card_h))
    return max(min_local, min(preferred_local, max_local))


def _render_stack_frame(
    history_imgs: list[Image.Image],
    new_img: Image.Image,
    u: float,
    active_y_local: float,
    back_bottom_limit: Optional[int] = None,
) -> Image.Image:
    """
    Vẽ 1 khung hình RGBA 1080xSTACK_CANVAS_H tại tiến độ chuyển cảnh u in [0, 1].
    history_imgs: danh sách thẻ cũ gần nhất trước đó, sắp xếp từ mới nhất -> cũ nhất:
      history_imgs[0] đang từ slot 0 -> slot 1
      history_imgs[1] đang từ slot 1 -> slot 2
      history_imgs[2] đang từ slot 2 -> slot 3 (trượt thoát & mờ dần)
    """
    canvas = Image.new("RGBA", (FRAME_W, STACK_CANVAS_H), (0, 0, 0, 0))
    sp_front = _spring_underdamped(u, stiffness=245.0, damping=18.2)
    sp_back = _spring_underdamped(u, stiffness=215.0, damping=21.5)

    # Vẽ từ xa tới gần (Painter's Algorithm): slot 2->3, slot 1->2, slot 0->1, rồi thẻ mới vào slot 0
    max_hist = min(len(history_imgs), MAX_VISIBLE_BEHIND + 1)
    shade_u = _smoothstep(u)
    for depth in range(max_hist - 1, -1, -1):
        img = history_imgs[depth]
        src_cfg = SLOT_CONFIGS[depth]
        dst_cfg = SLOT_CONFIGS[min(depth + 1, len(SLOT_CONFIGS) - 1)]

        if depth >= MAX_VISIBLE_BEHIND:
            # Thẻ ở cuối hàng thoát êm (chỉ lúc thoát mới giảm alpha -> 0)
            eu = min(1.0, u / 0.72)
            p_move = _smoothstep(eu)
            p_alpha = 1.0 - _smoothstep(eu)
            dy = _lerp(src_cfg["dy"], dst_cfg["dy"], p_move)
            sc = _lerp(src_cfg["scale"], dst_cfg["scale"], p_move)
            dm = _lerp(src_cfg["dim"], dst_cfg["dim"], p_move)
            bl = _lerp(src_cfg["blur"], dst_cfg["blur"], p_move)
            al = src_cfg["alpha"] * p_alpha
        else:
            dy = _lerp(src_cfg["dy"], dst_cfg["dy"], sp_back)
            sc = _lerp(src_cfg["scale"], dst_cfg["scale"], sp_back)
            dm = _lerp(src_cfg["dim"], dst_cfg["dim"], shade_u)
            bl = _lerp(src_cfg["blur"], dst_cfg["blur"], shade_u)
            al = _lerp(src_cfg["alpha"], dst_cfg["alpha"], shade_u)

        layer = _transform_card_rgba(img, scale=sc, dim=dm, alpha=al, blur=bl)
        _paste_centered(canvas, layer, active_y_local + dy, max_canvas_bottom=back_bottom_limit)

    # Thẻ mới ở phía trước: trồi lên từ dưới + scale 0.92 -> 1.00 (overshoot nhẹ) + bóng tách tầng mượt theo smoothstep
    front_dy = 118.0 * (1.0 - sp_front)
    front_scale = 0.92 + 0.08 * sp_front
    front_alpha = _smoothstep(min(1.0, u / 0.44))
    front_layer = _transform_card_rgba(new_img, scale=front_scale, dim=0.0, alpha=front_alpha, blur=0.0)
    _paste_centered(
        canvas,
        front_layer,
        active_y_local + front_dy,
        add_elevation_shadow=bool(history_imgs),
        shadow_alpha=_smoothstep(u),
    )

    return canvas


def _render_stack_exit_frame(
    stack_imgs: list[Image.Image],
    u: float,
    active_y_local: float,
    back_bottom_limit: Optional[int] = None,
) -> Image.Image:
    """
    Vẽ 1 khung hình motion-out mượt cho cụm thẻ cuối video tại tiến độ u in [0, 1].
    Đồng bộ ngôn ngữ chuyển động card_stack kiểu Apple/Sonner: trượt nhẹ lên sâu vào nền, thu nhỏ tinh tế
    (không bao giờ về scale 0), tăng nhẹ độ tối + depth blur và mờ dần êm không overshoot.
    """
    canvas = Image.new("RGBA", (FRAME_W, STACK_CANVAS_H), (0, 0, 0, 0))
    u = max(0.0, min(1.0, u))
    visible = stack_imgs[: MAX_VISIBLE_BEHIND + 1]

    exit_targets = [
        {"dy": -88.0, "scale": 0.93, "dim": 0.24, "blur": 1.0, "finish_u": 1.00},
        {"dy": -172.0, "scale": 0.88, "dim": 0.52, "blur": 1.9, "finish_u": 0.86},
        {"dy": -232.0, "scale": 0.82, "dim": 0.68, "blur": 2.6, "finish_u": 0.72},
    ]

    for depth in range(len(visible) - 1, -1, -1):
        img = visible[depth]
        src_cfg = SLOT_CONFIGS[depth]
        dst_cfg = exit_targets[min(depth, len(exit_targets) - 1)]
        du = min(1.0, u / dst_cfg["finish_u"])
        p_move = _ease_in_quad(du)
        p_shade = _smoothstep(du)
        p_alpha = 1.0 - (0.35 * du + 0.65 * _ease_in_quad(du))

        dy = _lerp(src_cfg["dy"], dst_cfg["dy"], p_move)
        sc = _lerp(src_cfg["scale"], dst_cfg["scale"], p_move)
        dm = _lerp(src_cfg["dim"], dst_cfg["dim"], p_shade)
        bl = _lerp(src_cfg["blur"], dst_cfg["blur"], p_shade)
        al = src_cfg["alpha"] * p_alpha

        layer = _transform_card_rgba(img, scale=sc, dim=dm, alpha=al, blur=bl)
        _paste_centered(
            canvas,
            layer,
            active_y_local + dy,
            add_elevation_shadow=(depth == 0 and len(visible) > 1),
            shadow_alpha=al,
            max_canvas_bottom=(back_bottom_limit if depth > 0 else None),
        )

    return canvas


def _render_stack_loop_clean_frame(
    history_imgs: list[Image.Image],
    op_img: Image.Image,
    u: float,
    op_active_y_local: float,
    back_bottom_limit: Optional[int] = None,
) -> Image.Image:
    """
    Chế độ loop 'clean': cuối video, thẻ OP gốc trồi từ dưới lên stack đè lên thẻ cuối,
    đồng thời các thẻ cũ phía sau trượt lùi lên và mờ tan hoàn toàn về alpha=0.
    Tại u=1.0 trên màn hình chỉ còn đúng 1 thẻ OP đứng ở slot 0 (khớp 100% pixel với frame mở đầu t=0).
    """
    canvas = Image.new("RGBA", (FRAME_W, STACK_CANVAS_H), (0, 0, 0, 0))
    u = max(0.0, min(1.0, u))
    sp_front = _spring_underdamped(u, stiffness=245.0, damping=18.2)
    sp_back = _spring_underdamped(u, stiffness=215.0, damping=21.5)

    exit_targets = [
        {"dy": -128.0, "scale": 0.90, "dim": 0.44, "blur": 1.35, "fade_start": 0.30, "fade_end": 0.92},
        {"dy": -196.0, "scale": 0.84, "dim": 0.60, "blur": 1.85, "fade_start": 0.16, "fade_end": 0.80},
        {"dy": -244.0, "scale": 0.78, "dim": 0.72, "blur": 2.20, "fade_start": 0.05, "fade_end": 0.68},
    ]

    max_hist = min(len(history_imgs), MAX_VISIBLE_BEHIND + 1)
    max_back_alpha = 0.0
    for depth in range(max_hist - 1, -1, -1):
        img = history_imgs[depth]
        src_cfg = SLOT_CONFIGS[depth]
        dst_cfg = exit_targets[min(depth, len(exit_targets) - 1)]
        p_move = sp_back if depth == 0 else _smoothstep(min(1.0, u / dst_cfg["fade_end"]))
        p_shade = _smoothstep(min(1.0, u / dst_cfg["fade_end"]))

        if u <= dst_cfg["fade_start"]:
            al = src_cfg["alpha"]
        elif u >= dst_cfg["fade_end"]:
            al = 0.0
        else:
            fu = (u - dst_cfg["fade_start"]) / max(1e-4, dst_cfg["fade_end"] - dst_cfg["fade_start"])
            al = src_cfg["alpha"] * (1.0 - _smoothstep(fu))

        max_back_alpha = max(max_back_alpha, al)
        dy = _lerp(src_cfg["dy"], dst_cfg["dy"], p_move)
        sc = _lerp(src_cfg["scale"], dst_cfg["scale"], p_move)
        dm = _lerp(src_cfg["dim"], dst_cfg["dim"], p_shade)
        bl = _lerp(src_cfg["blur"], dst_cfg["blur"], p_shade)

        layer = _transform_card_rgba(img, scale=sc, dim=dm, alpha=al, blur=bl)
        _paste_centered(canvas, layer, op_active_y_local + dy, max_canvas_bottom=back_bottom_limit)

    front_dy = 118.0 * (1.0 - sp_front)
    front_scale = 0.92 + 0.08 * sp_front
    front_alpha = _smoothstep(min(1.0, u / 0.44))
    # Bóng tách tầng chỉ hiện khi thẻ cũ phía sau còn hiện hữu, và tắt sạch về 0 tại u=1.0 để khớp frame 0!
    sep_shadow = _smoothstep(min(1.0, u / 0.55)) * max_back_alpha
    front_layer = _transform_card_rgba(op_img, scale=front_scale, dim=0.0, alpha=front_alpha, blur=0.0)
    _paste_centered(
        canvas,
        front_layer,
        op_active_y_local + front_dy,
        add_elevation_shadow=(sep_shadow > 0.02),
        shadow_alpha=sep_shadow,
    )

    return canvas


def _encode_frames_to_rgba_mov(frames: list[Image.Image], dst_mov: Path, fps: int = FPS) -> bool:
    """Đóng gói chuỗi khung hình RGBA (10-14 frame) thành file .mov codec PNG lossless có kênh alpha."""
    if not frames:
        return False
    w, h = frames[0].size
    cmd = [
        FFMPEG_BIN, "-y",
        "-f", "rawvideo",
        "-pix_fmt", "rgba",
        "-s", f"{w}x{h}",
        "-r", str(fps),
        "-i", "pipe:0",
        "-c:v", "png",
        "-pix_fmt", "rgba",
        str(dst_mov),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    assert proc.stdin is not None
    try:
        for fr in frames:
            proc.stdin.write(fr.tobytes())
        proc.stdin.close()
    except Exception:
        proc.kill()
        proc.wait(timeout=5)
        return False
    proc.wait(timeout=60)
    return proc.returncode == 0 and dst_mov.exists() and dst_mov.stat().st_size > 200


def build_card_stack_segments(
    card_entries: list[tuple[Path, float, float]],
    render_tmp: Path,
    preferred_screen_y: int = 460,
    transition_dur: float = TRANSITION_DUR,
    max_bottom_screen_y: Optional[int] = None,
    exit_last_card: bool = True,
    max_end_t: Optional[float] = None,
    loop_mode: str = "off",
) -> list[StackClipSegment]:
    """
    Sinh toàn bộ các đoạn animation xếp hàng cho danh sách thẻ [(card_png, start_t, end_t), ...].
    - loop_mode='off': thẻ đầu bay vào, thẻ cuối motion-out mượt (khi exit_last_card=True).
    - loop_mode='clean' (>=2 thẻ): mở đầu thẻ OP đứng sẵn 1 mình ở slot 0 (t=0); cuối video thẻ OP bay lên
      stack đè thẻ cuối đồng thời các thẻ cũ mờ tan hết -> khớp 100% pixel với frame đầu t=0.
    - loop_mode='infinite' (>=2 thẻ): mở đầu thẻ OP đứng sẵn ở slot 0 với thẻ cuối & áp chót phía sau;
      cuối video thẻ OP bay lên đẩy thẻ cuối & áp chót ra slot 1/2 -> khớp 100% pixel với frame đầu t=0.
    """
    segments: list[StackClipSegment] = []
    valid_entries = [
        (card_path, start_t, end_t)
        for card_path, start_t, end_t in card_entries
        if card_path.exists() and end_t > start_t + 0.05
    ]
    if not valid_entries:
        return segments

    eff_loop = loop_mode if (loop_mode in {"clean", "infinite"} and len(valid_entries) >= 2) else "off"
    back_bottom_limit = _limit_canvas_bottom(max_bottom_screen_y)

    # Nạp và căn sẵn kích thước an toàn cho toàn bộ ảnh thẻ trước (cần để đồng bộ vòng lặp đầu-cuối)
    fitted_cards: list[Image.Image] = []
    for idx, (card_path, _, _) in enumerate(valid_entries):
        with Image.open(card_path) as raw_im:
            im = raw_im.convert("RGBA")
        if eff_loop == "infinite":
            bc = min(len(valid_entries) - 1, MAX_VISIBLE_BEHIND)
        else:
            bc = min(idx, MAX_VISIBLE_BEHIND)
        avail_h = _available_card_height(max_bottom_screen_y, back_cards_count=bc)
        if im.height > avail_h:
            fit_scale = avail_h / float(im.height)
            im = im.resize(
                (max(8, int(round(im.width * fit_scale))), max(8, int(round(im.height * fit_scale)))),
                Image.Resampling.LANCZOS,
            )
        fitted_cards.append(im)

    history_imgs: list[Image.Image] = []  # Mới nhất ở đầu danh sách
    if eff_loop == "infinite":
        # Khởi tạo lịch sử phía sau OP bằng đúng 1–2 thẻ cuối cùng của video (trừ OP)
        tail_candidates = [fitted_cards[i] for i in range(len(fitted_cards) - 1, 0, -1)]
        history_imgs = tail_candidates[:MAX_VISIBLE_BEHIND]

    op_active_y_local = _compute_active_y_local(
        fitted_cards[0].height,
        preferred_screen_y,
        max_bottom_screen_y=max_bottom_screen_y,
        back_cards_count=len(history_imgs),
    )
    first_settled_frame: Optional[Image.Image] = None

    for idx, ((_, start_t, end_t), new_img) in enumerate(zip(valid_entries, fitted_cards)):
        back_count = min(len(history_imgs), MAX_VISIBLE_BEHIND)
        active_y_local = (
            op_active_y_local
            if idx == 0
            else _compute_active_y_local(
                new_img.height,
                preferred_screen_y,
                max_bottom_screen_y=max_bottom_screen_y,
                back_cards_count=back_count,
            )
        )
        dur = end_t - start_t

        # Với loop_mode='clean' / 'infinite': thẻ đầu (idx=0) đứng sẵn từ t=0.00 (không bay vào lại từ trống)
        if idx == 0 and eff_loop != "off":
            settled_frame = _render_stack_frame(
                history_imgs,
                new_img,
                1.0,
                active_y_local,
                back_bottom_limit=back_bottom_limit,
            )
            first_settled_frame = settled_frame
            hold_png = render_tmp / "stack_hold_00.png"
            settled_frame.save(hold_png, "PNG")
            segments.append(
                StackClipSegment(
                    file_path=hold_png,
                    start_t=0.0,
                    end_t=end_t,
                    is_animated_video=False,
                    y_pos=STACK_CANVAS_Y,
                )
            )
        else:
            trans_dur = min(max(0.18, float(transition_dur)), max(0.18, dur * 0.45))
            n_frames = max(6, int(round(trans_dur * FPS)))
            actual_trans_dur = n_frames / float(FPS)

            anim_frames: list[Image.Image] = []
            for f_idx in range(n_frames):
                u = f_idx / float(max(1, n_frames - 1))
                anim_frames.append(
                    _render_stack_frame(
                        history_imgs,
                        new_img,
                        u,
                        active_y_local,
                        back_bottom_limit=back_bottom_limit,
                    )
                )

            mov_path = render_tmp / f"stack_anim_{idx:02d}.mov"
            if _encode_frames_to_rgba_mov(anim_frames, mov_path, fps=FPS):
                segments.append(
                    StackClipSegment(
                        file_path=mov_path,
                        start_t=start_t,
                        end_t=min(end_t, start_t + actual_trans_dur),
                        is_animated_video=True,
                        y_pos=STACK_CANVAS_Y,
                    )
                )
                hold_start = start_t + actual_trans_dur
            else:
                hold_start = start_t

            if hold_start < end_t - 0.01:
                settled_frame = anim_frames[-1]
                hold_png = render_tmp / f"stack_hold_{idx:02d}.png"
                settled_frame.save(hold_png, "PNG")
                segments.append(
                    StackClipSegment(
                        file_path=hold_png,
                        start_t=hold_start,
                        end_t=end_t,
                        is_animated_video=False,
                        y_pos=STACK_CANVAS_Y,
                    )
                )

        # Kết thúc thẻ cuối: hoặc loop OP bay lên stack đè thẻ cuối, hoặc motion-out mượt
        is_last = idx == len(valid_entries) - 1
        if is_last and eff_loop != "off" and exit_last_card:
            op_img = fitted_cards[0]
            end_history = [new_img] + history_imgs[:MAX_VISIBLE_BEHIND]
            if eff_loop == "infinite" and len(valid_entries) == 2:
                # Với đúng 2 thẻ [OP, cmt1], tránh lặp OP ở cả slot 0 lẫn slot 2
                end_history = [new_img]
            loop_in_dur = max(0.36, min(0.55, float(transition_dur) * 1.10))
            if max_end_t is not None:
                avail_tail = max(0.0, float(max_end_t) - end_t)
                loop_in_dur = min(loop_in_dur, max(0.20, avail_tail - 0.04)) if avail_tail >= 0.24 else 0.0
            if loop_in_dur >= 0.20:
                n_loop = max(7, int(round(loop_in_dur * FPS)))
                actual_loop_dur = n_loop / float(FPS)
                if eff_loop == "clean":
                    loop_frames = [
                        _render_stack_loop_clean_frame(
                            end_history,
                            op_img,
                            (f_idx + 1) / float(n_loop),
                            op_active_y_local,
                            back_bottom_limit=back_bottom_limit,
                        )
                        for f_idx in range(n_loop)
                    ]
                else:
                    loop_frames = [
                        _render_stack_frame(
                            end_history,
                            op_img,
                            (f_idx + 1) / float(n_loop),
                            op_active_y_local,
                            back_bottom_limit=back_bottom_limit,
                        )
                        for f_idx in range(n_loop)
                    ]
                loop_mov = render_tmp / "stack_loop_in.mov"
                if _encode_frames_to_rgba_mov(loop_frames, loop_mov, fps=FPS):
                    loop_end_t = end_t + actual_loop_dur
                    segments.append(
                        StackClipSegment(
                            file_path=loop_mov,
                            start_t=end_t,
                            end_t=loop_end_t,
                            is_animated_video=True,
                            y_pos=STACK_CANVAS_Y,
                        )
                    )
                    # Giữ đúng trạng thái khớp 100% frame mở đầu cho phần tail ngắn còn lại tới hết video
                    final_end = float(max_end_t) if max_end_t is not None else (loop_end_t + 0.15)
                    if final_end > loop_end_t + 0.01:
                        loop_hold_png = render_tmp / "stack_loop_hold.png"
                        (first_settled_frame or loop_frames[-1]).save(loop_hold_png, "PNG")
                        segments.append(
                            StackClipSegment(
                                file_path=loop_hold_png,
                                start_t=loop_end_t,
                                end_t=final_end + 0.05,
                                is_animated_video=False,
                                y_pos=STACK_CANVAS_Y,
                            )
                        )
        elif is_last and exit_last_card:
            out_dur = max(0.26, min(0.45, float(transition_dur) * 0.90))
            if max_end_t is not None:
                avail_tail = max(0.0, float(max_end_t) - end_t - 0.05)
                out_dur = min(out_dur, avail_tail) if avail_tail >= 0.16 else 0.0
            if out_dur >= 0.16:
                n_out = max(6, int(round(out_dur * FPS)))
                actual_out_dur = n_out / float(FPS)
                stack_imgs = [new_img] + history_imgs[:MAX_VISIBLE_BEHIND]
                out_frames = [
                    _render_stack_exit_frame(
                        stack_imgs,
                        (f_idx + 1) / float(n_out),
                        active_y_local,
                        back_bottom_limit=back_bottom_limit,
                    )
                    for f_idx in range(n_out)
                ]
                out_mov = render_tmp / f"stack_out_{idx:02d}.mov"
                if _encode_frames_to_rgba_mov(out_frames, out_mov, fps=FPS):
                    segments.append(
                        StackClipSegment(
                            file_path=out_mov,
                            start_t=end_t,
                            end_t=end_t + actual_out_dur,
                            is_animated_video=True,
                            y_pos=STACK_CANVAS_Y,
                        )
                    )

        # Đẩy thẻ vừa hiển thị vào đầu hàng lịch sử để làm thẻ nền cho lượt tiếp theo
        history_imgs.insert(0, new_img)
        if len(history_imgs) > MAX_VISIBLE_BEHIND + 1:
            history_imgs.pop()

    return segments


def build_attachment_pop_segments(
    att_entries: list[tuple[Path, float, float]],
    render_tmp: Path,
    exit_last_attachment: bool = False,
    max_end_t: Optional[float] = None,
) -> list[StackClipSegment]:
    """Tạo hiệu ứng pop-in lò xo và motion-out mượt cho mọi ảnh đính kèm (cả giữa video lẫn ảnh cuối)."""
    segments: list[StackClipSegment] = []
    valid_entries = [
        (img_path, start_t, end_t)
        for img_path, start_t, end_t in att_entries
        if img_path.exists() and end_t > start_t + 0.1
    ]
    for idx, (img_path, start_t, end_t) in enumerate(valid_entries):
        with Image.open(img_path) as raw_im:
            im = raw_im.convert("RGBA")
        # Đảm bảo ảnh đính kèm gọn trong chiều rộng 944px và cao tối đa 1240px
        scale_fit = min(944.0 / max(1, im.width), 1240.0 / max(1, im.height), 1.0)
        if scale_fit < 0.999:
            im = im.resize(
                (int(round(im.width * scale_fit)), int(round(im.height * scale_fit))),
                Image.Resampling.LANCZOS,
            )

        dur = end_t - start_t
        pop_dur = min(IMAGE_POP_DUR, max(0.14, dur * 0.30))
        n_frames = max(5, int(round(pop_dur * FPS)))
        actual_pop = n_frames / float(FPS)
        target_y = (STACK_CANVAS_H - im.height) / 2.0

        # Motion vào dứt khoát kiểu Apple/Linear: không nảy overshoot rườm rà, nâng nhẹ +20px và scale 0.965 -> 1.00
        frames: list[Image.Image] = []
        for f_idx in range(n_frames):
            u = f_idx / float(max(1, n_frames - 1))
            p = _ease_out_quart(u)
            sc = 0.965 + 0.035 * p
            dy = 20.0 * (1.0 - p)
            al = _ease_out_cubic(min(1.0, u / 0.55))
            canvas = Image.new("RGBA", (FRAME_W, STACK_CANVAS_H), (0, 0, 0, 0))
            layer = _transform_card_rgba(im, scale=sc, dim=0.0, alpha=al)
            _paste_centered(canvas, layer, target_y + dy)
            frames.append(canvas)

        mov_path = render_tmp / f"att_anim_{idx:02d}.mov"
        if _encode_frames_to_rgba_mov(frames, mov_path, fps=FPS):
            segments.append(
                StackClipSegment(
                    file_path=mov_path,
                    start_t=start_t,
                    end_t=min(end_t, start_t + actual_pop),
                    is_animated_video=True,
                    y_pos=STACK_CANVAS_Y,
                )
            )
            hold_start = start_t + actual_pop
        else:
            hold_start = start_t

        # Motion ra gọn gàng, dứt khoát: ảnh cuối thoát trong tail sau end_t; ảnh giữa thoát trong 0.18s cuối
        is_last = idx == len(valid_entries) - 1
        out_start: Optional[float] = None
        out_dur = 0.0
        hold_end = end_t
        if is_last and exit_last_attachment:
            out_dur = 0.24
            if max_end_t is not None:
                avail_tail = max(0.0, float(max_end_t) - end_t - 0.05)
                out_dur = min(out_dur, avail_tail) if avail_tail >= 0.14 else 0.0
            if out_dur >= 0.14:
                out_start = end_t
        else:
            rem_dur = max(0.0, end_t - hold_start)
            cand_out = min(IMAGE_EXIT_DUR, rem_dur * 0.40)
            if cand_out >= 0.12:
                n_out_tmp = max(4, int(round(cand_out * FPS)))
                actual_out_tmp = n_out_tmp / float(FPS)
                if end_t - actual_out_tmp >= hold_start:
                    out_dur = actual_out_tmp
                    out_start = end_t - actual_out_tmp
                    hold_end = out_start

        if hold_start < hold_end - 0.01:
            hold_png = render_tmp / f"att_hold_{idx:02d}.png"
            frames[-1].save(hold_png, "PNG")
            segments.append(
                StackClipSegment(
                    file_path=hold_png,
                    start_t=hold_start,
                    end_t=hold_end,
                    is_animated_video=False,
                    y_pos=STACK_CANVAS_Y,
                )
            )

        if out_start is not None and out_dur >= 0.12:
            n_out = max(4, int(round(out_dur * FPS)))
            actual_out = n_out / float(FPS)
            out_frames: list[Image.Image] = []
            for f_idx in range(n_out):
                u = (f_idx + 1) / float(n_out)
                p_move = _ease_in_cubic(u)
                sc = _lerp(1.0, 0.97, p_move)
                dy = _lerp(0.0, -14.0, p_move)
                al = 1.0 - _smoothstep(u)
                canvas = Image.new("RGBA", (FRAME_W, STACK_CANVAS_H), (0, 0, 0, 0))
                layer = _transform_card_rgba(im, scale=sc, dim=0.0, alpha=al)
                _paste_centered(canvas, layer, target_y + dy)
                out_frames.append(canvas)
            out_mov = render_tmp / f"att_out_{idx:02d}.mov"
            if _encode_frames_to_rgba_mov(out_frames, out_mov, fps=FPS):
                segments.append(
                    StackClipSegment(
                        file_path=out_mov,
                        start_t=out_start,
                        end_t=out_start + actual_out,
                        is_animated_video=True,
                        y_pos=STACK_CANVAS_Y,
                    )
                )

    return segments
