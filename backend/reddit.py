"""Capture real Reddit cards, either from the page or from a supplied screenshot."""

import asyncio
import json
import os
import re
import tempfile
import time
from contextlib import asynccontextmanager
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from PIL import Image, ImageDraw, ImageFont
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeout
from playwright.async_api import async_playwright

from .config import ASSETS_DIR, AUTH_DIR, FONTS_DIR
from .scraper import ScrapedCardRaw, polish_card_image

REDDIT_STATE_FILE = AUTH_DIR / "reddit_state.json"


def has_session(cookies):
    return any(
        cookie.get("name") == "reddit_session"
        and cookie.get("value")
        and (cookie.get("expires", -1) == -1 or cookie["expires"] > time.time())
        for cookie in cookies
    )


def save_reddit_session(cookies):
    cookies = [c for c in cookies if c["domain"].lstrip(".") in {"reddit.com", "www.reddit.com"}]
    if not has_session(cookies):
        raise ValueError("Chưa đăng nhập Reddit thành công. Phiên cũ được giữ nguyên.")
    AUTH_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=AUTH_DIR, delete=False, encoding="utf-8") as f:
        json.dump({"cookies": cookies, "origins": []}, f)
    Path(f.name).replace(REDDIT_STATE_FILE)


async def launch_reddit_login():
    """Only Reddit receives credentials. Save Reddit cookies after a successful login."""
    async with async_playwright() as pw:
        try:
            browser = await pw.chromium.launch(channel="chrome", headless=False)
        except PlaywrightError:
            browser = await pw.chromium.launch(headless=False)
        try:
            context = await browser.new_context(no_viewport=True, color_scheme="light")
            page = await context.new_page()
            response = await page.goto("https://www.reddit.com/login/", wait_until="domcontentloaded")
            blocked = "Reddit chặn truy cập từ mạng này. Chưa lưu phiên đăng nhập."
            if response and response.status == 403:
                raise ValueError(blocked)
            for _ in range(180):
                await asyncio.sleep(1)
                if page.is_closed():
                    break
                if await page.get_by_text("blocked by network security", exact=False).count():
                    raise ValueError(blocked)
                cookies = await context.cookies("https://www.reddit.com/")
                if has_session(cookies):
                    save_reddit_session(cookies)
                    return {"status": "saved", "message": "Đã lưu phiên Reddit trên máy này."}
            raise ValueError("Đăng nhập chưa hoàn tất. Phiên Reddit cũ được giữ nguyên.")
        finally:
            await browser.close()


def session_state():
    if REDDIT_STATE_FILE.is_file():
        return json.loads(REDDIT_STATE_FILE.read_text(encoding="utf-8"))
    return json.loads(os.getenv("REDDIT_STATE_JSON") or "{}")


def _check_reddit_response(response):
    if response is None:
        raise ValueError("Reddit không trả về phản hồi.")
    if response.status == 403:
        raise ValueError("Reddit từ chối truy cập (HTTP 403). Có thể dùng ảnh chụp thật để render.")
    if response.status >= 400:
        raise ValueError(f"Không mở được trang Reddit (HTTP {response.status}).")


async def muse_login(renew=False):
    """Reuse a valid session on CI. Never put credentials in a Muse payload or manifest."""
    existing = session_state()
    if renew or not has_session(existing.get("cookies", [])):
        if os.getenv("CI"):
            raise ValueError(
                "CI cần GitHub Secret REDDIT_STATE_JSON còn hạn. Đăng nhập từ Su Studio trên máy."
            )
        await launch_reddit_login()
    async with async_playwright() as pw:
        browser = await _browser(pw, True)
        try:
            page = await browser.new_page(storage_state=session_state(), locale="en-US")
            response = await page.goto("https://www.reddit.com/", wait_until="domcontentloaded")
            _check_reddit_response(response)
            try:
                await page.locator(
                    'shreddit-app[logged-in], #expand-user-drawer-button, [aria-label="Expand user menu"]'
                ).first.wait_for(state="attached", timeout=15000)
            except PlaywrightTimeout as exc:
                raise ValueError("Reddit chưa xác nhận đăng nhập. Kiểm tra mạng hoặc đăng nhập lại.") from exc
        finally:
            await browser.close()
    return {"source": "reddit", "mode": "login", "logged_in": True}


