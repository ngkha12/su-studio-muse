"""Bộ cào Meta Threads Dark Mode sâu & raw (không lọc AI) và dựng ảnh thẻ Storyboard bằng Playwright + Pillow."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import hashlib
import html
import json
from pathlib import Path
import re
from typing import Any, Optional
from urllib.parse import urlparse, urlunparse
import uuid

import httpx
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from playwright.async_api import async_playwright

from .config import AUTH_DIR, THREADS_STATE_FILE

_CHROMIUM_ARGS = ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"]

# Bảng màu avatar đẹp, đa dạng theo hash username cho thẻ Storyboard
_AVATAR_GRADIENTS = [
    ("#2563EB", "#1D4ED8"),
    ("#EC4899", "#BE185D"),
    ("#8B5CF6", "#6D28D9"),
    ("#10B981", "#047857"),
    ("#F59E0B", "#B45309"),
    ("#06B6D4", "#0E7490"),
    ("#EF4444", "#B91C1C"),
    ("#6366F1", "#4338CA"),
]


@dataclass
class ScrapedCardRaw:
    """Dữ liệu thô của 1 thẻ bài viết hoặc bình luận vừa cào được."""

    card_id: str
    role: str  # main_post | author_chain | comment
    username: str
    display_name: str
    text: str
    likes_str: str
    likes_count: int = 0
    permalink: str = ""
    image_path: Optional[Path] = None
    image_width: int = 940
    image_height: int = 360
    image_urls: list[str] = field(default_factory=list)
    attached_images: list[dict] = field(default_factory=list)


def normalize_threads_url(url: str) -> tuple[str, Optional[str], Optional[str]]:
    """Chuẩn hóa link Threads và tách ra author trên URL cùng shortcode bài viết."""
    raw = url.strip()
    if not raw.startswith("http"):
        raw = "https://" + raw
    parsed = urlparse(raw)
    host = parsed.netloc.lower().replace("threads.net", "threads.com")
    if "threads.com" not in host:
        raise ValueError("Link không hợp lệ! Vui lòng nhập đường dẫn từ threads.com hoặc threads.net.")
    cleaned = urlunparse(("https", host, parsed.path, "", "", ""))

    author_match = re.search(r"/@([^/]+)/post/([^/?#]+)", parsed.path)
    if author_match:
        return cleaned, author_match.group(1).lower(), author_match.group(2)

    alt_match = re.search(r"/post/([^/?#]+)", parsed.path)
    return cleaned, None, alt_match.group(1) if alt_match else None


def parse_engagement_count(raw: str) -> int:
    """Chuyển chuỗi lượt thích Tiếng Việt / Tiếng Anh ('1,2K', '3,4 N', '1,5 triệu', '245') sang số nguyên."""
    s = (raw or "").strip().lower()
    if not s:
        return 0
    s = s.replace("\xa0", " ").strip()
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(triệu|trieu|m|k|n|nghìn|nghin)?", s)
    if not m:
        return 0
    num_str = m.group(1)
    unit = (m.group(2) or "").strip()
    if unit:
        num = float(num_str.replace(",", "."))
        if unit in {"triệu", "trieu", "m"}:
            return int(round(num * 1_000_000))
        if unit in {"k", "n", "nghìn", "nghin"}:
            return int(round(num * 1_000))
        return int(round(num))
    digits = re.sub(r"[.,]", "", num_str)
    return int(digits) if digits.isdigit() else 0


def parse_comment_usernames(raw: Any) -> list[tuple[str, str]]:
    """Chuẩn hóa danh sách username comment do Muse AI truyền vào, giữ nguyên đúng thứ tự."""
    if raw is None:
        return []

    raw_items: list[Any] = []
    if isinstance(raw, (list, tuple)):
        raw_items = list(raw)
    else:
        text = str(raw).strip()
        if not text:
            return []
        if text.startswith("[") and text.endswith("]"):
            try:
                loaded = json.loads(text)
                raw_items = loaded if isinstance(loaded, list) else [text]
            except Exception:
                raw_items = re.split(r"[,;|\n\r]+", text)
        elif any(sep in text for sep in (",", ";", "|", "\n", "\r")):
            raw_items = re.split(r"[,;|\n\r]+", text)
        elif ":" in text:
            raw_items = [text]
        else:
            raw_items = re.split(r"\s+", text)

    targets: list[tuple[str, str]] = []
    url_user_re = re.compile(r"https?://(?:www\.)?threads\.(?:com|net)/@([^/?#:\s]+)", re.IGNORECASE)

    for item in raw_items:
        if isinstance(item, dict):
            u_raw = str(item.get("username") or item.get("user") or item.get("handle") or "").strip()
            h_raw = str(item.get("text") or item.get("hint") or item.get("keyword") or "").strip()
        else:
            s = str(item).strip()
            if not s:
                continue
            url_m = url_user_re.search(s)
            if url_m:
                u_raw = url_m.group(1)
                rest = s[url_m.end():]
                h_raw = rest.split(":", 1)[1].strip() if ":" in rest else ""
            elif ":" in s:
                u_raw, h_raw = s.split(":", 1)
            else:
                u_raw, h_raw = s, ""

        u_norm = u_raw.strip().lstrip("@").strip(" \t\r\n.,;\"'").lower()
        h_norm = h_raw.strip().lower()
        if u_norm:
            targets.append((u_norm, h_norm))

    return targets


def select_comments_by_usernames(
    comment_cards: list[Any],
    raw_usernames: Any,
) -> tuple[list[Any], list[str]]:
    """Lọc và sắp xếp comment_cards theo đúng thứ tự username trong raw_usernames."""
    targets = parse_comment_usernames(raw_usernames)
    if not targets:
        return list(comment_cards), []

    def _card_user(card: Any) -> str:
        val = card.get("username", "") if isinstance(card, dict) else getattr(card, "username", "")
        return str(val or "").strip().lstrip("@").lower()

    def _card_text(card: Any) -> str:
        if isinstance(card, dict):
            val = card.get("raw_text") or card.get("text") or ""
        else:
            val = getattr(card, "raw_text", "") or getattr(card, "text", "")
        return str(val or "").strip().lower()

    used_indices: set[int] = set()
    selected: list[Any] = []
    missing: list[str] = []

    indexed_cards = [(idx, _card_user(c), _card_text(c)) for idx, c in enumerate(comment_cards)]

    for target_user, text_hint in targets:
        chosen_idx: Optional[int] = None

        if text_hint:
            for idx, c_user, c_text in indexed_cards:
                if idx not in used_indices and c_user == target_user and text_hint in c_text:
                    chosen_idx = idx
                    break
        if chosen_idx is None:
            for idx, c_user, _ in indexed_cards:
                if idx not in used_indices and c_user == target_user:
                    chosen_idx = idx
                    break
        if chosen_idx is None and len(target_user) >= 3:
            if text_hint:
                for idx, c_user, c_text in indexed_cards:
                    if idx not in used_indices and (target_user in c_user or c_user in target_user) and text_hint in c_text:
                        chosen_idx = idx
                        break
            if chosen_idx is None:
                for idx, c_user, _ in indexed_cards:
                    if idx not in used_indices and (target_user in c_user or c_user in target_user):
                        chosen_idx = idx
                        break

        if chosen_idx is not None:
            used_indices.add(chosen_idx)
            selected.append(comment_cards[chosen_idx])
        else:
            missing.append(target_user)

    return selected, missing


def _load_ui_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
            "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]
        if bold
        else [
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/System/Library/Fonts/Helvetica.ttc",
            "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ]
    )
    for fp in candidates:
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                continue
    return ImageFont.load_default()


def comment_identity_key(username: str, permalink: str, text: str) -> str:
    """Tạo khóa nhận diện duy nhất cho một thẻ/comment để chống trùng khi cuộn tăng dần."""
    perm = (permalink or "").split("?")[0].strip().lower()
    m = re.search(r"/post/([^/?#]+)", perm)
    if m:
        return f"post:{m.group(1)}"
    clean_t = re.sub(r"\s+", " ", (text or "").strip().lower())[:120]
    return f"txt:{(username or '').strip().lower()}::{clean_t}"


def polish_card_image(
    raw_png_path: Path,
    out_png_path: Path,
    target_width: Optional[int] = None,
    radius: int = 28,
    role: str = "comment",
) -> tuple[int, int]:
    """Hậu kỳ ảnh thẻ Threads Dark Mode: bo góc tinh tế, viền sáng nhẹ giúp tách lớp khi xếp hàng & đổ bóng mềm."""
    if target_width is None:
        target_width = 948 if role == "main_post" else 920
    target_width = target_width // 2 * 2

    with Image.open(raw_png_path) as im:
        im = im.convert("RGBA")
        orig_w, orig_h = im.size
        if orig_w <= 0 or orig_h <= 0:
            raise ValueError("Ảnh thẻ chụp được bị rỗng.")

        ratio = target_width / float(orig_w)
        target_h = max(120, int(round(orig_h * ratio) // 2 * 2))
        if target_h > 1060:
            im = im.resize((target_width, target_h), Image.Resampling.LANCZOS)
            im = im.crop((0, 0, target_width, 1060))
            target_h = 1060
        else:
            im = im.resize((target_width, target_h), Image.Resampling.LANCZOS)

        mask = Image.new("L", (target_width, target_h), 0)
        mask_draw = ImageDraw.Draw(mask)
        mask_draw.rounded_rectangle([(0, 0), (target_width, target_h)], radius=radius, fill=255)

        rounded_card = Image.new("RGBA", (target_width, target_h), (0, 0, 0, 0))
        rounded_card.paste(im, (0, 0), mask)

        # Viền sáng hairline giúp mép thẻ nổi bật và phân tầng rõ khi xếp chồng card_stack
        rim = ImageDraw.Draw(rounded_card)
        rim.rounded_rectangle(
            [(1, 1), (target_width - 2, target_h - 2)],
            radius=radius,
            outline=(255, 255, 255, 34),
            width=2,
        )

        pad = 28
        canvas_w = (target_width + pad * 2) // 2 * 2
        canvas_h = (target_h + pad * 2) // 2 * 2

        canvas = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        shadow = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        shadow_draw = ImageDraw.Draw(shadow)
        shadow_draw.rounded_rectangle(
            [(pad, pad + 10), (pad + target_width, pad + target_h + 10)],
            radius=radius,
            fill=(0, 0, 0, 225),
        )
        shadow = shadow.filter(ImageFilter.GaussianBlur(radius=20))
        canvas.alpha_composite(shadow)
        canvas.paste(rounded_card, (pad, pad), rounded_card)

        out_png_path.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(out_png_path, "PNG")
        return canvas_w, canvas_h


def polish_attachment_image(
    raw_img_path: Path,
    out_png_path: Path,
    max_width: int = 900,
    max_height: int = 1220,
    radius: int = 28,
) -> tuple[int, int]:
    """Chuẩn hóa ảnh đính kèm bài viết: giữ trọn nội dung không crop mất chữ, bo góc và đổ bóng."""
    with Image.open(raw_img_path) as im:
        im = im.convert("RGBA")
        orig_w, orig_h = im.size
        if orig_w <= 0 or orig_h <= 0:
            raise ValueError("Ảnh đính kèm bị rỗng.")

        scale = min(max_width / float(orig_w), max_height / float(orig_h), 2.0)
        target_w = max(240, int(round(orig_w * scale) // 2 * 2))
        target_h = max(180, int(round(orig_h * scale) // 2 * 2))

        im = im.resize((target_w, target_h), Image.Resampling.LANCZOS)

        mask = Image.new("L", (target_w, target_h), 0)
        mask_draw = ImageDraw.Draw(mask)
        mask_draw.rounded_rectangle([(0, 0), (target_w, target_h)], radius=radius, fill=255)

        rounded = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
        rounded.paste(im, (0, 0), mask)

        border_draw = ImageDraw.Draw(rounded)
        border_draw.rounded_rectangle(
            [(1, 1), (target_w - 2, target_h - 2)],
            radius=radius,
            outline=(255, 255, 255, 48),
            width=2,
        )

        pad = 22
        canvas_w = (target_w + pad * 2) // 2 * 2
        canvas_h = (target_h + pad * 2) // 2 * 2
        shadow = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        shadow_draw = ImageDraw.Draw(shadow)
        shadow_draw.rounded_rectangle(
            [(pad, pad + 6), (pad + target_w, pad + target_h + 6)],
            radius=radius,
            fill=(0, 0, 0, 185),
        )
        shadow = shadow.filter(ImageFilter.GaussianBlur(radius=16))
        shadow.paste(rounded, (pad, pad), rounded)

        out_png_path.parent.mkdir(parents=True, exist_ok=True)
        shadow.save(out_png_path, "PNG")
        return canvas_w, canvas_h


async def download_and_polish_image_url(
    image_url: str,
    out_png_path: Path,
) -> Optional[tuple[int, int]]:
    """Tải 1 ảnh từ URL (dùng cho image_url trong storyboard) và bo góc thành PNG sạch."""
    url = (image_url or "").strip()
    if not url:
        return None
    raw_tmp = out_png_path.with_suffix(".dl.bin")
    try:
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            )
        }
        async with httpx.AsyncClient(timeout=18.0, follow_redirects=True) as client:
            resp = await client.get(url, headers=headers)
            resp.raise_for_status()
            if len(resp.content) < 200:
                return None
            raw_tmp.write_bytes(resp.content)
        return await asyncio.to_thread(polish_attachment_image, raw_tmp, out_png_path)
    except Exception:
        return None
    finally:
        raw_tmp.unlink(missing_ok=True)


def _pick_avatar_colors(username: str, is_op: bool) -> tuple[str, str]:
    if is_op:
        return ("#2563EB", "#1D4ED8")
    h = int(hashlib.md5((username or "u").encode("utf-8")).hexdigest()[:6], 16)
    return _AVATAR_GRADIENTS[1 + (h % (len(_AVATAR_GRADIENTS) - 1))]


def _build_synthetic_card_html(
    username: str,
    display_name: str,
    text: str,
    likes_str: str = "",
    is_op: bool = True,
    badge_label: str = "",
) -> str:
    """Tạo HTML/CSS thẻ Threads Dark Mode sắc nét, phân cấp thị giác rõ ràng cho Storyboard & animation xếp hàng."""
    safe_user = html.escape((username or "threads_user").lstrip("@"))
    clean_disp = (display_name or "").strip()
    show_disp = clean_disp and clean_disp.lower() != safe_user.lower()
    safe_name = html.escape(clean_disp)
    safe_text = html.escape(text).replace("\n", "<br>")
    safe_likes = html.escape(likes_str.strip()) if likes_str and likes_str.strip() else ""
    initial = html.escape((safe_user[0] if safe_user else "S").upper())
    av_c1, av_c2 = _pick_avatar_colors(safe_user, is_op)

    op_badge_html = (
        '<span class="op-tag">Tác giả</span>'
        if is_op
        else ""
    )
    disp_html = f'<div class="display-name">{safe_name}</div>' if show_disp else ""
    likes_span = f"<span>{safe_likes}</span>" if safe_likes else ""

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    background: transparent;
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", Roboto, "Noto Sans", "DejaVu Sans", "Liberation Sans", "Noto Color Emoji", Arial, sans-serif;
    width: 450px;
    padding: 0;
    color: #F4F5F7;
  }}
  .card {{
    background: linear-gradient(180deg, #191920 0%, #131318 100%);
    padding: 22px 24px 18px 24px;
    width: 450px;
    color: #F8FAFC;
  }}
  .header {{
    display: flex;
    align-items: center;
    gap: 12px;
    margin-bottom: 13px;
  }}
  .avatar {{
    width: 42px;
    height: 42px;
    border-radius: 999px;
    background: linear-gradient(135deg, {av_c1}, {av_c2});
    display: flex;
    align-items: center;
    justify-content: center;
    font-weight: 700;
    font-size: 17px;
    color: #FFFFFF;
    border: 1.5px solid rgba(255,255,255,0.18);
    flex-shrink: 0;
  }}
  .meta {{
    display: flex;
    flex-direction: column;
    gap: 2px;
    flex: 1;
    min-width: 0;
  }}
  .user-row {{
    display: flex;
    align-items: center;
    gap: 7px;
    flex-wrap: nowrap;
  }}
  .username {{
    font-size: 15.5px;
    font-weight: 700;
    color: #FFFFFF;
    letter-spacing: -0.01em;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }}
  .op-tag {{
    font-size: 11px;
    font-weight: 600;
    padding: 2px 8px;
    border-radius: 999px;
    background: rgba(59, 130, 246, 0.20);
    color: #93C5FD;
    border: 1px solid rgba(59, 130, 246, 0.35);
    flex-shrink: 0;
  }}
  .display-name {{
    font-size: 12.5px;
    color: #9CA3AF;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }}
  .content {{
    font-size: 18px;
    font-weight: 500;
    line-height: 1.52;
    color: #FFFFFF;
    white-space: normal;
    word-break: break-word;
    margin-bottom: 15px;
  }}
  .actions {{
    display: flex;
    align-items: center;
    gap: 18px;
    color: #9CA3AF;
    font-size: 13px;
    padding-top: 2px;
  }}
  .action-item {{
    display: inline-flex;
    align-items: center;
    gap: 5px;
  }}
</style>
</head>
<body>
  <div class="card" id="threads-card">
    <div class="header">
      <div class="avatar">{initial}</div>
      <div class="meta">
        <div class="user-row">
          <span class="username">{safe_user}</span>
          {op_badge_html}
        </div>
        {disp_html}
      </div>
    </div>
    <div class="content">{safe_text}</div>
    <div class="actions">
      <div class="action-item">
        <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"/></svg>
        {likes_span}
      </div>
      <div class="action-item">
        <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z"/></svg>
      </div>
      <div class="action-item">
        <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><polyline points="17 1 21 5 17 9"/><path d="M3 11V9a4 4 0 0 1 4-4h14"/><polyline points="7 23 3 19 7 15"/><path d="M21 13v2a4 4 0 0 1-4 4H3"/></svg>
      </div>
      <div class="action-item">
        <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><line x1="22" y1="2" x2="11" y2="13"/><polygon points="22 2 15 22 11 13 2 9 22 2"/></svg>
      </div>
    </div>
  </div>
</body>
</html>"""


