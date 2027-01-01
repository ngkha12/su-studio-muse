"""Bộ cào Meta Threads Dark Mode sâu & chụp màn hình DOM thật 100% (Flow A — không dựng thẻ giả)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from typing import Any, Optional
from urllib.parse import urlparse, urlunparse
import uuid

import httpx
from PIL import Image, ImageChops, ImageDraw, ImageFilter
from playwright.async_api import async_playwright

from .attachment_style import MAX_CONTENT, RADIUS, frame_image
from .config import AUTH_DIR, THREADS_STATE_FILE

_CHROMIUM_ARGS = ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"]

# CSS làm sạch giao diện Threads Dark Mode gốc trước khi chụp DOM thật
_CLEAN_THREADS_CSS = """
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


@dataclass
class ScrapedCardRaw:
    """Dữ liệu thô của 1 thẻ bài viết hoặc bình luận chụp/cào trực tiếp từ Meta Threads."""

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
    video_urls: list[str] = field(default_factory=list)
    videos: list[dict] = field(default_factory=list)
    headline: str = ""
    body: str = ""
    attached_images: list[dict] = field(default_factory=list)


def normalize_threads_url(url: str) -> tuple[str, Optional[str], Optional[str]]:
    """Chuẩn hóa link Threads và tách ra author trên URL cùng shortcode bài viết."""
    raw = url.strip()
    if not raw.startswith("http"):
        raw = "https://" + raw
    parsed = urlparse(raw)
    host = parsed.netloc.lower().replace("threads.net", "threads.com")
    if host != "threads.com" and not host.endswith(".threads.com"):
        raise ValueError("Link không hợp lệ! Vui lòng nhập đường dẫn từ threads.com hoặc threads.net.")
    cleaned = urlunparse(("https", host, parsed.path, "", "", ""))

    author_match = re.search(r"/@([^/]+)/post/([^/?#]+)", parsed.path)
    if author_match:
        return cleaned, author_match.group(1).lower(), author_match.group(2)

    alt_match = re.search(r"/post/([^/?#]+)", parsed.path)
    return cleaned, None, alt_match.group(1) if alt_match else None


def _extract_shortcode(permalink: str) -> str:
    m = re.search(r"/post/([^/?#]+)", (permalink or "").strip())
    return m.group(1) if m else ""


def parse_engagement_count(raw: str) -> int:
    """Chuyển chuỗi lượt thích Tiếng Việt / Tiếng Anh ('1,2K', '3,4 N', '1,5 triệu', '245') sang số nguyên."""
    s = (raw or "").strip().lower().replace("\xa0", " ")
    if not s:
        return 0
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


def comment_identity_key(username: str, permalink: str, text: str) -> str:
    """Tạo khóa nhận diện duy nhất cho một thẻ/comment để chống trùng khi cuộn tăng dần."""
    perm = (permalink or "").split("?")[0].strip().lower()
    m = re.search(r"/post/([^/?#]+)", perm)
    if m:
        return f"post:{m.group(1)}"
    clean_t = re.sub(r"\s+", " ", (text or "").strip().lower())[:120]
    return f"txt:{(username or '').strip().lower()}::{clean_t}"


DEFAULT_CROP_CARD_HEIGHT = 1060
DEFAULT_FULL_MAX_HEIGHT = 1480
CARD_SHADOW_PAD = 40


def resolve_effective_card_mode(
    requested_mode: Optional[str],
    has_preview: bool,
) -> str:
    """
    Quyết định chế độ chụp thẻ:
    - 'full': cắt trọn bài (đủ cụm tim/reply), khung giãn theo nội dung.
    - 'crop': cắt lửng (chỉ dùng trước preview hoặc khi biên tập chỉ định rõ).
    - 'auto' (mặc định): tự dùng 'crop' nếu ngay sau thẻ có preview ảnh/video, ngược lại luôn 'full'.
    """
    m = str(requested_mode or "auto").strip().lower()
    if m in {"full", "tron_bai", "full_card", "no_crop", "uncropped"}:
        return "full"
    if m in {"crop", "cat_lung", "truncate", "compact", "preview"}:
        return "crop"
    return "crop" if has_preview else "full"


