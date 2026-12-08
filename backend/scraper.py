"""Bộ cào Meta Threads Dark Mode và dựng ảnh thẻ bài viết bằng Playwright + Pillow."""

from __future__ import annotations

import asyncio
import html
import json
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse, urlunparse

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from playwright.async_api import async_playwright

from .config import AUTH_DIR, JOBS_DIR, THREADS_STATE_FILE


@dataclass
class ScrapedCardRaw:
    """Dữ liệu thô của 1 thẻ bài viết hoặc bình luận vừa cào được."""

    card_id: str
    role: str  # main_post | author_chain | comment
    username: str
    display_name: str
    text: str
    likes_str: str
    permalink: str
    image_path: Path
    image_width: int
    image_height: int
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


def parse_comment_usernames(raw: Any) -> list[tuple[str, str]]:
    """
    Chuẩn hóa danh sách username comment do Muse AI truyền vào, giữ nguyên đúng thứ tự.
    Hỗ trợ:
    - Chuỗi phân cách bằng dấu phẩy, chấm phẩy, gạch đứng hoặc xuống dòng (hoặc dấu cách nếu không có ':')
    - Chuỗi JSON hoặc list gồm string / dict {"username": "@abc", "text": "..."}
    - Cú pháp "@username:từ khóa" để chọn đúng bình luận khi 1 tài khoản comment nhiều câu
    - Link Threads dạng https://www.threads.com/@username/...
    """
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
    """
    Lọc và sắp xếp comment_cards theo ĐÚNG thứ tự username trong raw_usernames.
    Trả về (danh_sach_the_khop_theo_thu_tu, danh_sach_username_khong_tim_thay).
    """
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

        # 1. Khớp chính xác username + từ khóa gợi ý (nếu có)
        if text_hint:
            for idx, c_user, c_text in indexed_cards:
                if idx not in used_indices and c_user == target_user and text_hint in c_text:
                    chosen_idx = idx
                    break

        # 2. Khớp chính xác username
        if chosen_idx is None:
            for idx, c_user, _ in indexed_cards:
                if idx not in used_indices and c_user == target_user:
                    chosen_idx = idx
                    break

        # 3. Khớp gần đúng một phần username (nếu username >= 3 ký tự)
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
    """Nạp font hỗ trợ tiếng Việt có sẵn trên macOS và Linux CI để vẽ chữ/nhãn."""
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
    """Tạo khóa nhận diện duy nhất cho một thẻ/comment để lọc trùng hoặc loại bỏ thẻ đã xóa."""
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
    radius: int = 26,
    role: str = "comment",
) -> tuple[int, int]:
    """Hậu kỳ ảnh chụp thẻ Threads Dark Mode nguyên bản: bỏ hoàn toàn khung viền màu & nhãn chữ, chỉ giữ bo góc & đổ bóng mềm."""
    if target_width is None:
        target_width = 948 if role == "main_post" else 900
    target_width = target_width // 2 * 2

    with Image.open(raw_png_path) as im:
        im = im.convert("RGBA")
        orig_w, orig_h = im.size
        if orig_w <= 0 or orig_h <= 0:
            raise ValueError("Ảnh thẻ chụp được bị rỗng.")

        ratio = target_width / float(orig_w)
        target_h = max(120, int(round(orig_h * ratio) // 2 * 2))
        if target_h > 1080:
            im = im.resize((target_width, target_h), Image.Resampling.LANCZOS)
            im = im.crop((0, 0, target_width, 1080))
            target_h = 1080
        else:
            im = im.resize((target_width, target_h), Image.Resampling.LANCZOS)

        # Tạo mặt nạ bo góc mềm, không vẽ bất kỳ khung viền màu hay nhãn chữ nào đè lên bài viết
        mask = Image.new("L", (target_width, target_h), 0)
        mask_draw = ImageDraw.Draw(mask)
        mask_draw.rounded_rectangle([(0, 0), (target_width, target_h)], radius=radius, fill=255)

        rounded_card = Image.new("RGBA", (target_width, target_h), (0, 0, 0, 0))
        rounded_card.paste(im, (0, 0), mask)

        pad = 24
        canvas_w = (target_width + pad * 2) // 2 * 2
        canvas_h = (target_h + pad * 2) // 2 * 2

        canvas = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))

        # Bóng đổ mềm giúp thẻ Threads nổi tự nhiên trên nền video đã phủ tối
        shadow = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        shadow_draw = ImageDraw.Draw(shadow)
        shadow_draw.rounded_rectangle(
            [(pad, pad + 8), (pad + target_width, pad + target_h + 8)],
            radius=radius,
            fill=(0, 0, 0, 215),
        )
        shadow = shadow.filter(ImageFilter.GaussianBlur(radius=18))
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
    """Chuẩn hóa ảnh đính kèm bài viết: giữ trọn nội dung (không crop mất chữ), bo góc, viền mảnh và đổ bóng."""
    with Image.open(raw_img_path) as im:
        im = im.convert("RGBA")
        orig_w, orig_h = im.size
        if orig_w <= 0 or orig_h <= 0:
            raise ValueError("Ảnh đính kèm bị rỗng.")

        scale = min(max_width / float(orig_w), max_height / float(orig_h))
        # Phóng nhẹ nếu ảnh gốc hơi nhỏ nhưng không phóng quá 2x để tránh vỡ hạt
        scale = min(scale, 2.0)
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
            fill=(0, 0, 0, 175),
        )
        shadow = shadow.filter(ImageFilter.GaussianBlur(radius=14))
        shadow.paste(rounded, (pad, pad), rounded)

        out_png_path.parent.mkdir(parents=True, exist_ok=True)
        shadow.save(out_png_path, "PNG")
        return canvas_w, canvas_h