async def render_synthetic_threads_card(
    username: str,
    text: str,
    out_png_path: Path,
    display_name: str = "",
    likes_str: str = "",
    is_op: bool = True,
    badge_label: str = "",
    role: str = "main_post",
) -> tuple[int, int]:
    """Vẽ 1 thẻ Threads Dark Mode bằng Playwright HTML/CSS + Pillow."""
    res = await render_synthetic_threads_cards_batch(
        [
            {
                "username": username,
                "display_name": display_name,
                "text": text,
                "likes_str": likes_str,
                "is_op": is_op,
                "badge_label": badge_label,
                "role": role,
                "out_png_path": out_png_path,
            }
        ]
    )
    return res[0]


async def render_synthetic_threads_cards_batch(
    card_specs: list[dict[str, Any]],
) -> list[tuple[int, int]]:
    """Vẽ hàng loạt toàn bộ thẻ Storyboard trong ĐÚNG 1 phiên Playwright để siêu nhanh và đồng nhất."""
    if not card_specs:
        return []
    dims: list[tuple[int, int]] = []
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, args=_CHROMIUM_ARGS)
        try:
            page = await browser.new_page(
                viewport={"width": 470, "height": 1100},
                device_scale_factor=3,
                color_scheme="dark",
            )
            for spec in card_specs:
                out_png: Path = Path(spec["out_png_path"])
                raw_path = out_png.with_name(f"raw_{out_png.name}")
                html_doc = _build_synthetic_card_html(
                    username=str(spec.get("username") or "threads_user"),
                    display_name=str(spec.get("display_name") or ""),
                    text=str(spec.get("text") or ""),
                    likes_str=str(spec.get("likes_str") or ""),
                    is_op=bool(spec.get("is_op", False)),
                    badge_label=str(spec.get("badge_label") or ""),
                )
                await page.set_content(html_doc, wait_until="load")
                card_el = page.locator("#threads-card")
                await card_el.screenshot(path=str(raw_path))
                w, h = polish_card_image(raw_path, out_png, role=str(spec.get("role") or "comment"))
                raw_path.unlink(missing_ok=True)
                dims.append((w, h))
        finally:
            await browser.close()
    return dims


