"""Shared rounded frame for static attachments and FFmpeg video overlays."""
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

PAD = 22
RADIUS = 28
MAX_CONTENT = (944 - 2 * PAD, 1240 - 2 * PAD)


def frame_layers(size: tuple[int, int], radius: int = RADIUS) -> tuple[Image.Image, Image.Image]:
    """Build a soft clip mask and transparent, padded rim/shadow in output pixels."""
    width, height = size
    radius = min(radius, width // 4, height // 4)
    # Supersample only the static outline. The video pixels are never blurred.
    factor = 3
    mask = Image.new("L", (width * factor, height * factor))
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle((0, 0, mask.width - 1, mask.height - 1), radius * factor, fill=255)
    mask = mask.resize(size, Image.Resampling.LANCZOS)
    canvas = (width + 2 * PAD, height + 2 * PAD)
    shadow = Image.new("L", canvas)
    shadow.paste(185, (PAD, PAD + 6, PAD + width, PAD + height + 6), mask)
    shadow = shadow.filter(ImageFilter.GaussianBlur(16))
    shadow.paste(0, (PAD, PAD, PAD + width, PAD + height), mask)
    frame = Image.new("RGBA", canvas)
    frame.putalpha(shadow)
    if radius >= 2:
        inner = Image.new("L", size)
        ImageDraw.Draw(inner).rounded_rectangle((2, 2, width - 3, height - 3), radius - 2, fill=255)
        rim = ImageChops.subtract(mask, inner).point(lambda a: a * 48 / 255)
        outline = Image.new("RGBA", size, "white")
        outline.putalpha(rim)
        frame.alpha_composite(outline, (PAD, PAD))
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