def _build_synthetic_card_html(
    username: str,
    display_name: str,
    text: str,
    likes_str: str = "1,2K",
    is_op: bool = True,
    badge_label: str = "",
) -> str:
    """Tạo HTML/CSS mô phỏng thẻ Threads Dark Mode (#101010) sắc nét."""
    safe_user = html.escape(username.lstrip("@") or "threads_user")
    safe_name = html.escape(display_name or safe_user)
    safe_text = html.escape(text).replace("\n", "<br>")
    safe_likes = html.escape(likes_str or ("1,8K" if is_op else "342"))
    initial = html.escape((safe_user[0] if safe_user else "S").upper())
    avatar_bg = "#2563EB" if is_op else "#EC4899"
    role_pill = ""

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    background: transparent;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Noto Sans", "DejaVu Sans", "Liberation Sans", "Noto Color Emoji", Arial, sans-serif;
    width: 440px;
    padding: 0;
    color: #F3F5F7;
  }}
  .card {{
    background: #141419;
    padding: 22px 24px 20px 24px;
    width: 440px;
    color: #F8FAFC;
  }}
  .header {{
    display: flex;
    align-items: center;
    gap: 12px;
    margin-bottom: 12px;
  }}
  .avatar {{
    width: 40px;
    height: 40px;
    border-radius: 999px;
    background: linear-gradient(135deg, {avatar_bg}, #18181B);
    display: flex;
    align-items: center;
    justify-content: center;
    font-weight: 700;
    font-size: 17px;
    color: #FFFFFF;
    border: 1px solid rgba(255,255,255,0.14);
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
    gap: 6px;
  }}
  .username {{
    font-size: 15px;
    font-weight: 700;
    color: #F5F5F5;
    letter-spacing: -0.01em;
  }}
  .verified {{
    width: 15px;
    height: 15px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
  }}
  .time {{
    font-size: 13px;
    color: #777777;
  }}
  .role-badge {{
    font-size: 11px;
    font-weight: 600;
    padding: 2px 8px;
    border-radius: 999px;
    background: rgba(255,255,255,0.08);
    color: #A1A1AA;
  }}
  .content {{
    font-size: 17.5px;
    font-weight: 500;
    line-height: 1.52;
    color: #FFFFFF;
    white-space: normal;
    word-break: break-word;
    margin-bottom: 16px;
  }}
  .actions {{
    display: flex;
    align-items: center;
    gap: 18px;
    color: #A1A1AA;
    font-size: 13px;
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
          {f'<span class="verified"><svg viewBox="0 0 24 24" width="15" height="15" fill="#0095F6"><path d="M12 2l2.4 2.1 3.1-.3.8 3 2.8 1.5-.9 3 1.4 2.8-2.2 2.2.3 3.1-3 .8-1.5 2.8-3-.9-2.8 1.4-2.2-2.2-3.1.3-.8-3-2.8-1.5.9-3-1.4-2.8 2.2-2.2-.3-3.1 3-.8 1.5-2.8 3 .9L12 2zm-1.1 13.7l5.3-5.3-1.4-1.4-3.9 3.9-1.8-1.8-1.4 1.4 3.2 3.2z"/></svg></span>' if is_op else ''}
          <span class="time">2 giờ</span>
          {role_pill}
        </div>
        <div class="time">{safe_name}</div>
      </div>
    </div>
    <div class="content">{safe_text}</div>
    <div class="actions">
      <div class="action-item">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"/></svg>
        <span>{safe_likes}</span>
      </div>
      <div class="action-item">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z"/></svg>
        <span>86</span>
      </div>
      <div class="action-item">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><polyline points="17 1 21 5 17 9"/><path d="M3 11V9a4 4 0 0 1 4-4h14"/><polyline points="7 23 3 19 7 15"/><path d="M21 13v2a4 4 0 0 1-4 4H3"/></svg>
        <span>24</span>
      </div>
      <div class="action-item">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><line x1="22" y1="2" x2="11" y2="13"/><polygon points="22 2 15 22 11 13 2 9 22 2"/></svg>
      </div>
    </div>
  </div>
</body>
</html>"""


_CHROMIUM_ARGS = ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"]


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
    """Vẽ lại thẻ bài viết Threads Dark Mode bằng Playwright HTML/CSS khi sửa chữ hoặc tạo demo."""
    raw_path = out_png_path.with_name(f"raw_{out_png_path.name}")
    html_doc = _build_synthetic_card_html(
        username=username,
        display_name=display_name or username,
        text=text,
        likes_str=likes_str,
        is_op=is_op,
        badge_label=badge_label,
    )
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True, args=_CHROMIUM_ARGS)
        try:
            page = await browser.new_page(
                viewport={"width": 460, "height": 900},
                device_scale_factor=3,
                color_scheme="dark",
            )
            await page.set_content(html_doc, wait_until="load")
            card_el = page.locator("#threads-card")
            await card_el.screenshot(path=str(raw_path))
        finally:
            await browser.close()

    w, h = polish_card_image(raw_path, out_png_path, role=role)
    raw_path.unlink(missing_ok=True)
    return w, h


async def scrape_threads_post(
    url: str,
    job_dir: Path,
    max_comments: int = 6,
    reserve_extra: int = 8,
    exclude_keys: Optional[set[str]] = None,
    scroll_rounds: int = 5,
    target_usernames: Any = None,
) -> tuple[str, list[ScrapedCardRaw]]:
    """Cào bài gốc, chuỗi bài nối liên tiếp của tác giả và CHỈ bình luận cấp 1 (kèm kho dự phòng hoặc theo username chỉ định)."""
    norm_url, url_author, url_shortcode = normalize_threads_url(url)
    job_dir.mkdir(parents=True, exist_ok=True)
    excluded = set(exclude_keys or set())
    parsed_targets = parse_comment_usernames(target_usernames)
    effective_scroll_rounds = max(scroll_rounds, 9) if parsed_targets else scroll_rounds

    context_kwargs: dict = {
        "viewport": {"width": 430, "height": 932},
        "device_scale_factor": 3,
        "color_scheme": "dark",
        "locale": "vi-VN",
        "user_agent": (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"
        ),
    }
    if THREADS_STATE_FILE.exists():
        context_kwargs["storage_state"] = str(THREADS_STATE_FILE)

    extracted_blocks: list[dict] = []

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
            await page.wait_for_timeout(2000)

            # Cập nhật author/shortcode từ URL sau redirect (hỗ trợ link threads.com/share/...)
            try:
                _, redir_author, redir_shortcode = normalize_threads_url(page.url)
                url_author = url_author or redir_author
                url_shortcode = url_shortcode or redir_shortcode
            except Exception:
                pass

            # Cuộn nhiều nhịp để nạp đủ bình luận cấp 1 và kho dự phòng phía dưới
            for _ in range(max(3, effective_scroll_rounds)):
                await page.mouse.wheel(0, 1050)
                await page.wait_for_timeout(950)
            await page.evaluate("window.scrollTo(0, 0)")
            await page.wait_for_timeout(700)

            # Tiêm CSS dọn sạch popup đăng nhập, header dính, thanh điều hướng dưới đáy và ép Dark Mode
            await page.add_style_tag(
                content="""
                html, body {
                    background-color: #101010 !important;
                    color-scheme: dark !important;
                }
                header, nav, footer,
                div[role="dialog"],
                div[data-nosnippet],
                a[href*="/login"],
                div[style*="position: fixed"],
                div[style*="position: sticky"] {
                    display: none !important;
                    visibility: hidden !important;
                    opacity: 0 !important;
                    pointer-events: none !important;
                }
                """
            )

            # Ẩn mọi lớp phủ backdrop tối (fixed/sticky hoặc overlay che màn hình) không chứa bài viết
            await page.evaluate(
                """
                () => {
                    const vw = window.innerWidth || 430;
                    const vh = window.innerHeight || 932;
                    for (const el of document.querySelectorAll('div, header, nav, footer, section')) {
                        const st = getComputedStyle(el);
                        const hasPost = Boolean(el.querySelector('time'));
                        if (hasPost) continue;
                        const r = el.getBoundingClientRect();
                        const isFixedOrSticky = st.position === 'fixed' || st.position === 'sticky';
                        const isFullBackdrop = st.position === 'absolute' && r.width >= vw * 0.85 && r.height >= vh * 0.45;
                        if ((isFixedOrSticky && (r.width >= 200 || r.height >= 40)) || isFullBackdrop) {
                            el.style.setProperty('display', 'none', 'important');
                            el.style.setProperty('opacity', '0', 'important');
                        }
                    }
                }
                """
            )

            # Tự bấm nút "Xem thêm" / "More" nếu có (tránh bấm link chuyển trang)
            await page.evaluate(
                """
                () => {
                    const btns = Array.from(document.querySelectorAll('div[role="button"], span[role="button"]'));
                    for (const b of btns) {
                        const t = (b.innerText || '').trim().toLowerCase();
                        if (t === 'xem thêm' || t === 'more' || t === 'see more') {
                            try { b.click(); } catch (e) {}
                        }
                    }
                }
                """
            )
            await page.wait_for_timeout(500)

            # Cuộn nhẹ các carousel ảnh ngang (nếu có) để nạp đủ ảnh trong album nhiều hình
            await page.evaluate(
                """
                () => {
                    const scrollers = Array.from(document.querySelectorAll('div, ul')).filter(
                        el => el.scrollWidth > el.clientWidth + 40 && el.clientHeight > 120
                    );
                    for (const sc of scrollers) {
                        try {
                            sc.scrollLeft = sc.scrollWidth;
                            sc.scrollLeft = 0;
                        } catch (e) {}
                    }
                }
                """
            )
            await page.wait_for_timeout(600)

            # Đánh dấu các khối bài viết và nhận diện chính xác bình luận cấp 1 vs sub-reply lồng nhau
            raw_blocks = await page.evaluate(
                """
                () => {
                    const seen = new Set();
                    const chosenList = [];
                    const times = Array.from(document.querySelectorAll('time'));

                    // Tìm ranh giới vùng "Bài viết liên quan / Related threads" ở cuối trang nếu có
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
                            if (!chosen.querySelector('a[href^="/@"]') || r.width < 300 || r.height < 60 || r.height > 1500) {
                                chosen = null;
                            }
                        }
                        if (!chosen) {
                            let node = timeEl.parentElement;
                            for (let step = 0; step < 12 && node; step++) {
                                const rect = node.getBoundingClientRect();
                                const hasAuthorLink = node.querySelector('a[href^="/@"]');
                                const isPressable = node.getAttribute('data-pressable-container') === 'true';
                                if (hasAuthorLink && rect.width >= 300 && rect.height >= 70 && rect.height <= 1400) {
                                    chosen = node;
                                    if (isPressable) break;
                                }
                                node = node.parentElement;
                            }
                        }

                        if (!chosen || seen.has(chosen)) continue;
                        seen.add(chosen);

                        // Bỏ qua nếu container này lồng nhiều khối bài khác nhau
                        if (chosen.querySelectorAll('time').length > 2) continue;

                        const cRect = chosen.getBoundingClientRect();
                        if ((cRect.top + window.scrollY) >= relatedTop) continue;

                        chosenList.push({ chosen, timeEl });
                    }

                    // Tìm container danh sách bình luận cấp 1 (repliesRoot thật - chứa >= 3 nhánh trả lời độc lập)
                    let repliesRoot = null;
                    if (chosenList.length >= 3) {
                        let cur = chosenList[1].chosen.parentElement;
                        while (cur) {
                            const contained = chosenList.slice(1).filter(item => cur.contains(item.chosen)).length;
                            const childGroupsWithTime = Array.from(cur.children).filter(ch => ch.querySelector('time')).length;
                            const dividerChildren = Array.from(cur.children).filter(ch => !ch.querySelector('time')).length;
                            if (
                                contained >= Math.min(3, chosenList.length - 1) &&
                                cur.children.length >= 3 &&
                                (childGroupsWithTime >= 2 && (dividerChildren >= 1 || childGroupsWithTime >= 3))
                            ) {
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

                    let enteredRepliesRoot = false;
                    const results = [];
                    for (let cIdx = 0; cIdx < chosenList.length; cIdx++) {
                        const { chosen, timeEl } = chosenList[cIdx];
                        let topGroupIdx = -1;
                        let posInGroup = 0;
                        let inRepliesRoot = true;
                        let isOutsideReplies = false;

                        if (repliesRoot) {
                            if (repliesRoot.contains(chosen)) {
                                enteredRepliesRoot = true;
                                inRepliesRoot = true;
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
                                // Khối xuất hiện sau khi đã rời repliesRoot thường là bài viết gợi ý / liên quan ở cuối trang
                                inRepliesRoot = false;
                                isOutsideReplies = true;
                            }
                        }

                        // Tính khoảng cách tới tổ tiên chung gần nhất (LCA) với khối ngay trước đó
                        let distToPrevLCA = 99;
                        if (cIdx > 0) {
                            const prevEl = chosenList[cIdx - 1].chosen;
                            const anc = new Set();
                            let pCur = prevEl;
                            while (pCur) {
                                anc.add(pCur);
                                pCur = pCur.parentElement;
                            }
                            let d = 0;
                            let eCur = chosen;
                            while (eCur && !anc.has(eCur)) {
                                d++;
                                eCur = eCur.parentElement;
                            }
                            distToPrevLCA = d;
                        }
                        // Nếu distToPrevLCA >= 5 giữa các khối bình luận dưới -> đã sang cụm bài gợi ý bên dưới
                        if (cIdx >= 2 && enteredRepliesRoot && distToPrevLCA >= 5 && !isOutsideReplies) {
                            // Cho phép tối đa chuyển cụm nếu vẫn nằm trong repliesRoot, còn nếu ngoài thì đánh isOutsideReplies
                        }

                        // Đánh dấu đường kẻ dọc nối xuống sub-reply để nhận diện & ẩn khi chụp
                        const lineEls = Array.from(chosen.querySelectorAll('div')).filter(d => {
                            const r = d.getBoundingClientRect();
                            return r.width >= 1 && r.width <= 4 && r.height >= 16;
                        });
                        for (const le of lineEls) {
                            le.setAttribute('data-su-threadline', '1');
                        }
                        const hasVerticalLine = lineEls.length > 0;
                        const prev = results.length > 0 ? results[results.length - 1] : null;
                        const isChainedFromPrev = Boolean(
                            prev && prev.hasVerticalLine && (topGroupIdx === -1 || topGroupIdx === prev.topGroupIdx)
                        );
                        const isNestedSubReply = Boolean(
                            posInGroup > 0 ||
                            isChainedFromPrev ||
                            (cIdx > 1 && distToPrevLCA <= 2) ||
                            (prev && prev.topGroupIdx !== -1 && topGroupIdx === prev.topGroupIdx)
                        );

                        const authorAnchor = chosen.querySelector('a[href^="/@"]');
                        let username = '';
                        if (authorAnchor) {
                            const href = authorAnchor.getAttribute('href') || '';
                            const m = href.match(/^\\/@([^/?#]+)/);
                            if (m) username = m[1].toLowerCase();
                        }

                        const postAnchor = timeEl.closest('a[href*="/post/"]');
                        const permalink = postAnchor ? (postAnchor.getAttribute('href') || '') : '';

                        // Lấy các đoạn văn bản nội dung bài viết
                        const textNodes = Array.from(chosen.querySelectorAll('div[dir="auto"], span[dir="auto"]'));
                        const lines = [];
                        for (const tn of textNodes) {
                            if (tn.closest('a[href^="/@"]')) continue;
                            if (tn.querySelector('time')) continue;
                            const txt = (tn.innerText || '').trim();
                            if (!txt) continue;
                            if (txt === username || txt === '@' + username) continue;
                            if (/^\\d+[hmsd]|^\\d+\\s*(giờ|phút|ngày|tuần)/i.test(txt)) continue;
                            if (/^[\\d.,]+[KkMm]?$/.test(txt)) continue;
                            if (!lines.some(existing => existing.includes(txt) || txt.includes(existing))) {
                                lines.push(txt);
                            }
                        }

                        // Trích xuất ảnh đính kèm chất lượng cao (loại trừ avatar và icon nhỏ)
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

                        const markerId = 'su-block-' + results.length;
                        chosen.setAttribute('data-su-block', markerId);
                        chosen.style.backgroundColor = '#101010';
                        chosen.style.padding = '14px 16px';
                        chosen.style.borderRadius = '18px';

                        results.push({
                            markerId,
                            username,
                            permalink,
                            text: lines.join('\\n').trim(),
                            imageUrls: imageUrls.slice(0, 6),
                            topGroupIdx,
                            posInGroup,
                            distToPrevLCA,
                            inRepliesRoot,
                            isOutsideReplies,
                            hasVerticalLine,
                            isChainedFromPrev,
                            isNestedSubReply,
                        });
                    }
                    return results;
                }
                """
            )

            # Lọc trước trên raw_blocks để chỉ chụp ảnh và tải đính kèm cho Bài chính, Chuỗi nối chủ tus và Bình luận cấp 1
            valid_blocks = []
            for blk in raw_blocks:
                img_urls = blk.get("imageUrls") or []
                if not blk.get("username") or (not blk.get("text") and not img_urls):
                    continue
                if not blk.get("text") and img_urls:
                    blk["text"] = "Xem ảnh đính kèm"
                valid_blocks.append(blk)

            if valid_blocks:
                main_raw_idx = 0
                if url_shortcode:
                    for i, b in enumerate(valid_blocks):
                        if url_shortcode in (b.get("permalink") or ""):
                            main_raw_idx = i
                            break
                elif url_author:
                    for i, b in enumerate(valid_blocks):
                        if b["username"] == url_author:
                            main_raw_idx = i
                            break

                op_user_cand = valid_blocks[main_raw_idx]["username"]
                selected_plan: list[tuple[int, str]] = [(main_raw_idx, "main_post")]

                # Gom chuỗi bài nối liên tiếp của cùng tác giả ngay dưới bài chính
                cursor_raw = main_raw_idx + 1
                while cursor_raw < len(valid_blocks) and valid_blocks[cursor_raw]["username"] == op_user_cand:
                    b = valid_blocks[cursor_raw]
                    if b.get("posInGroup", 0) > 0 or b.get("isChainedFromPrev"):
                        # Chỉ giữ nếu các khối trước đó trong cùng nhánh cũng là của chủ tus
                        prev_b = valid_blocks[cursor_raw - 1]
                        if prev_b["username"] != op_user_cand:
                            break
                    selected_plan.append((cursor_raw, "author_chain"))
                    cursor_raw += 1

                # Chỉ lấy bình luận CẤP 1 (trả lời trực tiếp trên bài chính),
                # BỎ QUA hoàn toàn sub-reply lồng nhau & bài gợi ý ngoài luồng
                total_comment_target = max_comments + max(0, reserve_extra)
                seen_texts = {valid_blocks[idx]["text"].strip() for idx, _ in selected_plan}
                candidate_comments: list[dict] = []
                for raw_i in range(cursor_raw, len(valid_blocks)):
                    if not parsed_targets and len(candidate_comments) >= total_comment_target:
                        break
                    blk = valid_blocks[raw_i]
                    if blk.get("isOutsideReplies"):
                        continue
                    if blk.get("isNestedSubReply") or blk.get("posInGroup", 0) > 0 or blk.get("isChainedFromPrev"):
                        continue
                    txt = blk["text"].strip()
                    if re.match(r"^[·•\s]*(tác giả|author)\b", txt, flags=re.IGNORECASE):
                        continue
                    key = comment_identity_key(blk["username"], blk.get("permalink", ""), txt)
                    if key in excluded:
                        continue
                    if (len(txt) < 2 and not blk.get("imageUrls")) or (txt in seen_texts and not blk.get("imageUrls")):
                        continue
                    seen_texts.add(txt)
                    excluded.add(key)
                    candidate_comments.append(
                        {
                            "raw_i": raw_i,
                            "username": blk["username"],
                            "text": txt,
                        }
                    )

                if parsed_targets:
                    matched_cands, _ = select_comments_by_usernames(candidate_comments, parsed_targets)
                    picked_raw_indices = set()
                    for cand in matched_cands:
                        selected_plan.append((cand["raw_i"], "comment"))
                        picked_raw_indices.add(cand["raw_i"])
                    # Giữ thêm vài bình luận cấp 1 còn lại làm dự phòng (không ảnh hưởng thứ tự trên)
                    extra_added = 0
                    extra_limit = max(3, max_comments)
                    for cand in candidate_comments:
                        if cand["raw_i"] in picked_raw_indices:
                            continue
                        if extra_added >= extra_limit:
                            break
                        selected_plan.append((cand["raw_i"], "comment"))
                        extra_added += 1
                else:
                    for cand in candidate_comments:
                        selected_plan.append((cand["raw_i"], "comment"))

                for out_idx, (raw_i, role) in enumerate(selected_plan):
                    blk = valid_blocks[raw_i]
                    locator = page.locator(f'[data-su-block="{blk["markerId"]}"]').first
                    uid = uuid.uuid4().hex[:6]
                    raw_png = job_dir / f"raw_dom_{out_idx:02d}_{uid}.png"
                    clean_png = job_dir / f"card_{out_idx:02d}_{uid}.png"
                    try:
                        # Ẩn đường kẻ dọc nối sub-reply và ép chuỗi cha của thẻ sáng rõ 100%, không bị làm mờ
                        await locator.evaluate(
                            """(el) => {
                                el.querySelectorAll('[data-su-threadline="1"]').forEach(l => {
                                    l.style.display = 'none';
                                });
                                let cur = el;
                                while (cur && cur.nodeType === 1) {
                                    cur.style.setProperty('opacity', '1', 'important');
                                    cur.style.setProperty('filter', 'none', 'important');
                                    cur.style.setProperty('backdrop-filter', 'none', 'important');
                                    cur = cur.parentElement;
                                }
                            }"""
                        )
                        await locator.scroll_into_view_if_needed(timeout=5000)
                        await page.wait_for_timeout(150)
                        await locator.screenshot(path=str(raw_png))
                        w, h = polish_card_image(raw_png, clean_png, role=role)
                        raw_png.unlink(missing_ok=True)

                        attached_list: list[dict] = []
                        for j, img_url in enumerate(blk.get("imageUrls") or []):
                            raw_att = job_dir / f"raw_att_{out_idx:02d}_{j:02d}_{uid}.bin"
                            clean_att = job_dir / f"card_{out_idx:02d}_att_{j:02d}_{uid}.png"
                            try:
                                resp = await context.request.get(img_url, timeout=15000)
                                if resp.ok:
                                    raw_att.write_bytes(await resp.body())
                                    aw, ah = polish_attachment_image(raw_att, clean_att)
                                    attached_list.append(
                                        {
                                            "image_id": f"att_{out_idx:02d}_{j:02d}_{uid}",
                                            "image_path": clean_att,
                                            "width": aw,
                                            "height": ah,
                                        }
                                    )
                            except Exception:
                                pass
                            finally:
                                raw_att.unlink(missing_ok=True)

                        extracted_blocks.append(
                            {
                                **blk,
                                "role": role,
                                "image_path": clean_png,
                                "image_width": w,
                                "image_height": h,
                                "attached_images": attached_list,
                            }
                        )
                    except Exception:
                        raw_png.unlink(missing_ok=True)
                        continue

            # Dự phòng nếu Threads ẩn DOM bằng Login Wall nhưng vẫn có meta og:description
            if not extracted_blocks:
                og_desc = await page.evaluate(
                    """() => {
                        const m = document.querySelector('meta[property="og:description"]')
                               || document.querySelector('meta[name="description"]');
                        return m ? (m.getAttribute('content') || '') : '';
                    }"""
                )
                if og_desc.strip():
                    fallback_png = job_dir / "card_00.png"
                    w, h = await render_synthetic_threads_card(
                        username=url_author or "threads_author",
                        text=og_desc.strip(),
                        out_png_path=fallback_png,
                        is_op=True,
                        badge_label="Bài chính",
                        role="main_post",
                    )
                    extracted_blocks.append(
                        {
                            "role": "main_post",
                            "username": url_author or "threads_author",
                            "permalink": norm_url,
                            "text": og_desc.strip(),
                            "image_path": fallback_png,
                            "image_width": w,
                            "image_height": h,
                            "attached_images": [],
                        }
                    )
        finally:
            await browser.close()

    if not extracted_blocks:
        raise RuntimeError(
            "Không cào được nội dung bài viết từ link Threads này (có thể bài riêng tư hoặc Threads đang chặn chế độ khách). "
            "Bạn hãy vào tab 'Cài Đặt & Kết Nối' để đăng nhập Threads 1 lần hoặc dùng nút 'Tạo Nhanh Kịch Bản Mẫu'."
        )

    op_username = extracted_blocks[0]["username"]
    cards: list[ScrapedCardRaw] = [
        ScrapedCardRaw(
            card_id=f"card_{uuid.uuid4().hex[:6]}",
            role=blk.get("role", "main_post" if idx == 0 else "comment"),
            username=blk["username"],
            display_name=blk["username"],
            text=blk["text"],
            likes_str="",
            permalink=blk.get("permalink", ""),
            image_path=blk["image_path"],
            image_width=blk["image_width"],
            image_height=blk["image_height"],
            attached_images=blk.get("attached_images", []),
        )
        for idx, blk in enumerate(extracted_blocks)
    ]

    return op_username, cards


async def create_demo_thread_cards(job_dir: Path) -> tuple[str, list[ScrapedCardRaw]]:
    """Tạo bộ kịch bản mẫu tiếng Việt (Bài chính + Bài nối + 3 Top Comments) bằng thẻ Dark Mode."""
    job_dir.mkdir(parents=True, exist_ok=True)
    demo_items = [
        (
            "main_post",
            "minh.dev.saigon",
            "Minh Sài Gòn",
            "Mới đi phỏng vấn về mà tới giờ vẫn chưa hoàn hồn mn ơi. HR hỏi mình: 'Em có chấp nhận làm việc OT ko lương để cống hiến cho văn hoá gia đình của công ty ko?'",
            "4,8K",
            True,
            "Bài chính",
        ),
        (
            "author_chain",
            "minh.dev.saigon",
            "Minh Sài Gòn",
            "Xong mình hỏi lại nhẹ nhàng: 'Dạ nếu là gia đình thì tháng này cho em mượn tạm sổ đỏ công ty đi cắm ngân hàng trả tiền trọ đc ko ạ?' Cả phòng im phăng phắc luôn :)))",
            "2,1K",
            True,
            "Bài nối 1/1",
        ),
        (
            "comment",
            "linh_hóng_biến",
            "Linh Hóng Biến",
            "Quay xe khét lẹt vậy khứa, HR chắc đang load lại nhân sinh quan luôn chứ đùa đâu.",
            "1,9K",
            False,
            "Top 1",
        ),
        (
            "comment",
            "tuan_senior_9x",
            "Tuấn Senior",
            "Công ty nào mở miệng ra kêu 'chúng ta là một gia đình' thì 99% chuẩn bị bào sức lao động của bạn đó em ơi, chạy lẹ!",
            "940",
            False,
            "Top 2",
        ),
        (
            "comment",
            "be.cam.review",
            "Bé Cam",
            "Câu trả lời 10 điểm không có nhưng, uy tín luôn á bro ơi haha!",
            "615",
            False,
            "Top 3",
        ),
    ]

    cards: list[ScrapedCardRaw] = []
    for idx, (role, user, dname, txt, likes, is_op, badge) in enumerate(demo_items):
        out_png = job_dir / f"card_{idx:02d}.png"
        w, h = await render_synthetic_threads_card(
            username=user,
            display_name=dname,
            text=txt,
            likes_str=likes,
            is_op=is_op,
            badge_label=badge,
            out_png_path=out_png,
            role=role,
        )
        attached: list[dict] = []
        if idx == 0:
            # Tạo 2 ảnh chụp màn hình tin nhắn mẫu cho bài chính để test hiển thị ảnh 1-2s + SFX
            sample_screens = [
                ("Ảnh Đính Kèm 1/2 · Tin nhắn HR", "HR: Em có sẵn sàng OT không lương vì văn hoá gia đình không?", "#1E293B", "#22D3EE"),
                ("Ảnh Đính Kèm 2/2 · Màn quay xe", "Ứng viên: Dạ vậy cho em mượn sổ đỏ công ty đi cắm trả tiền trọ nha!", "#1C1917", "#C4F82A"),
            ]
            font_title = _load_ui_font(30, bold=True)
            font_body = _load_ui_font(36, bold=False)

            for j, (header_txt, body_txt, bg_hex, accent_hex) in enumerate(sample_screens):
                raw_att = job_dir / f"raw_demo_att_{j:02d}.png"
                clean_att = job_dir / f"card_00_att_{j:02d}.png"
                im = Image.new("RGBA", (860, 480), bg_hex)
                draw = ImageDraw.Draw(im)
                draw.rounded_rectangle([(32, 32), (828, 448)], radius=24, fill="#09090B", outline=accent_hex, width=3)
                draw.text((64, 68), header_txt, font=font_title, fill=accent_hex)
                # Ngắt dòng đơn giản cho ảnh mẫu
                words = body_txt.split()
                lines_out, cur = [], ""
                for wd in words:
                    if len(cur + " " + wd) > 34:
                        lines_out.append(cur.strip())
                        cur = wd
                    else:
                        cur = (cur + " " + wd).strip()
                if cur:
                    lines_out.append(cur)
                y_pos = 148
                for ln in lines_out:
                    draw.text((64, y_pos), ln, font=font_body, fill="#F4F4F5")
                    y_pos += 52
                im.save(raw_att, "PNG")
                aw, ah = polish_attachment_image(raw_att, clean_att)
                raw_att.unlink(missing_ok=True)
                attached.append(
                    {
                        "image_id": f"att_00_{j:02d}",
                        "image_path": clean_att,
                        "width": aw,
                        "height": ah,
                    }
                )

        cards.append(
            ScrapedCardRaw(
                card_id=f"card_{idx:02d}",
                role=role,
                username=user,
                display_name=dname,
                text=txt,
                likes_str=likes,
                permalink="",
                image_path=out_png,
                image_width=w,
                image_height=h,
                attached_images=attached,
            )
        )
    return "minh.dev.saigon", cards


async def launch_threads_login_browser() -> dict[str, str]:
    """Mở trình duyệt có giao diện để người dùng đăng nhập Threads và lưu session cookie local."""
    AUTH_DIR.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=False)
        try:
            context = await browser.new_context(
                viewport={"width": 480, "height": 840},
                color_scheme="dark",
                locale="vi-VN",
            )
            page = await context.new_page()
            await page.goto("https://www.threads.com/login", wait_until="domcontentloaded")

            # Chờ tối đa 180 giây để người dùng đăng nhập hoàn tất
            logged_in = False
            for _ in range(90):
                await page.wait_for_timeout(2000)
                cookies = await context.cookies()
                has_session = any(
                    c.get("name") in {"sessionid", "ds_user_id"} and c.get("value")
                    for c in cookies
                )
                if has_session or ("/login" not in page.url and "threads.com" in page.url and len(cookies) > 4):
                    if has_session:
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