# JS thu hoạch DOM đang hiển thị tại từng nhịp cuộn (chống mất comment do virtual scroll & lấy thêm likes_str)
_HARVEST_VISIBLE_JS = """
() => {
    const seen = new Set();
    const chosenList = [];
    const times = Array.from(document.querySelectorAll('time'));

    let relatedTop = Infinity;
    const headings = Array.from(document.querySelectorAll('span, div, h2, h3'));
    for (const h of headings) {
        if (h.children.length > 0) continue;
        const ht = (h.innerText || '').trim();
        if (/^(bài viết liên quan|thêm bài viết|khám phá thêm|gợi ý cho bạn|related threads|more posts|suggested for you)$/i.test(ht)) {
            const r = h.getBoundingClientRect();
            if (r.height > 0) {
                relatedTop = Math.min(relatedTop, r.top + window.scrollY);
            }
        }
    }

    for (const timeEl of times) {
        let chosen = timeEl.closest('div[data-pressable-container="true"]');
        if (chosen) {
            const r = chosen.getBoundingClientRect();
            if (!chosen.querySelector('a[href^="/@"]') || r.width < 280 || r.height < 50 || r.height > 1800) {
                chosen = null;
            }
        }
        if (!chosen) {
            let node = timeEl.parentElement;
            for (let step = 0; step < 12 && node; step++) {
                const rect = node.getBoundingClientRect();
                const hasAuthorLink = node.querySelector('a[href^="/@"]');
                const isPressable = node.getAttribute('data-pressable-container') === 'true';
                if (hasAuthorLink && rect.width >= 280 && rect.height >= 60 && rect.height <= 1600) {
                    chosen = node;
                    if (isPressable) break;
                }
                node = node.parentElement;
            }
        }

        if (!chosen || seen.has(chosen)) continue;
        seen.add(chosen);
        if (chosen.querySelectorAll('time').length > 2) continue;

        const cRect = chosen.getBoundingClientRect();
        const absTop = cRect.top + window.scrollY;
        if (absTop >= relatedTop) continue;

        chosenList.push({ chosen, timeEl, absTop });
    }

    // Tìm container danh sách bình luận cấp 1 (chứa các cụm bình luận độc lập)
    let repliesRoot = null;
    if (chosenList.length >= 3) {
        let cur = chosenList[1].chosen.parentElement;
        while (cur) {
            const contained = chosenList.slice(1).filter(item => cur.contains(item.chosen)).length;
            const childGroupsWithTime = Array.from(cur.children).filter(ch => ch.querySelector('time')).length;
            if (contained >= Math.min(3, chosenList.length - 1) && childGroupsWithTime >= 2) {
                repliesRoot = cur;
                break;
            }
            cur = cur.parentElement;
        }
    }

    const pickBestSrc = (img) => {
        const srcset = img.getAttribute('srcset') || '';
        if (srcset) {
            let bestUrl = '';
            let bestW = 0;
            for (const part of srcset.split(',')) {
                const tokens = part.trim().split(/\\s+/);
                if (!tokens[0]) continue;
                const w = tokens[1] ? parseInt(tokens[1].replace(/\\D/g, ''), 10) || 0 : 0;
                if (w >= bestW) {
                    bestW = w;
                    bestUrl = tokens[0];
                }
            }
            if (bestUrl) return bestUrl;
        }
        return img.currentSrc || img.getAttribute('src') || '';
    };

    const extractLikes = (container) => {
        // Tìm nút Thích / Like bằng aria-label hoặc svg rồi đọc số cạnh nó
        const svgs = Array.from(container.querySelectorAll('svg'));
        for (const svg of svgs) {
            const lbl = (svg.getAttribute('aria-label') || '').toLowerCase();
            if (/^(like|thích|unlike|bỏ thích)$/i.test(lbl)) {
                const btn = svg.closest('div[role="button"], button') || svg.parentElement;
                if (btn) {
                    const t = (btn.innerText || '').trim();
                    if (/^\\d/.test(t)) return t.split(/\\s+/)[0];
                }
            }
        }
        // Fallback: số đầu tiên trong cụm action cuối thẻ
        const spans = Array.from(container.querySelectorAll('span'));
        for (const sp of spans) {
            if (sp.children.length > 0) continue;
            const txt = (sp.innerText || '').trim();
            if (/^\\d+(?:[.,]\\d+)?\\s*(?:[KkMmNn]|triệu|nghìn)?$/.test(txt)) {
                if (sp.closest('div[role="button"], button')) return txt;
            }
        }
        return '';
    };

    let enteredRepliesRoot = false;
    const results = [];
    for (let cIdx = 0; cIdx < chosenList.length; cIdx++) {
        const { chosen, timeEl, absTop } = chosenList[cIdx];
        let topGroupIdx = -1;
        let posInGroup = 0;
        let isOutsideReplies = false;

        if (repliesRoot) {
            if (repliesRoot.contains(chosen)) {
                enteredRepliesRoot = true;
                const rootChildren = Array.from(repliesRoot.children);
                const topChild = rootChildren.find(ch => ch.contains(chosen));
                if (topChild) {
                    topGroupIdx = rootChildren.indexOf(topChild);
                    const blocksInTopChild = chosenList
                        .map(item => item.chosen)
                        .filter(el => topChild.contains(el));
                    const idxInGroup = blocksInTopChild.indexOf(chosen);
                    posInGroup = idxInGroup >= 0 ? idxInGroup : 0;
                }
            } else if (enteredRepliesRoot) {
                isOutsideReplies = true;
            }
        }

        // Đường kẻ dọc nối avatar xuống sub-reply thực sự
        const lineEls = Array.from(chosen.querySelectorAll('div')).filter(d => {
            const r = d.getBoundingClientRect();
            return r.width >= 1 && r.width <= 4 && r.height >= 20;
        });
        for (const le of lineEls) {
            le.setAttribute('data-su-threadline', '1');
        }
        const hasVerticalLine = lineEls.length > 0;
        const prev = results.length > 0 ? results[results.length - 1] : null;
        const sameGroupAsPrev = Boolean(prev && prev.topGroupIdx !== -1 && topGroupIdx === prev.topGroupIdx);
        const isChainedFromPrev = Boolean(prev && prev.hasVerticalLine && sameGroupAsPrev);
        // CHỈ đánh dấu sub-reply khi thật sự nằm trong cùng 1 nhánh nhóm reply (KHÔNG dùng distToPrevLCA gây mất comment cấp 1!)
        const isNestedSubReply = Boolean(posInGroup > 0 || isChainedFromPrev || sameGroupAsPrev);

        const authorAnchor = chosen.querySelector('a[href^="/@"]');
        let username = '';
        let displayName = '';
        if (authorAnchor) {
            const href = authorAnchor.getAttribute('href') || '';
            const m = href.match(/^\\/@([^/?#]+)/);
            if (m) username = m[1].toLowerCase();
            displayName = (authorAnchor.innerText || '').trim();
        }

        const postAnchor = timeEl.closest('a[href*="/post/"]');
        const permalink = postAnchor ? (postAnchor.getAttribute('href') || '') : '';

        const textNodes = Array.from(chosen.querySelectorAll('div[dir="auto"], span[dir="auto"]'));
        const lines = [];
        for (const tn of textNodes) {
            if (tn.closest('a[href^="/@"]')) continue;
            if (tn.querySelector('time')) continue;
            const txt = (tn.innerText || '').trim();
            if (!txt) continue;
            if (txt === username || txt === '@' + username) continue;
            if (/^\\d+[hmsd]|^\\d+\\s*(giờ|phút|ngày|tuần)/i.test(txt)) continue;
            if (/^[\\d.,]+\\s*[KkMmNn]?$/.test(txt)) continue;
            if (/^(tác giả|author|·\\s*tác giả|·\\s*author)$/i.test(txt)) continue;
            if (!lines.some(existing => existing.includes(txt) || txt.includes(existing))) {
                lines.push(txt);
            }
        }

        const imageUrls = [];
        const seenImg = new Set();
        const imgs = Array.from(chosen.querySelectorAll('img'));
        for (const img of imgs) {
            if (img.closest('a[href^="/@"]') && !img.closest('a[href*="/post/"]')) continue;
            const alt = (img.getAttribute('alt') || '').toLowerCase();
            if (/profile picture|ảnh đại diện|avatar/i.test(alt)) continue;
            const rect = img.getBoundingClientRect();
            if ((img.naturalWidth > 0 && img.naturalWidth < 120) && rect.width < 100) continue;
            if (rect.width > 0 && rect.width < 80 && rect.height > 0 && rect.height < 80) continue;
            const bestUrl = pickBestSrc(img);
            if (!bestUrl || bestUrl.startsWith('data:')) continue;
            if (!seenImg.has(bestUrl)) {
                seenImg.add(bestUrl);
                imageUrls.push(bestUrl);
            }
        }

        const likesStr = extractLikes(chosen);
        results.push({
            absTop,
            username,
            displayName: displayName || username,
            permalink,
            text: lines.join('\\n').trim(),
            likesStr,
            imageUrls: imageUrls.slice(0, 6),
            topGroupIdx,
            posInGroup,
            isOutsideReplies,
            hasVerticalLine,
            isChainedFromPrev,
            isNestedSubReply,
        });
    }
    return results;
}
"""