def polish_card_image(
    raw_png_path: Path,
    out_png_path: Path,
    target_width: Optional[int] = None,
    radius: int = 28,
    role: str = "comment",
    capture_mode: str = "full",
    max_height: Optional[int] = None,
) -> tuple[int, int]:
    """
    Hậu kỳ ảnh chụp màn hình DOM thật từ Threads Dark Mode: bo góc, viền sáng mảnh tách lớp card_stack & đổ bóng.
    - capture_mode='full': cắt trọn bài (không cắt cụt cụm tim/reply), khung giãn tự nhiên theo nội dung;
      chỉ thu nhỏ đồng đều theo tỷ lệ khi bài quá cao vượt vùng an toàn của khung 9:16.
    - capture_mode='crop': cắt lửng ở mức max_height (mặc định 1060px), dùng trước đoạn preview ảnh/video.
    """
    if target_width is None:
        target_width = 948 if role == "main_post" else 920
    target_width = target_width // 2 * 2

    with Image.open(raw_png_path) as im:
        im = im.convert("RGBA")
        orig_w, orig_h = im.size
        if orig_w <= 0 or orig_h <= 0:
            raise ValueError("Ảnh thẻ chụp được bị rỗng.")

        ratio = target_width / float(orig_w)
        natural_h = max(120, int(round(orig_h * ratio) // 2 * 2))

        if capture_mode == "crop":
            crop_cap = DEFAULT_CROP_CARD_HEIGHT
            if max_height is not None and max_height > 0:
                crop_cap = min(crop_cap, int(max_height) // 2 * 2)
            target_w = target_width
            if natural_h > crop_cap:
                im = im.resize((target_w, natural_h), Image.Resampling.LANCZOS)
                im = im.crop((0, 0, target_w, crop_cap))
                target_h = crop_cap
            else:
                im = im.resize((target_w, natural_h), Image.Resampling.LANCZOS)
                target_h = natural_h
        else:
            full_cap = (
                max(360, int(max_height) // 2 * 2)
                if (max_height is not None and max_height > 0)
                else DEFAULT_FULL_MAX_HEIGHT
            )
            if natural_h <= full_cap:
                target_w = target_width
                target_h = natural_h
            else:
                # Giữ trọn 100% bài viết (từ tiêu đề tới cụm tim/reply), không crop mất đuôi
                fit_scale = full_cap / float(orig_h)
                target_w = max(240, int(round(orig_w * fit_scale) // 2 * 2))
                target_h = full_cap
            im = im.resize((target_w, target_h), Image.Resampling.LANCZOS)

        mask = Image.new("L", (target_w, target_h), 0)
        mask_draw = ImageDraw.Draw(mask)
        mask_draw.rounded_rectangle([(0, 0), (target_w, target_h)], radius=radius, fill=255)

        rounded_card = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
        rounded_card.paste(im, (0, 0), mask)

        # Viền sáng hairline tinh tế kiểu Apple/iOS: mảnh đều quanh thẻ + bắt sáng nhẹ ở cạnh trên
        edge = Image.new("RGBA", rounded_card.size, (0, 0, 0, 0))
        rim = ImageDraw.Draw(edge)
        rim.rounded_rectangle(
            [(1, 1), (target_w - 2, target_h - 2)],
            radius=radius,
            outline=(255, 255, 255, 26),
            width=2,
        )
        top_hl = Image.new("RGBA", rounded_card.size, (0, 0, 0, 0))
        ImageDraw.Draw(top_hl).rounded_rectangle(
            [(1, 1), (target_w - 2, target_h - 2)],
            radius=radius,
            outline=(255, 255, 255, 58),
            width=2,
        )
        # Chỉ giữ dải bắt sáng cạnh trên (mờ dần trong 36px đầu) để ánh sáng rơi tự nhiên
        fade_h = min(36, target_h)
        grad_a = Image.new("L", (1, target_h), 0)
        for gy in range(fade_h):
            val = int(round(255 * ((1.0 - gy / float(max(1, fade_h))) ** 1.8)))
            grad_a.putpixel((0, gy), val)
        grad_mask = grad_a.resize((target_w, target_h), Image.Resampling.BILINEAR)
        tr, tg, tb, ta = top_hl.split()
        ta = ImageChops.multiply(ta, grad_mask)
        top_hl = Image.merge("RGBA", (tr, tg, tb, ta))
        rounded_card.alpha_composite(edge)
        rounded_card.alpha_composite(top_hl)

        pad = CARD_SHADOW_PAD
        canvas_w = (target_w + pad * 2) // 2 * 2
        canvas_h = (target_h + pad * 2) // 2 * 2

        canvas = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        # Bóng đổ mềm 2 tầng kiểu Apple/Sonner:
        # 1) Ambient shadow tản rộng, dịu mắt (không bị cắt cụt mép blur)
        ambient = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        ImageDraw.Draw(ambient).rounded_rectangle(
            [(pad, pad + 12), (pad + target_w, pad + target_h + 12)],
            radius=radius,
            fill=(0, 0, 0, 86),
        )
        ambient = ambient.filter(ImageFilter.GaussianBlur(radius=22))
        canvas.alpha_composite(ambient)

        # 2) Contact shadow sát đáy thẻ giúp thẻ neo chắc vào khung hình
        contact = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        ImageDraw.Draw(contact).rounded_rectangle(
            [(pad + 2, pad + 4), (pad + target_w - 2, pad + target_h + 5)],
            radius=radius,
            fill=(0, 0, 0, 94),
        )
        contact = contact.filter(ImageFilter.GaussianBlur(radius=7))
        canvas.alpha_composite(contact)

        canvas.paste(rounded_card, (pad, pad), rounded_card)

        out_png_path.parent.mkdir(parents=True, exist_ok=True)
        canvas.save(out_png_path, "PNG")
        return canvas_w, canvas_h


def polish_attachment_image(
    raw_img_path: Path,
    out_png_path: Path,
    max_width: int = MAX_CONTENT[0],
    max_height: int = MAX_CONTENT[1],
    radius: int = RADIUS,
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

        framed = frame_image(im, radius)
        out_png_path.parent.mkdir(parents=True, exist_ok=True)
        framed.save(out_png_path, "PNG")
        return framed.size


async def download_and_polish_image_url(
    image_url: str,
    out_png_path: Path,
    pw_context: Any = None,
) -> Optional[tuple[int, int]]:
    """Tải 1 ảnh từ URL (ưu tiên qua Playwright context đã có cookie Threads nếu có, fallback httpx) và bo góc thành PNG sạch."""
    url = (image_url or "").strip()
    if not url:
        return None
    raw_tmp = out_png_path.with_suffix(".dl.bin")
    try:
        data: Optional[bytes] = None
        if pw_context is not None:
            try:
                resp = await pw_context.request.get(url, timeout=18000)
                if resp.ok:
                    data = await resp.body()
            except Exception:
                data = None
        if not data:
            headers = {
                "User-Agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
                )
            }
            async with httpx.AsyncClient(timeout=18.0, follow_redirects=True) as client:
                resp = await client.get(url, headers=headers)
                resp.raise_for_status()
                data = resp.content
        if not data or len(data) < 200:
            return None
        raw_tmp.write_bytes(data)
        return await asyncio.to_thread(polish_attachment_image, raw_tmp, out_png_path)
    except Exception:
        return None
    finally:
        raw_tmp.unlink(missing_ok=True)


# JS thu hoạch DOM đang hiển thị & gắn data-su-dom-id trực tiếp trên phần tử để chụp screenshot ngay lập tức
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
            if (!chosen.querySelector('a[href^="/@"]') || r.width < 280 || r.height < 50 || r.height > 5200) {
                chosen = null;
            }
        }
        if (!chosen) {
            let node = timeEl.parentElement;
            for (let step = 0; step < 12 && node; step++) {
                const rect = node.getBoundingClientRect();
                const hasAuthorLink = node.querySelector('a[href^="/@"]');
                const isPressable = node.getAttribute('data-pressable-container') === 'true';
                if (hasAuthorLink && rect.width >= 280 && rect.height >= 60 && rect.height <= 4600) {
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

    window.__suDomSeq = (window.__suDomSeq || 0);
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

        // Match blob-backed players to the public media metadata for this shortcode only.
        const code = permalink.split('/post/')[1]?.split(/[/?#]/)[0];
        const playerUrls = [...chosen.querySelectorAll('video')].map(v =>
            [v.currentSrc, v.src, ...[...v.querySelectorAll('source')].map(s => s.src)]
              .find(u => u?.startsWith('https://')) || '');
        let videoUrls = playerUrls.filter(Boolean);
        if (code) {
            const byCode = window.__suVideoByCode ||= new Map();
            const parsed = window.__suVideoParsed ||= new WeakSet();
            for (const script of document.querySelectorAll('script[type="application/json"]')) {
                if (parsed.has(script)) continue;
                parsed.add(script);
                const raw = script.textContent;
                if (!raw.includes('video_versions')) continue;
                let root;
                try { root = JSON.parse(raw); } catch { continue; }
                const stack = [root];
                while (stack.length) {
                    const item = stack.pop();
                    if (!item || typeof item !== 'object') continue;
                    if (typeof item.code === 'string') {
                        const list = Array.isArray(item.carousel_media) ? item.carousel_media : [item];
                        const urls = list.map(m => m?.video_versions?.find?.(v => v.url?.startsWith('https://'))?.url).filter(Boolean);
                        if (urls.length) byCode.set(item.code, urls);
                    }
                    for (const value of Object.values(item)) if (value && typeof value === 'object') stack.push(value);
                }
            }
            videoUrls = byCode.get(code) || videoUrls;
            if (!videoUrls.length && location.pathname.split('/post/')[1]?.split('/')[0] === code) {
                const og = document.querySelector('meta[property="og:video:secure_url"],meta[property="og:video"]')?.content;
                if (og?.startsWith('https://')) videoUrls.push(og);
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

        let domId = chosen.getAttribute('data-su-dom-id');
        if (!domId) {
            window.__suDomSeq += 1;
            domId = 'su-dom-' + window.__suDomSeq;
            chosen.setAttribute('data-su-dom-id', domId);
        }

        const likesStr = extractLikes(chosen);
        results.push({
            domId,
            absTop,
            username,
            displayName: displayName || username,
            permalink,
            text: lines.join('\\n').trim(),
            likesStr,
            imageUrls: imageUrls.slice(0, 6),
            videoUrls: [...new Set(videoUrls)],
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


async def _clean_page_overlays(page: Any) -> None:
    """Ẩn lớp phủ backdrop cố định / header dính trên trang Threads để chụp thẻ sạch sáng 100%."""
    await page.add_style_tag(content=_CLEAN_THREADS_CSS)
    await page.evaluate(
        """() => {
            const vw = window.innerWidth || 430;
            const vh = window.innerHeight || 932;
            for (const el of document.querySelectorAll('div, header, nav, footer, section')) {
                const st = getComputedStyle(el);
                if (el.querySelector('time')) continue;
                const r = el.getBoundingClientRect();
                const isFixed = st.position === 'fixed' || st.position === 'sticky';
                const isBackdrop = st.position === 'absolute' && r.width >= vw * 0.85 && r.height >= vh * 0.45;
                if ((isFixed && (r.width >= 200 || r.height >= 40)) || isBackdrop) {
                    el.style.setProperty('display', 'none', 'important');
                    el.style.setProperty('opacity', '0', 'important');
                }
            }
        }"""
    )


async def _expand_more_buttons(page: Any) -> None:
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


async def _capture_dom_block_screenshot(
    page: Any,
    dom_id: str,
    out_png: Path,
    role: str,
    capture_mode: str = "full",
    max_height: Optional[int] = None,
) -> Optional[tuple[int, int]]:
    """Chụp màn hình DOM thật 100% của 1 thẻ Threads ngay khi nó đang mount trên màn hình."""
    locator = page.locator(f'[data-su-dom-id="{dom_id}"]').first
    raw_png = out_png.with_name(f"raw_{out_png.name}")
    try:
        if await locator.count() == 0:
            return None
        await locator.evaluate(
            """(el) => {
                el.style.boxSizing = 'border-box';
                el.style.backgroundColor = '#121216';
                el.style.padding = '16px 18px';
                el.style.borderRadius = '18px';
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
        await locator.scroll_into_view_if_needed(timeout=4000)
        await page.wait_for_timeout(120)
        await locator.screenshot(path=str(raw_png))
        w, h = polish_card_image(
            raw_png,
            out_png,
            role=role,
            capture_mode=capture_mode,
            max_height=max_height,
        )
        return w, h
    except Exception:
        return None
    finally:
        raw_png.unlink(missing_ok=True)


def _match_block_to_target(
    blk: dict[str, Any],
    target: dict[str, Any],
    is_main_block: bool,
    url_shortcode: Optional[str],
) -> int:
    """
    Chấm điểm khớp giữa 1 DOM block thật trên Threads và 1 thẻ mục tiêu trong storyboard của Muse AI.
    Trả về điểm > 0 nếu khớp (điểm càng cao càng chính xác), 0 nếu không khớp.
    """
    t_role = target["role"]
    t_user = (target.get("username") or "").strip().lstrip("@").lower()
    t_perm = _extract_shortcode(target.get("permalink") or "")
    t_text = re.sub(r"\s+", " ", (target.get("match_text") or "").strip().lower())

    b_user = (blk.get("username") or "").strip().lstrip("@").lower()
    b_perm = _extract_shortcode(blk.get("permalink") or "")
    b_text = re.sub(r"\s+", " ", (blk.get("text") or "").strip().lower())

    # A fallback by username may select another video by the same author.
    if target.get("media") and t_perm and t_perm != b_perm:
        return 0

    if t_role == "main_post":
        if t_perm and b_perm and t_perm == b_perm:
            return 100
        if url_shortcode and b_perm and url_shortcode == b_perm:
            return 95
        if is_main_block:
            return 90
        if t_user and b_user == t_user and not blk.get("isNestedSubReply"):
            return 70
        return 0

    # Bình luận / author_chain: bỏ qua bài gợi ý ngoài luồng
    if blk.get("isOutsideReplies"):
        return 0

    if t_perm and b_perm and t_perm == b_perm:
        return 100

    if not t_user:
        return 0

    user_exact = b_user == t_user
    user_partial = len(t_user) >= 3 and (t_user in b_user or b_user in t_user)
    if not (user_exact or user_partial):
        return 0

    # Kiểm tra trùng một đoạn nội dung nếu Muse truyền text / match_text (hữu ích khi 1 người cmt nhiều câu)
    text_hit = False
    if t_text and len(t_text) >= 6:
        snippet = t_text[:36]
        if snippet in b_text or (len(b_text) >= 6 and b_text[:36] in t_text):
            text_hit = True

    if user_exact and text_hit:
        return 90
    if user_exact and not blk.get("isNestedSubReply"):
        return 80
    if user_exact:
        return 65
    if user_partial and text_hit:
        return 60
    if user_partial and not blk.get("isNestedSubReply"):
        return 50
    return 0


async def capture_threads_storyboard_screenshots(
    url: str,
    targets: list[dict[str, Any]],
    job_dir: Path,
    scroll_rounds: int = 28,
    default_card_mode: str = "auto",
    show_post_images: bool = True,
    max_full_card_height: Optional[int] = None,
) -> dict[int, dict[str, Any]]:
    """
    Flow A — Chụp màn hình DOM THẬT 100% từ Meta Threads cho đúng danh sách thẻ Muse AI đã chọn trong storyboard:
    - Chụp NGAY trong từng nhịp cuộn lúc thẻ đang mount trong DOM (chống tuyệt đối lỗi virtual scroll rớt thẻ).
    - Khớp ưu tiên: permalink shortcode -> username + text -> username chính xác -> username gần đúng.
    - Trả map target_idx -> {image_path, image_width, image_height, scraped_image_urls, likes_str, likes_count, permalink, raw_text, display_name}.
    """
    norm_url, url_author, url_shortcode = normalize_threads_url(url)
    job_dir.mkdir(parents=True, exist_ok=True)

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

    captured: dict[int, dict[str, Any]] = {}
    used_dom_keys: set[str] = set()
    main_key: Optional[str] = None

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

            await _clean_page_overlays(page)

            async def _scan_and_capture_visible() -> int:
                nonlocal main_key
                await _expand_more_buttons(page)
                batch = await page.evaluate(_HARVEST_VISIBLE_JS)
                newly_captured = 0

                if main_key is None and batch:
                    for b in batch:
                        b_sc = _extract_shortcode(b.get("permalink") or "")
                        if url_shortcode and b_sc == url_shortcode:
                            main_key = comment_identity_key(b["username"], b.get("permalink", ""), b["text"])
                            break
                    if main_key is None:
                        for b in batch:
                            if url_author and b.get("username") == url_author:
                                main_key = comment_identity_key(b["username"], b.get("permalink", ""), b["text"])
                                break
                    if main_key is None:
                        b0 = batch[0]
                        main_key = comment_identity_key(b0["username"], b0.get("permalink", ""), b0["text"])

                for t_idx, target in enumerate(targets):
                    if t_idx in captured:
                        continue
                    best_blk: Optional[dict[str, Any]] = None
                    best_score = 0
                    best_key = ""

                    for blk in batch:
                        if not blk.get("username"):
                            continue
                        b_key = comment_identity_key(blk["username"], blk.get("permalink", ""), blk["text"])
                        if b_key in used_dom_keys:
                            continue
                        is_main = (main_key is not None and b_key == main_key)
                        score = _match_block_to_target(blk, target, is_main, url_shortcode)
                        if score > best_score:
                            best_score = score
                            best_blk = blk
                            best_key = b_key

                    if best_blk is not None and best_score >= 50:
                        uid = uuid.uuid4().hex[:5]
                        out_png = job_dir / f"dom_card_{t_idx:02d}_{uid}.png"
                        t_media = target.get("media")
                        if t_media is not None:
                            has_preview = any(
                                (getattr(m, "play_mode", None) or (m.get("play_mode") if isinstance(m, dict) else "full")) != "skip"
                                for m in t_media
                            )
                        else:
                            has_preview = bool(
                                show_post_images
                                and target.get("show_images", True)
                                and (
                                    bool(target.get("image_urls"))
                                    or (target.get("include_scraped_images", False) and bool(best_blk.get("imageUrls")))
                                )
                            )
                        eff_mode = resolve_effective_card_mode(
                            target.get("card_mode") or default_card_mode,
                            has_preview=has_preview,
                        )
                        dims = await _capture_dom_block_screenshot(
                            page,
                            best_blk["domId"],
                            out_png,
                            role=target["role"],
                            capture_mode=eff_mode,
                            max_height=max_full_card_height,
                        )
                        if dims:
                            w, h = dims
                            used_dom_keys.add(best_key)
                            captured[t_idx] = {
                                "image_path": out_png,
                                "image_width": w,
                                "image_height": h,
                                "card_mode": eff_mode,
                                "scraped_video_urls": list(best_blk.get("videoUrls") or []),
                                "scraped_image_urls": list(best_blk.get("imageUrls") or []),
                                "likes_str": best_blk.get("likesStr") or "",
                                "likes_count": parse_engagement_count(best_blk.get("likesStr") or ""),
                                "permalink": best_blk.get("permalink") or "",
                                "raw_text": best_blk.get("text") or "",
                                "display_name": best_blk.get("displayName") or best_blk["username"],
                            }
                            newly_captured += 1
                return newly_captured

            # Chụp vòng 0 (bài chính OP + các comment đầu trang)
            await _scan_and_capture_visible()

            stale_rounds = 0
            last_scroll_h = 0
            for _ in range(scroll_rounds):
                if len(captured) >= len(targets):
                    break
                await page.evaluate("window.scrollBy(0, 860)")
                await page.wait_for_timeout(720)
                await _clean_page_overlays(page)
                got = await _scan_and_capture_visible()
                cur_scroll_h = await page.evaluate("document.body.scrollHeight")

                if got == 0 and cur_scroll_h <= last_scroll_h + 20:
                    stale_rounds += 1
                    if stale_rounds >= 3:
                        break
                else:
                    stale_rounds = 0
                last_scroll_h = cur_scroll_h
        finally:
            await browser.close()

    return captured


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
    card_mode: str = "auto",
    show_post_images: bool = True,
    max_full_card_height: Optional[int] = None,
) -> tuple[str, list[ScrapedCardRaw]]:
    """
    Cào bài gốc, chuỗi bài nối chủ tus (bỏ nếu skip_author_chain=True) và pool bình luận cấp 1 sâu & raw.
    - capture_screenshots=False (mode='scrape'): chỉ cào chữ + metadata siêu nhanh (~10s) để Muse chọn.
    - capture_screenshots=True (mode='auto_produce' / UI): chụp màn hình DOM THẬT 100% ngay trong từng nhịp cuộn!
    """
    norm_url, url_author, url_shortcode = normalize_threads_url(url)
    job_dir.mkdir(parents=True, exist_ok=True)
    excluded = set(exclude_keys or set())
    parsed_targets = parse_comment_usernames(target_usernames)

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
    screenshot_by_key: dict[str, tuple[Path, int, int]] = {}
    attachments_by_key: dict[str, list[dict]] = {}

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

            await _clean_page_overlays(page)

            target_user_set = {u for u, _ in parsed_targets}

            async def _harvest_step() -> int:
                await _expand_more_buttons(page)
                batch = await page.evaluate(_HARVEST_VISIBLE_JS)
                added = 0
                for blk in batch:
                    img_urls = blk.get("imageUrls") or []
                    if not blk.get("username") or not (blk.get("text") or img_urls or blk.get("videoUrls")):
                        continue
                    if not blk.get("text"):
                        blk["text"] = "Xem video đính kèm" if blk.get("videoUrls") else "Xem ảnh đính kèm"
                    k = comment_identity_key(blk["username"], blk.get("permalink", ""), blk["text"])
                    if k not in harvested_by_key:
                        harvested_by_key[k] = blk
                        harvest_order.append(k)
                        added += 1
                    else:
                        old = harvested_by_key[k]
                        if len(blk.get("text", "")) > len(old.get("text", "")):
                            old["text"] = blk["text"]
                        if blk.get("likesStr") and not old.get("likesStr"):
                            old["likesStr"] = blk["likesStr"]
                        if len(blk.get("videoUrls", [])) > len(old.get("videoUrls", [])):
                            old["videoUrls"] = blk["videoUrls"]
                        if len(img_urls) > len(old.get("imageUrls") or []):
                            old["imageUrls"] = img_urls

                    # Nếu bật capture_screenshots=True -> chụp DOM thật NGAY KHI PHẦN TỬ ĐANG MOUNT
                    if capture_screenshots and k not in screenshot_by_key:
                        if blk.get("isOutsideReplies"):
                            continue
                        is_op_cand = (
                            (url_shortcode and url_shortcode in (blk.get("permalink") or ""))
                            or (url_author and blk["username"] == url_author)
                            or len(harvest_order) <= 2
                        )
                        if not is_op_cand and blk.get("isNestedSubReply"):
                            continue
                        should_snap = (
                            is_op_cand
                            or (not target_user_set and len(screenshot_by_key) < comment_cap + 4)
                            or (blk["username"] in target_user_set)
                            or any(len(tu) >= 3 and (tu in blk["username"] or blk["username"] in tu) for tu in target_user_set)
                        )
                        if should_snap:
                            uid = uuid.uuid4().hex[:5]
                            snap_png = job_dir / f"dom_snap_{len(screenshot_by_key):02d}_{uid}.png"
                            role_hint = "main_post" if is_op_cand else "comment"
                            eff_mode = resolve_effective_card_mode(
                                card_mode,
                                has_preview=bool(show_post_images and bool(img_urls)),
                            )
                            dims = await _capture_dom_block_screenshot(
                                page,
                                blk["domId"],
                                snap_png,
                                role=role_hint,
                                capture_mode=eff_mode,
                                max_height=max_full_card_height,
                            )
                            if dims:
                                screenshot_by_key[k] = (snap_png, dims[0], dims[1])
                                if img_urls:
                                    att_list: list[dict] = []
                                    for j, iu in enumerate(img_urls):
                                        att_png = job_dir / f"dom_att_{len(screenshot_by_key):02d}_{j:02d}_{uid}.png"
                                        adim = await download_and_polish_image_url(iu, att_png, pw_context=context)
                                        if adim:
                                            att_list.append(
                                                {
                                                    "image_id": f"att_{len(screenshot_by_key):02d}_{j:02d}_{uid}",
                                                    "image_path": att_png,
                                                    "width": adim[0],
                                                    "height": adim[1],
                                                }
                                            )
                                    attachments_by_key[k] = att_list
                return added

            await _harvest_step()

            stale_rounds = 0
            last_scroll_h = 0
            for _ in range(effective_scroll_rounds):
                await page.evaluate("window.scrollBy(0, 900)")
                await page.wait_for_timeout(720)
                await _clean_page_overlays(page)
                newly_added = await _harvest_step()
                cur_scroll_h = await page.evaluate("document.body.scrollHeight")

                if newly_added == 0 and cur_scroll_h <= last_scroll_h + 20:
                    stale_rounds += 1
                    if stale_rounds >= 3:
                        break
                else:
                    stale_rounds = 0
                last_scroll_h = cur_scroll_h

                if not unlimited and not parsed_targets and len(harvest_order) >= comment_cap + 12:
                    break

            valid_blocks = [(k, harvested_by_key[k]) for k in harvest_order]
        finally:
            await browser.close()

    if not valid_blocks:
        raise RuntimeError(
            "Không cào được nội dung bài viết từ link Threads này (có thể bài riêng tư hoặc cần đăng nhập lại Threads)."
        )

    main_idx = 0
    if url_shortcode:
        for i, (_, b) in enumerate(valid_blocks):
            if url_shortcode in (b.get("permalink") or ""):
                main_idx = i
                break
    elif url_author:
        for i, (_, b) in enumerate(valid_blocks):
            if b["username"] == url_author:
                main_idx = i
                break

    op_username = valid_blocks[main_idx][1]["username"]
    selected_plan: list[tuple[int, str]] = [(main_idx, "main_post")]

    cursor_raw = main_idx + 1
    while cursor_raw < len(valid_blocks) and valid_blocks[cursor_raw][1]["username"] == op_username:
        if not skip_author_chain:
            selected_plan.append((cursor_raw, "author_chain"))
        cursor_raw += 1

    seen_texts = {valid_blocks[idx][1]["text"].strip() for idx, _ in selected_plan}
    candidate_comments: list[dict[str, Any]] = []

    for raw_i in range(cursor_raw, len(valid_blocks)):
        k, blk = valid_blocks[raw_i]
        if blk.get("isOutsideReplies") or blk.get("isNestedSubReply"):
            continue
        if capture_screenshots and k not in screenshot_by_key:
            continue
        txt = (blk.get("text") or "").strip()
        if not txt and not (blk.get("imageUrls") or blk.get("videoUrls")):
            continue
        if k in excluded:
            continue
        if txt in seen_texts and not (blk.get("imageUrls") or blk.get("videoUrls")):
            continue
        seen_texts.add(txt)
        excluded.add(k)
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

    cards: list[ScrapedCardRaw] = []
    for raw_i, role in selected_plan:
        k, blk = valid_blocks[raw_i]
        snap_info = screenshot_by_key.get(k)
        if capture_screenshots and not snap_info:
            continue
        likes_str = blk.get("likesStr") or ""
        cards.append(
            ScrapedCardRaw(
                card_id=f"card_{uuid.uuid4().hex[:6]}",
                role=role,
                username=blk["username"],
                display_name=blk.get("displayName") or blk["username"],
                text=blk["text"],
                likes_str=likes_str,
                likes_count=parse_engagement_count(likes_str),
                permalink=blk.get("permalink", ""),
                image_path=snap_info[0] if snap_info else None,
                image_width=snap_info[1] if snap_info else 940,
                image_height=snap_info[2] if snap_info else 360,
                image_urls=list(blk.get("imageUrls") or []),
                video_urls=list(blk.get("videoUrls") or []),
                attached_images=attachments_by_key.get(k, []),
            )
        )

    return op_username, cards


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
