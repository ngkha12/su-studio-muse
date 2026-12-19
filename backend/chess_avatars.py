"""Resolve public player pictures before Chromium starts drawing any frames."""
import asyncio
import base64
import io
import re
from urllib.parse import quote, urlsplit

import httpx
from PIL import Image

USER_AGENT = "SuStudio/1.0 (https://github.com/ngkha12/su-studio-muse)"
HANDLE = re.compile(r"[a-zA-Z0-9_-]{2,40}")
IMAGE_HOSTS = {
    "images.chesscomfiles.com", "images.chess.com", "lichess1.org", "lichess.org",
    "upload.wikimedia.org", "thumb.wikimedia.org",
}
GENERIC = {"trắng", "đen", "bên trắng", "bên đen", "white", "black", "player", "anonymous", "?"}


async def _json(client, url, **params):
    response = await client.get(url, params=params)
    response.raise_for_status()
    return response.json()


async def _image(client, url):
    # Never open editor-supplied URLs or follow arbitrary redirects from a profile.
    for _ in range(3):
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.netloc not in IMAGE_HOSTS:
            raise ValueError("Unexpected image host")
        async with client.stream("GET", url) as response:
            if response.is_redirect:
                url = str(response.url.join(response.headers["location"]))
                continue
            response.raise_for_status()
            buf = bytearray()
            async for part in response.aiter_bytes(65536):
                buf.extend(part)
                if len(buf) > 3 * 1024 * 1024:
                    raise ValueError("Oversized avatar")
        with Image.open(io.BytesIO(buf), formats=["PNG", "JPEG", "WEBP", "GIF"]) as im:
            if im.width * im.height > 8_000_000:
                raise ValueError("Oversized avatar")
            # Decode only the first frame, with no animation or external references.
            photo = im.convert("RGBA")
            photo.thumbnail((320, 320))
            out = io.BytesIO()
            photo.save(out, "PNG")
            return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()
    raise ValueError("Too many avatar redirects")


async def _wiki(client, name, *, explicit=False):
    if not name or any(c in name for c in "|:#/"):
        return None
    res = await _json(client, "https://en.wikipedia.org/w/api.php", action="query",
                      format="json", formatversion=2, redirects=1, titles=name,
                      prop="pageimages|extracts", exintro=1, explaintext=1, exchars=450,
                      piprop="thumbnail|name", pithumbsize=250)
    page = res["query"]["pages"][0]
    if not explicit and not re.search(r"\bchess\b", page.get("extract", ""), re.I):
        return None
    url = page["thumbnail"]["source"]
    credit = "https://commons.wikimedia.org/wiki/File:" + quote(page["pageimage"])
    return await _image(client, url), {"source": "wikimedia", "url": credit}


async def _profile(client, source, name):
    if source == "wikimedia":
        return await _wiki(client, name, explicit=True)
    if not HANDLE.fullmatch(name):
        return None
    if source == "chess.com":
        data = await _json(client, "https://api.chess.com/pub/player/" + name.lower())
        url = "https://www.chess.com/member/" + name.lower()
        if data.get("avatar"):
            return await _image(client, data["avatar"]), {"source": source, "url": url}
        real_name = data.get("name")
    else:
        data = await _json(client, "https://lichess.org/api/user/" + name)
        url = "https://lichess.org/@/" + name
        profile = data.get("profile") or {}
        real_name = profile.get("realName") or " ".join(filter(None, [
            profile.get("firstName"), profile.get("lastName")]))
        if data.get("avatar"):
            return await _image(client, data["avatar"]), {"source": source, "url": url}
    if real_name and " " in real_name:
        picture = await _try(_wiki(client, real_name))
        if picture:
            return picture
    flair = data.get("flair")
    if source == "lichess" and flair and re.fullmatch(r"[a-z0-9.-]{1,100}", flair):
        image = await _image(client, f"https://lichess1.org/assets/flair/img/{flair}.webp")
        return image, {"source": "lichess_flair", "url": url}
    return None


async def _try(request):
    try:
        return await request
    except (httpx.HTTPError, ValueError, OSError, KeyError, IndexError, TypeError,
            AttributeError, Image.DecompressionBombError):
        return None


async def _resolve(client, spec, name, site):
    if spec == "none":
        return None
    if spec != "auto":
        source, _, handle = spec.partition(":")
        return await _try(_profile(client, source, handle.strip()))
    name = name.strip().lstrip("@")
    if not name or name.casefold() in GENERIC:
        return None
    if "," in name:
        last, first = name.split(",", 1)
        name = f"{first.strip()} {last.strip()}"
    if " " in name:
        return await _try(_wiki(client, name))
    # Do not silently substitute a different account from another platform.
    if "lichess.org" in site:
        sources = ["lichess"]
    elif "chess.com" in site:
        sources = ["chess.com"]
    else:
        sources = ["chess.com", "lichess"]
    for source in sources:
        result = await _try(_profile(client, source, name))
        if result:
            return result
    return None


async def player_avatars(story, names, site="", transport=None):
    images, credits = {}, {}
    if not story.show_avatars:
        return images, credits
    async with httpx.AsyncClient(headers={"User-Agent": USER_AGENT}, timeout=4,
                                 transport=transport) as client:
        for side, spec in (("w", story.white_avatar), ("b", story.black_avatar)):
            try:
                result = await asyncio.wait_for(
                    _resolve(client, spec, names[side], site.lower()), timeout=7)
            except asyncio.TimeoutError:
                result = None
            if result:
                images[side], credits[side] = result
    return images, credits