async def scrape_threads_post(
    url: str,
    job_dir: Path,
    max_comments: int = 40,
    reserve_extra: int = 0,
    exclude_keys: Optional[set[str]] = None,
    scroll_rounds: int = 22,
    target_usernames: Any = None,
    skip_author_chain: bool = False,
    capture_screenshots: bool = True,
) -> tuple[str, list[ScrapedCardRaw]]:
    """
    Cào bài gốc, chuỗi bài nối chủ tus (bỏ nếu skip_author_chain=True) và pool bình luận cấp 1 sâu & raw.
    - Thu hoạch DOM tăng dần qua từng nhịp cuộn để KHÔNG bị mất comment do virtual scroll.
    - Không lọc qua AI nào ở giữa; trả đầy đủ likes_str, likes_count, display_name, image_urls cho Muse chọn.
    - Khi capture_screenshots=False (mode='scrape'): bỏ bước chụp PNG từng comment để cào 30-80 comment siêu nhanh & không rớt thẻ.
    """
    norm_url, url_author, url_shortcode = normalize_threads_url(url)
    job_dir.mkdir(parents=True, exist_ok=True)
    excluded = set(exclude_keys or set())
    parsed_targets = parse_comment_usernames(target_usernames)

    # Nếu max_comments <= 0 -> cào không giới hạn tới khi hết trang
    unlimited = max_comments <= 0
    comment_cap = 999 if unlimited else (max_comments + max(0, reserve_extra))
    effective_scroll_rounds = max(scroll_rounds, 24 if (unlimited or comment_cap >= 25 or parsed_targets) else 14)

    context_kwargs: dict = {
        "viewport": {"width": 430, "height": 932},
        "device_scale_factor": 2 if not capture_screenshots else 3,
        "color_scheme": "dark",
        "locale": "vi-VN",
        "user_agent": (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
        ),
    }
    if THREADS_STATE_FILE.exists():
        context_kwargs["storage_state"] = str(THREADS_STATE_FILE)

    harvested_by_key: dict[str, dict[str, Any]] = {}
    harvest_order: list[str] = []

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, args=_CHROMIUM_ARGS)
        try:
            context = await browser.new_context(**context_kwargs)
            page = await context.new_page()

            await page.goto(norm_url, wait_until="domcontentloaded", timeout=35000)
            try:
                await page.wait_for_selector("time, div[data-pressable-container='true']", timeout=18000)
            except Exception:
                pass
            await page.wait_for_timeout(1800)

            try:
                _, redir_author, redir_shortcode = normalize_threads_url(page.url)
                url_author = url_author or redir_author
                url_shortcode = url_shortcode or redir_shortcode
            except Exception:
                pass

            # Ẩn popup đăng nhập / header dính ngay từ đầu để không che tầm nhìn khi cuộn
            await page.add_style_tag(
                content="""
                html, body { background-color: #101010 !important; color-scheme: dark !important; }
                header, nav, footer, div[role="dialog"], div[data-nosnippet],
                a[href*="/login"], div[style*="position: fixed"], div[style*="position: sticky"] {
                    display: none !important; visibility: hidden !important; opacity: 0 !important; pointer-events: none !important;
                }
                """
            )

            async def _expand_more_buttons() -> None:
                await page.evaluate(
                    """() => {
                        const btns = Array.from(document.querySelectorAll('div[role="button"], span[role="button"]'));
                        for (const b of btns) {
                            const t = (b.innerText || '').trim().toLowerCase();
                            if (t === 'xem thêm' || t === 'more' || t === 'see more') {
                                try { b.click(); } catch (e) {}
                            }
                        }
                    }"""
                )

            async def _harvest_step() -> int:
                await _expand_more_buttons()
                batch = await page.evaluate(_HARVEST_VISIBLE_JS)
                added = 0
                for blk in batch:
                    img_urls = blk.get("imageUrls") or []
                    if not blk.get("username") or (not blk.get("text") and not img_urls):
                        continue
                    if not blk.get("text") and img_urls:
                        blk["text"] = "Xem ảnh đính kèm"
                    k = comment_identity_key(blk["username"], blk.get("permalink", ""), blk["text"])
                    if k not in harvested_by_key:
                        harvested_by_key[k] = blk
                        harvest_order.append(k)
                        added += 1
                    else:
                        # Giữ bản đầy đủ text/likes/images hơn nếu đã mở rộng "Xem thêm"
                        old = harvested_by_key[k]
                        if len(blk.get("text", "")) > len(old.get("text", "")):
                            old["text"] = blk["text"]
                        if blk.get("likesStr") and not old.get("likesStr"):
                            old["likesStr"] = blk["likesStr"]
                        if len(img_urls) > len(old.get("imageUrls") or []):
                            old["imageUrls"] = img_urls
                return added

            # Thu hoạch vòng 0 (bài chính + chuỗi OP + bình luận đầu tiên)
            await _harvest_step()

            stale_rounds = 0
            last_scroll_h = 0
            for _ in range(effective_scroll_rounds):
                await page.evaluate("window.scrollBy(0, 920)")
                await page.wait_for_timeout(720)
                newly_added = await _harvest_step()
                cur_scroll_h = await page.evaluate("document.body.scrollHeight")

                if newly_added == 0 and cur_scroll_h <= last_scroll_h + 20:
                    stale_rounds += 1
                    if stale_rounds >= 3:
                        break
                else:
                    stale_rounds = 0
                last_scroll_h = cur_scroll_h

                # Nếu đã đủ lớn so với giới hạn yêu cầu (và không đang tìm target username sâu) thì dừng sớm
                if not unlimited and not parsed_targets and len(harvest_order) >= comment_cap + 12:
                    break

            valid_blocks = [harvested_by_key[k] for k in harvest_order]

            # Nếu không tìm thấy block nào trong DOM (Login Wall), dùng dự phòng meta og:description
            if not valid_blocks:
                og_desc = await page.evaluate(
                    """() => {
                        const m = document.querySelector('meta[property="og:description"]')
                               || document.querySelector('meta[name="description"]');
                        return m ? (m.getAttribute('content') || '') : '';
                    }"""
                )
                if og_desc.strip():
                    valid_blocks.append(
                        {
                            "username": url_author or "threads_author",
                            "displayName": url_author or "threads_author",
                            "permalink": norm_url,
                            "text": og_desc.strip(),
                            "likesStr": "",
                            "imageUrls": [],
                            "isOutsideReplies": False,
                            "isNestedSubReply": False,
                            "posInGroup": 0,
                            "isChainedFromPrev": False,
                        }
                    )
        finally:
            await browser.close()

    if not valid_blocks:
        raise RuntimeError(
            "Không cào được nội dung bài viết từ link Threads này (có thể bài riêng tư hoặc cần đăng nhập lại Threads)."
        )

    # Xác định bài chính (main_post), chuỗi bài nối của tác giả (author_chain) và bình luận cấp 1 (comment)
    main_idx = 0
    if url_shortcode:
        for i, b in enumerate(valid_blocks):
            if url_shortcode in (b.get("permalink") or ""):
                main_idx = i
                break
    elif url_author:
        for i, b in enumerate(valid_blocks):
            if b["username"] == url_author:
                main_idx = i
                break

    op_username = valid_blocks[main_idx]["username"]
    selected_plan: list[tuple[int, str]] = [(main_idx, "main_post")]

    cursor_raw = main_idx + 1
    while cursor_raw < len(valid_blocks) and valid_blocks[cursor_raw]["username"] == op_username:
        if not skip_author_chain:
            selected_plan.append((cursor_raw, "author_chain"))
        cursor_raw += 1

    seen_texts = {valid_blocks[idx]["text"].strip() for idx, _ in selected_plan}
    candidate_comments: list[dict[str, Any]] = []

    for raw_i in range(cursor_raw, len(valid_blocks)):
        blk = valid_blocks[raw_i]
        if blk.get("isOutsideReplies"):
            continue
        if blk.get("isNestedSubReply"):
            continue
        txt = (blk.get("text") or "").strip()
        if not txt and not blk.get("imageUrls"):
            continue
        key = comment_identity_key(blk["username"], blk.get("permalink", ""), txt)
        if key in excluded:
            continue
        if txt in seen_texts and not blk.get("imageUrls"):
            continue
        seen_texts.add(txt)
        excluded.add(key)
        candidate_comments.append(
            {
                "raw_i": raw_i,
                "username": blk["username"],
                "text": txt,
                "likes_count": parse_engagement_count(blk.get("likesStr", "")),
            }
        )

    if parsed_targets:
        matched_cands, _ = select_comments_by_usernames(candidate_comments, parsed_targets)
        picked_raw_indices = set()
        for cand in matched_cands:
            selected_plan.append((cand["raw_i"], "comment"))
            picked_raw_indices.add(cand["raw_i"])
        if not capture_screenshots:
            # Ở chế độ raw scrape vẫn trả thêm các comment khác phía sau
            for cand in candidate_comments:
                if cand["raw_i"] not in picked_raw_indices:
                    selected_plan.append((cand["raw_i"], "comment"))
        else:
            extra_added = 0
            extra_limit = max(3, max_comments if max_comments > 0 else 6)
            for cand in candidate_comments:
                if cand["raw_i"] in picked_raw_indices:
                    continue
                if extra_added >= extra_limit:
                    break
                selected_plan.append((cand["raw_i"], "comment"))
                extra_added += 1
    else:
        for cand in candidate_comments[:comment_cap]:
            selected_plan.append((cand["raw_i"], "comment"))

    # Vẽ ảnh thẻ Dark Mode đồng nhất & tải ảnh đính kèm nếu capture_screenshots=True
    cards: list[ScrapedCardRaw] = []
    batch_specs: list[dict[str, Any]] = []
    plan_items: list[tuple[dict[str, Any], str, Optional[Path]]] = []

    for out_idx, (raw_i, role) in enumerate(selected_plan):
        blk = valid_blocks[raw_i]
        uid = uuid.uuid4().hex[:6]
        clean_png = (job_dir / f"card_{out_idx:02d}_{uid}.png") if capture_screenshots else None
        plan_items.append((blk, role, clean_png))
        if capture_screenshots and clean_png is not None:
            batch_specs.append(
                {
                    "username": blk["username"],
                    "display_name": blk.get("displayName") or blk["username"],
                    "text": blk["text"],
                    "likes_str": blk.get("likesStr") or "",
                    "is_op": role in {"main_post", "author_chain"},
                    "role": role,
                    "out_png_path": clean_png,
                }
            )

    rendered_dims: list[tuple[int, int]] = []
    if capture_screenshots and batch_specs:
        rendered_dims = await render_synthetic_threads_cards_batch(batch_specs)

    for idx, (blk, role, clean_png) in enumerate(plan_items):
        w, h = rendered_dims[idx] if (idx < len(rendered_dims)) else (940, 360)
        likes_str = blk.get("likesStr") or ""
        likes_count = parse_engagement_count(likes_str)
        img_urls = list(blk.get("imageUrls") or [])

        attached_list: list[dict] = []
        if capture_screenshots and img_urls:
            uid = uuid.uuid4().hex[:6]
            for j, img_u in enumerate(img_urls):
                clean_att = job_dir / f"card_{idx:02d}_att_{j:02d}_{uid}.png"
                att_dim = await download_and_polish_image_url(img_u, clean_att)
                if att_dim:
                    attached_list.append(
                        {
                            "image_id": f"att_{idx:02d}_{j:02d}_{uid}",
                            "image_path": clean_att,
                            "width": att_dim[0],
                            "height": att_dim[1],
                        }
                    )

        cards.append(
            ScrapedCardRaw(
                card_id=f"card_{uuid.uuid4().hex[:6]}",
                role=role,
                username=blk["username"],
                display_name=blk.get("displayName") or blk["username"],
                text=blk["text"],
                likes_str=likes_str,
                likes_count=likes_count,
                permalink=blk.get("permalink", ""),
                image_path=clean_png,
                image_width=w,
                image_height=h,
                image_urls=img_urls,
                attached_images=attached_list,
            )
        )

    return op_username, cards