async def _browser(pw, authenticated):
    if authenticated and (not os.getenv("CI") or os.getenv("DISPLAY")):
        try:
            return await pw.chromium.launch(channel="chrome", headless=False)
        except PlaywrightError:
            return await pw.chromium.launch(headless=False)
    return await pw.chromium.launch()


def post_url(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.hostname not in {
        "reddit.com",
        "www.reddit.com",
        "old.reddit.com",
        "m.reddit.com",
    } or not re.fullmatch(r"/(?:r/[\w-]+/)?comments/[a-zA-Z0-9]+(?:/[\w%-]*){0,3}", parsed.path):
        raise ValueError("Cần reddit_url dạng https://www.reddit.com/r/.../comments/id/.../")
    return f"https://www.reddit.com{parsed.path}"


@asynccontextmanager
async def reddit_page(url):
    url = post_url(url)
    storage = session_state() or None
    async with async_playwright() as pw:
        browser = await _browser(pw, bool(storage))
        try:
            page = await browser.new_page(
                storage_state=storage,
                color_scheme="light",
                device_scale_factor=2,
                viewport={"width": 492, "height": 1100},
            )
            res = await page.goto(url, wait_until="domcontentloaded", timeout=35000)
            _check_reddit_response(res)
            error = (
                "Không đọc được giao diện Reddit. Kiểm tra URL, phiên Reddit hoặc cung cấp screenshot thật."
            )
            try:
                await page.locator("shreddit-post").first.wait_for(state="visible", timeout=12000)
            except PlaywrightTimeout as exc:
                raise ValueError(error) from exc
            await page.evaluate("""() => {
                document.documentElement.classList.remove('theme-dark');
                document.documentElement.classList.add('theme-light');
            }""")
            yield page
        finally:
            await browser.close()


# Limit searches to each post/comment, never a nested reply. Retain the site's own
# typography, slots, controls, avatars and votes. No reconstructed markup.
_READ = """nodes => nodes.map((el, i) => {
    const op = el.matches('shreddit-post')
    if (!op && (el.parentElement.closest('shreddit-comment') || Number(el.getAttribute('depth')) > 0)) return
    const title = op && el.querySelector('h1, [slot="title"]')
    const body = op ? el.querySelector('[slot="text-body"] [id$="-post-rtjson-content"], [slot="text-body"]')
                    : el.querySelector('[slot="comment"], [id$="-comment-rtjson-content"]')
    const videos = new Map();
    function addVideo(url) {
        if (!url?.startsWith?.('https://')) return
        let parsed;
        try { parsed = new URL(url); } catch { return; }
        const id = parsed.pathname.split('/')[1];
        if (parsed.hostname === 'v.redd.it' && id) {
            if (!videos.has(id) || parsed.pathname.endsWith('.mp4')) videos.set(id, url);
        } else if (parsed.hostname.endsWith('.redd.it') && parsed.pathname.endsWith('.mp4')) {
            videos.set(url, url);
        }
    }
    addVideo(el.getAttribute('content-href'));
    for (const v of el.querySelectorAll('shreddit-player,reddit-video,video,video source,a[href^="https://v.redd.it/"]')) {
        if (v.closest('shreddit-post, shreddit-comment') !== el) continue;
        [v.currentSrc, v.src, v.href, v.getAttribute('src'), v.getAttribute('playback-url')].forEach(addVideo);
        try {
            const pkg = JSON.parse(v.getAttribute('packaged-media-json') || '{}');
            for (const key of ['dash', 'hls', 'mp4']) addVideo(pkg[key]?.url || pkg[key]);
        } catch { /* The post's own content-href is still usable. */ }
    }
    const text = [title,body].filter(Boolean).map(x=>x.innerText?.trim()).filter(Boolean).join('\\n')
    const author = el.getAttribute('author')
    if (!author || (!text && !videos.size) || ['[deleted]','[removed]'].includes(text)) return
    const permalink = el.getAttribute('permalink') || (op ? location.pathname : '')
    if (!permalink) return
    return {op, author, permalink, text: text || 'Xem video đính kèm', index:i,
            headline:title?.innerText?.trim() || '', body:body?.innerText?.trim() || '',
            videos:[...videos.values()], score:el.getAttribute('score'),
            subreddit:el.getAttribute('subreddit-prefixed-name') || location.pathname.split('/')[2],
            images:[...el.querySelectorAll('img[src^="https://i.redd.it/"]')]
              .filter(x=>x.closest('shreddit-post, shreddit-comment') === el).map(x=>x.src)}
}).filter(Boolean)"""

_TRANSLATE = """(el, card) => {
    const op = el.matches('shreddit-post')
    const title = op && el.querySelector('h1, [slot="title"]')
    const body = op ? el.querySelector('[slot="text-body"]')
                    : el.querySelector('[slot="comment"], [id$="-comment-rtjson-content"]')
    const saved = []
    // Reddit avatars can sit 4px outside the comment. Inset the actual DOM before
    // capturing so the browser includes those pixels. Keep the original text width.
    const style = el.getAttribute('style')
    saved.push(()=>style === null ? el.removeAttribute('style') : el.setAttribute('style', style))
    const css = getComputedStyle(el)
    const padding = ['Top','Right','Bottom','Left'].map((side, i) =>
        (parseFloat(css['padding'+side]) + (i % 2 ? 16 : 10)) + 'px')
    el.style.setProperty('padding', padding.join(' '), 'important')
    el.style.boxSizing = 'border-box'
    if (card.mode === 'replace') el.style.backgroundColor = 'white'
    function set(node, text) {
        if (!node) return
        const children = [...node.childNodes], style = node.style.cssText
        saved.push(()=>{node.replaceChildren(...children); node.style.cssText=style})
        node.textContent = text
        if (!text) node.style.display = 'none'
        else {
            node.style.whiteSpace = 'pre-wrap'
            node.style.overflowWrap = 'anywhere'
            node.style.maxHeight = 'none'
            node.style.webkitLineClamp = 'unset'
            node.style.backgroundColor = 'white'
            node.style.color = '#181C1F'
        }
    }
    for (const child of el.querySelectorAll('#comment-children, :scope > [slot^="children"], :scope > shreddit-comment')) {
        const display = child.style.display
        saved.push(()=>{child.style.display=display})
        child.style.display='none'
    }
    el.restoreCapture = () => saved.reverse().forEach(fn=>fn())
    if (card.mode === 'replace') {
        if (op && title) {
            const [first,...rest] = card.text.split('\\n')
            set(title, body ? first : card.text)
            if (body) set(body.querySelector('[id$="-post-rtjson-content"]') || body, rest.join('\\n'))
        } else if (body) set(body.querySelector('p:only-child, [id$="-post-rtjson-content"]') || body,card.text)
        else throw new Error('Không tìm thấy vùng chữ Reddit.')
    }
    // A tall embedded player can squeeze the text below the minimum readable width.
    // Only collapse it for a separate playback, and restore it after the screenshot.
    if (card.maxRatio && el.offsetHeight > el.offsetWidth * card.maxRatio) {
        const wrappers = new Set();
        for (const player of el.querySelectorAll('shreddit-player, reddit-video, video')) {
            if (player.closest('shreddit-post, shreddit-comment') !== el) continue;
            const wrapper = player.closest('[slot="post-media-container"], [slot="media"]') || player;
            if (!el.contains(wrapper) || (title && wrapper.contains(title)) || (body && wrapper.contains(body))) continue;
            wrappers.add(wrapper);
        }
        for (const wrapper of wrappers) {
            const style = wrapper.style.cssText;
            saved.push(()=>{wrapper.style.cssText=style});
            wrapper.style.setProperty('display', 'none', 'important');
        }
    }
}"""


async def _collect(page, limit, rounds, targets=None):
    pool = {}
    for _ in range(rounds):
        await page.wait_for_timeout(500)
        entries = await page.locator("shreddit-post, shreddit-comment").evaluate_all(_READ)
        for entry in entries:
            pool[entry["permalink"]] = entry
        if targets and all(_find(list(pool.values()), s) for s in targets):
            break
        if not targets and len(pool) >= limit + 1:
            break
        await page.mouse.wheel(0, 960)
    if not any(c["op"] for c in pool.values()):
        raise ValueError("Không tìm thấy bài gốc trên Reddit.")
    return list(pool.values())[: limit + 1]


async def scrape_reddit(url: str, limit: int, rounds: int) -> tuple[str, list[ScrapedCardRaw]]:
    async with reddit_page(url) as page:
        pool = await _collect(page, limit or 150, rounds)
    cards = [
        ScrapedCardRaw(
            card_id=f"reddit_{i}",
            role="main_post" if c["op"] else "comment",
            username=c["author"],
            display_name=c["author"],
            text=c["text"],
            permalink=c["permalink"],
            likes_count=int(c["score"] or 0),
            likes_str=c["score"] or "",
            image_urls=c["images"],
            video_urls=c.get("videos", []),
            headline=c["headline"],
            body=c["body"],
        )
        for i, c in enumerate(pool)
    ]
    return pool[0]["subreddit"], cards


def _find(pool, spec):
    candidates = [c for c in pool if c["op"] == (spec["role"] == "main_post")]
    if spec["permalink"]:
        key = urlsplit(spec["permalink"]).path.rstrip("/")
        candidates = [c for c in candidates if urlsplit(c["permalink"]).path.rstrip("/") == key]
    if spec["username"]:
        candidates = [c for c in candidates if c["author"].casefold() == spec["username"].casefold()]
    if not spec["permalink"] and spec["match_text"]:
        candidates = [c for c in candidates if spec["match_text"].casefold() in c["text"].casefold()]
    return candidates[0] if len(candidates) == 1 else None


def prepare_reddit_cards(cfg: dict, cards: list) -> list[dict]:
    result = []
    for i, card in enumerate(cards):
        if not isinstance(card, dict):
            raise TypeError(f"cards[{i}] phải là object.")
        mode = card.get("text_mode", cfg.get("text_mode", "auto"))
        translation = str(card.get("translation") or card.get("display_text") or "").strip()
        if mode not in {"auto", "original", "replace"} or (mode == "replace" and not translation):
            raise ValueError(f"cards[{i}] cần text_mode hợp lệ và translation nếu chọn replace.")
        replace = mode != "original" and bool(translation)
        username = str(card.get("username") or "").removeprefix("u/")
        screenshot = card.get("screenshot") or cfg.get("screenshot")
        if screenshot and not (username and card.get("text")):
            raise ValueError(f"Ảnh chụp cards[{i}] cần username và text gốc.")
        result.append(
            {
                **card,
                "username": username,
                "screenshot": screenshot,
                "subreddit": card.get("subreddit") or cfg.get("subreddit", ""),
                "display_text": translation if replace else "",
                "text_mode": "replace" if replace else "original",
                "tts_text": card.get("tts_text")
                or card.get("clean_tts_text")
                or (translation if replace else ""),
            }
        )
    return result


async def _read_screenshot(src):
    if not isinstance(src, str):
        raise TypeError("screenshot phải là URL hoặc tên tệp.")
    url = urlsplit(src)
    if url.scheme == "https" and url.netloc in {"img.buzzfeed.com", "i.redd.it", "preview.redd.it"}:
        async with httpx.AsyncClient(timeout=20) as client:
            res = await client.get(src)
            res.raise_for_status()
            data = res.content
    else:
        root = ASSETS_DIR / "reddit"
        path = (root / src).resolve()
        if path.parent != root or path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
            raise ValueError("Dùng tên ảnh trong assets/reddit hoặc URL ảnh Reddit được hỗ trợ.")
        data = path.read_bytes()
    with Image.open(BytesIO(data)) as img:
        if img.width * img.height > 20000000:
            raise ValueError("Ảnh Reddit quá lớn.")
        return img.convert("RGB")


def _box(raw, size):
    if not isinstance(raw, list) or len(raw) != 4 or not all(isinstance(n, int) for n in raw):
        raise ValueError("Vùng ảnh phải là [left, top, right, bottom] theo pixel.")
    l, t, r, b = raw
    if not (0 <= l < r <= size[0] and 0 <= t < b <= size[1]):
        raise ValueError("Vùng chữ/cắt ảnh nằm ngoài ảnh Reddit.")
    return l, t, r, b


def _paint_translation(img, card, op):
    """Fit the native text slot. Sample its paper colour so no rectangle edge is visible."""
    l, t, r, b = _box(card.get("text_box"), img.size)
    face = "Bold" if op else "Regular"
    candidates = [
        Path("/System/Library/Fonts/Supplemental") / ("Arial Bold.ttf" if op else "Arial.ttf"),
        Path(f"/usr/share/fonts/truetype/noto/NotoSans-{face}.ttf"),
        FONTS_DIR / "BeVietnamPro-ExtraBold.ttf",
    ]
    path = next(p for p in candidates if p.exists())
    d = ImageDraw.Draw(img)
    for size in range(
        min(160, int(card.get("font_size", round(img.width * (0.055 if op else 0.047))))),
        max(10, round(img.width * 0.029)) - 1,
        -1,
    ):
        f = ImageFont.truetype(str(path), size)
        lines = [""]
        for word in card["display_text"].split():
            candidate = (lines[-1] + " " + word).strip()
            if f.getlength(candidate) > r - l:
                lines.append(word)
            else:
                lines[-1] = candidate
        text = "\n".join(lines)
        spacing = round(size * 0.18)
        x0, y0, x1, y1 = d.multiline_textbbox((0, 0), text, font=f, spacing=spacing)
        if x1 - x0 <= r - l and y1 - y0 <= b - t:
            bg = img.getpixel((l, t))
            if min(bg) < 210:
                raise ValueError("Chọn text_box trên nền sáng đồng màu, có lề trống.")
            d.rectangle((l, t, r - 1, b - 1), fill=bg)
            d.multiline_text(
                (l - x0, t + (b - t - y1 + y0) // 2 - y0), text, font=f, fill="#121415", spacing=spacing
            )
            return
    raise ValueError("Bản dịch quá dài cho text_box, Muse hãy rút ngắn hoặc tách thẻ.")


def _snapshot(img, path, spec, max_height):
    width = min(940, int((max_height - 56) * img.width / img.height))
    if width < 610:
        raise ValueError("Thẻ Reddit quá cao. Hãy tách thẻ hoặc rút ngắn bản dịch.")
    raw = path.with_suffix(".raw.png")
    img.save(raw)
    w, h = polish_card_image(raw, path, target_width=width)
    raw.unlink()
    card = spec["reddit"]
    return {
        "image_width": w,
        "image_height": h,
        "image_path": path,
        "raw_text": card["text"],
        "likes_count": int(card.get("likes_count") or 0),
        "likes_str": card.get("likes_str") or "",
    }


async def render_reddit_cards(specs, job_dir, max_height, url, rounds):
    snapshots = {}
    images = {}
    live = {}
    for i, spec in enumerate(specs):
        card = spec["reddit"]
        src = card["screenshot"]
        if not src:
            live[i] = spec
            continue
        if src not in images:
            images[src] = await _read_screenshot(src)
        img = images[src].copy()
        if card.get("crop") is not None:
            img = img.crop(_box(card["crop"], img.size))
        if card["text_mode"] == "replace":
            _paint_translation(img, card, spec["role"] == "main_post")
        else:
            card["display_text"] = card["text"]
        snapshots[i] = _snapshot(img, job_dir / f"reddit_{i}.png", spec, max_height)
    if live:
        async with reddit_page(url) as page:
            pool = await _collect(page, 150, rounds, live.values())
            for i, spec in live.items():
                c = _find(pool, spec)
                if not c:
                    raise ValueError(f"Không khớp duy nhất cards[{i}]. Kiểm tra permalink trong manifest.")
                card = spec["reddit"]
                card.update(
                    text=c["text"], subreddit=c["subreddit"], likes_count=c["score"], likes_str=c["score"]
                )
                if card["text_mode"] == "original":
                    card["display_text"] = c["text"]
                spec.update(username=c["author"], display_name=c["author"], permalink=c["permalink"])
                node = page.locator("shreddit-post, shreddit-comment").nth(c["index"])
                await node.scroll_into_view_if_needed()
                if await node.get_attribute("permalink") != c["permalink"] and not c["op"]:
                    raise ValueError("Thứ tự comment Reddit vừa thay đổi, hãy chạy lại.")
                try:
                    await page.evaluate("document.fonts.ready")
                    play_video = any(m.type == "video" and m.play_mode != "skip" for m in spec.get("media") or [])
                    await node.evaluate(_TRANSLATE, {
                        "mode": card["text_mode"], "text": card["display_text"],
                        "maxRatio": (max_height - 56) / 610 if play_video else None,
                    })
                    # Vote/reply controls hydrate lazily once Reddit sees the row.
                    await node.evaluate("el => el.scrollIntoView({block:'center', behavior:'instant'})")
                    if not c["op"]:
                        row = node.locator("shreddit-comment-action-row").first
                        if await row.count():
                            try:
                                await row.locator("button").first.wait_for(state="visible", timeout=1800)
                            except PlaywrightTimeout:
                                pass  # Some locked comments have no interactive actions.
                    png = await node.screenshot(animations="disabled")
                finally:
                    await node.evaluate("el=>el.restoreCapture?.()")
                snapshots[i] = _snapshot(
                    Image.open(BytesIO(png)), job_dir / f"reddit_{i}.png", spec, max_height
                )
                snapshots[i]["scraped_image_urls"] = c["images"]
                snapshots[i]["scraped_video_urls"] = c.get("videos", [])
    return snapshots
