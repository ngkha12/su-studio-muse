"""Shared rounded frame for static attachments and FFmpeg video overlays (Apple 2-layer soft shadow + top glass rim)."""
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

PAD = 36
RADIUS = 28
MAX_CONTENT = (944 - 2 * PAD, 1240 - 2 * PAD)


def frame_layers(size: tuple[int, int], radius: int = RADIUS) -> tuple[Image.Image, Image.Image]:
    """Build a soft clip mask and transparent, padded Apple-style rim/2-layer shadow in output pixels."""
    width, height = size
    radius = min(radius, width // 4, height // 4)
    # Supersample only the static outline. The video pixels are never blurred.
    factor = 3
    mask = Image.new("L", (width * factor, height * factor))
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle((0, 0, mask.width - 1, mask.height - 1), radius * factor, fill=255)
    mask = mask.resize(size, Image.Resampling.LANCZOS)
    canvas = (width + 2 * PAD, height + 2 * PAD)

    # Bóng đổ mềm 2 tầng đồng bộ 100% với thẻ Threads (ambient tản rộng + contact sát đáy)
    ambient = Image.new("RGBA", canvas, (0, 0, 0, 0))
    amb_a = Image.new("L", canvas, 0)
    amb_a.paste(86, (PAD, PAD + 11, PAD + width, PAD + height + 11), mask)
    amb_a = amb_a.filter(ImageFilter.GaussianBlur(20))
    ambient.putalpha(amb_a)

    contact = Image.new("RGBA", canvas, (0, 0, 0, 0))
    con_a = Image.new("L", canvas, 0)
    con_a.paste(94, (PAD, PAD + 4, PAD + width, PAD + height + 4), mask)
    con_a = con_a.filter(ImageFilter.GaussianBlur(7))
    contact.putalpha(con_a)

    frame = Image.new("RGBA", canvas, (0, 0, 0, 0))
    frame.alpha_composite(ambient)
    frame.alpha_composite(contact)
    # Đục rỗng phần ruột thẻ để không làm tối ảnh/video khi overlay frame lên trên
    clear_a = frame.getchannel("A")
    clear_a.paste(0, (PAD, PAD, PAD + width, PAD + height), mask)
    frame.putalpha(clear_a)

    if radius >= 2:
        inner = Image.new("L", size)
        ImageDraw.Draw(inner).rounded_rectangle((2, 2, width - 3, height - 3), radius - 2, fill=255)
        ring = ImageChops.subtract(mask, inner)

        # Viền mảnh đều toàn khung + bắt sáng tinh tế ở cạnh trên (đồng bộ thẻ Threads)
        base_rim = Image.new("RGBA", size, "white")
        base_rim.putalpha(ring.point(lambda a: int(a * 26 / 255)))
        frame.alpha_composite(base_rim, (PAD, PAD))

        fade_h = min(36, height)
        grad_a = Image.new("L", (1, height), 0)
        for gy in range(fade_h):
            val = int(round(58 * ((1.0 - gy / float(max(1, fade_h))) ** 1.8)))
            grad_a.putpixel((0, gy), val)
        grad_mask = grad_a.resize(size, Image.Resampling.BILINEAR)
        top_rim = Image.new("RGBA", size, "white")
        top_rim.putalpha(ImageChops.multiply(ring, grad_mask))
        frame.alpha_composite(top_rim, (PAD, PAD))

    return mask, frame


def frame_image(image: Image.Image, radius: int = RADIUS) -> Image.Image:
    mask, frame = frame_layers(image.size, radius)
    face = image.convert("RGBA")
    face.putalpha(ImageChops.multiply(face.getchannel("A"), mask))
    out = Image.new("RGBA", frame.size)
    out.paste(face, (PAD, PAD))
    out.alpha_composite(frame)
    return out


def video_frame_files(work: Path, width: int, height: int) -> tuple[Path, Path]:
    """Share the same two static inputs across clips of equal size within a render."""
    paths = tuple(work / f"attachment_{width}x{height}_{layer}.png" for layer in ("mask", "frame"))
    if not all(path.is_file() for path in paths):
        for path, layer in zip(paths, frame_layers((width, height))):
            layer.save(path)
    return paths