async def create_demo_thread_cards(job_dir: Path) -> tuple[str, list[ScrapedCardRaw]]:
    """Tạo bộ kịch bản mẫu tiếng Việt (Bài chính + Bài nối + 3 Top Comments) bằng thẻ Dark Mode."""
    job_dir.mkdir(parents=True, exist_ok=True)
    demo_items = [
        (
            "main_post",
            "minh.dev.saigon",
            "Minh Sài Gòn",
            "Mới đi phỏng vấn về mà tới giờ vẫn chưa hoàn hồn mọi người ơi. HR hỏi mình: 'Em có chấp nhận làm việc OT không lương để cống hiến cho văn hoá gia đình của công ty không?'",
            "4,8K",
            4800,
        ),
        (
            "author_chain",
            "minh.dev.saigon",
            "Minh Sài Gòn",
            "Xong mình hỏi lại nhẹ nhàng: 'Dạ nếu là gia đình thì tháng này cho em mượn tạm sổ đỏ công ty đi cắm ngân hàng trả tiền trọ được không ạ?' Cả phòng im phăng phắc luôn.",
            "2,1K",
            2100,
        ),
        (
            "comment",
            "linh_hong_bien",
            "Linh Hóng Biến",
            "Quay xe khét lẹt vậy khứa, HR chắc đang load lại nhân sinh quan luôn chứ đùa đâu.",
            "965",
            965,
        ),
        (
            "comment",
            "tuan_anh_98",
            "Tuấn Anh",
            "Gặp công ty nào hay nói văn hoá gia đình là chạy lẹ đi bạn ơi, gia đình gì mà tới kỳ thưởng Tết lại kêu em là người ngoài.",
            "1,4K",
            1400,
        ),
        (
            "comment",
            "bich_ngoc_hr",
            "Bích Ngọc",
            "Tui làm HR 5 năm mà nghe câu hỏi đó còn thấy quê dùm luôn á trời, 10 điểm phản xạ nha chủ tus!",
            "742",
            742,
        ),
    ]

    specs = []
    out_paths: list[Path] = []
    for idx, (role, user, dname, txt, likes, _) in enumerate(demo_items):
        out_png = job_dir / f"demo_card_{idx:02d}.png"
        out_paths.append(out_png)
        specs.append(
            {
                "username": user,
                "display_name": dname,
                "text": txt,
                "likes_str": likes,
                "is_op": role in {"main_post", "author_chain"},
                "role": role,
                "out_png_path": out_png,
            }
        )

    dims = await render_synthetic_threads_cards_batch(specs)
    cards: list[ScrapedCardRaw] = []
    for idx, (role, user, dname, txt, likes, likes_num) in enumerate(demo_items):
        w, h = dims[idx]
        cards.append(
            ScrapedCardRaw(
                card_id=f"card_{idx:02d}",
                role=role,
                username=user,
                display_name=dname,
                text=txt,
                likes_str=likes,
                likes_count=likes_num,
                permalink="",
                image_path=out_paths[idx],
                image_width=w,
                image_height=h,
                attached_images=[],
            )
        )
    return "minh.dev.saigon", cards


async def launch_threads_login_browser() -> dict[str, str]:
    """Mở cửa sổ trình duyệt chuẩn (no_viewport=True) để người dùng đăng nhập Threads và lưu session cookie local."""
    AUTH_DIR.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as pw:
        try:
            browser = await pw.chromium.launch(
                channel="chrome",
                headless=False,
                args=["--window-size=1024,820"],
            )
        except Exception:
            browser = await pw.chromium.launch(headless=False, args=["--window-size=1024,820"])
        try:
            context = await browser.new_context(
                no_viewport=True,
                locale="vi-VN",
            )
            page = await context.new_page()
            await page.goto("https://www.threads.com/login", wait_until="domcontentloaded")

            logged_in = False
            for _ in range(90):
                await page.wait_for_timeout(2000)
                if page.is_closed():
                    break
                cookies = await context.cookies()
                has_session = any(
                    c.get("name") in {"sessionid", "ds_user_id"} and c.get("value")
                    for c in cookies
                )
                if has_session:
                    await page.wait_for_timeout(1500)
                    logged_in = True
                    break
            await context.storage_state(path=str(THREADS_STATE_FILE))
            return {
                "status": "saved" if logged_in else "saved_partial",
                "message": (
                    "Đã lưu phiên đăng nhập Threads thành công!"
                    if logged_in
                    else "Đã lưu trạng thái trình duyệt (nếu chưa thấy cookie đăng nhập, hãy thử mở lại)."
                ),
            }
        finally:
            await browser.close()
