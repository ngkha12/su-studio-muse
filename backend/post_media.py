"""Attachments for a single social post. Never persist expiring video URLs in manifests."""
import asyncio
import hashlib
import io
import json
import math
import os
import re
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

import httpx
from PIL import Image, ImageDraw, ImageFont

from .attachment_style import MAX_CONTENT
from .asset_manager import to_media_url, to_rel_path
from .config import ASSETS_DIR, BASE_DIR, FFMPEG_BIN, FFPROBE_BIN, JOBS_DIR, VIDEO_EXTS
from .models import AttachedVideo, MediaSpec

CDNS = ("cdninstagram.com", "fbcdn.net", "threads.com", "threads.net", "redd.it", "redditmedia.com")


def _validate(url):
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if (parsed.scheme != "https" or parsed.netloc != host or
            not any(host == domain or host.endswith("." + domain) for domain in CDNS)):
        raise ValueError("Video cần URL HTTPS từ CDN Threads/Reddit hoặc tên tệp trong assets/videos.")


async def _fetch(client, url, path=None):
    for _ in range(5):
        _validate(url)
        async with client.stream("GET", url) as res:
            if res.is_redirect:
                url = urljoin(url, res.headers["location"])
                continue
            res.raise_for_status()
            limit = 512 * 1024**2 if path else 1024**2
            with (path.open("wb") if path else io.BytesIO()) as target:
                async for chunk in res.aiter_bytes(65536):
                    if target.tell() + len(chunk) > limit:
                        raise ValueError("Tệp video hoặc manifest quá lớn.")
                    target.write(chunk)
                if not path:
                    return target.getvalue()
            return
    raise ValueError("Quá nhiều chuyển hướng khi tải video.")


def _tracks(xml, base):
    """Reddit DASH commonly serves one MP4 per representation, including separate audio."""
    if b"<!DOCTYPE" in xml:
        raise ValueError("Manifest DASH không hợp lệ.")
    root = ElementTree.fromstring(xml)
    tracks = {"video": [], "audio": []}
    for group in root.findall(".//{*}AdaptationSet"):
        for item in group.findall("{*}Representation"):
            kind = (item.get("mimeType") or group.get("mimeType") or group.get("contentType", "")).split("/")[0]
            path = item.findtext("{*}BaseURL")
            if kind in tracks and path and not item.findall("{*}SegmentTemplate"):
                url = urljoin(base, path.strip())
                _validate(url)
                tracks[kind].append((int(item.get("bandwidth", 0)), url))
    return [max(options)[1] if options else None for options in tracks.values()]


def _run(args, timeout=180):
    result = subprocess.run(args, capture_output=True, timeout=timeout)
    if result.returncode:
        raise ValueError("FFmpeg không đọc được video đính kèm. Hãy kiểm tra nguồn hoặc chọn video khác.")
    return result.stdout


def probe(path):
    info = json.loads(_run([FFPROBE_BIN, "-v", "error", "-protocol_whitelist", "file",
                            "-format_whitelist", "mov,matroska,webm", "-show_streams",
                            "-show_format", "-of", "json", str(path)], 20))
    video = next((s for s in info["streams"] if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    if not video:
        raise ValueError("Nguồn không chứa hình ảnh video.")
    duration = float(video.get("duration") or info["format"].get("duration") or 0)
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Không đọc được thời lượng video.")
    return dict(width=video["width"], height=video["height"], duration=duration,
                has_audio=any(s["codec_type"] == "audio" for s in info["streams"]))


async def source_file(src, folder):
    if not src:
        raise ValueError("Thiếu nguồn video. Hãy cung cấp media[].url.")
    if Path(src).name == src:
        root = (ASSETS_DIR / "videos").resolve()
        path = (root / src).resolve()
        if path.parent != root or path.suffix.lower() not in VIDEO_EXTS or not path.is_file():
            raise ValueError("Không có tệp video này trong assets/videos.")
        return path
    _validate(src)
    folder.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(src.encode()).hexdigest()[:20]
    dest = folder / f"media_{key}.mp4"
    if dest.exists():
        return dest
    tmp = dest.with_suffix(".part")
    audio = folder / f"audio_{key}.m4a"
    try:
        async with httpx.AsyncClient(timeout=25) as client:
            video_url, audio_url = src, None
            parts = urlsplit(src)
            match = re.match(r"^/([a-zA-Z0-9_-]+)(?:/|$)", parts.path)
            if parts.hostname == "v.redd.it" and match:
                base = f"https://v.redd.it/{match[1]}/"
                try:
                    vid, audio_url = _tracks(await _fetch(client, base + "DASHPlaylist.mpd"), base)
                    video_url = vid or src
                except (httpx.HTTPError, ElementTree.ParseError, ValueError):
                    if not parts.path.endswith(".mp4"):
                        raise ValueError("Không tải được DASH của Reddit.") from None
            await _fetch(client, video_url, tmp)
            meta = await asyncio.to_thread(probe, tmp)
            if audio_url and not meta["has_audio"]:
                await _fetch(client, audio_url, audio)
                joined = folder / f"joined_{key}.mp4"
                await asyncio.to_thread(_run, [FFMPEG_BIN, "-loglevel", "error", "-y",
                    "-protocol_whitelist", "file", "-f", "mov", "-i", str(tmp),
                    "-protocol_whitelist", "file", "-f", "mov", "-i", str(audio),
                    "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", str(joined)])
                joined.replace(dest)
            else:
                tmp.replace(dest)
            return dest
    except httpx.HTTPError:
        raise ValueError("Không tải được video. Hãy quét lại bài hoặc cung cấp tệp video.") from None
    finally:
        tmp.unlink(missing_ok=True)
        audio.unlink(missing_ok=True)


def contact_sheet(path, duration, folder, name):
    frames = []
    times = [duration * i / 6 for i in range(6)]
    for pos in times:
        raw = _run([FFMPEG_BIN, "-loglevel", "error", "-ss", str(pos), "-i", str(path),
                    "-frames:v", "1", "-vf", "scale=300:178:force_original_aspect_ratio=decrease",
                    "-f", "image2pipe", "-c:v", "png", "-"], 30)
        if raw:
            frames.append((pos, Image.open(io.BytesIO(raw)).convert("RGB")))
    if not frames:
        raise ValueError("Không lấy được khung hình.")
    sheet = Image.new("RGB", (936, 432), "#14161a")
    pen = ImageDraw.Draw(sheet)
    for i, (sec, frame) in enumerate(frames):
        x, y = i % 3 * 312, i // 3 * 216
        sheet.paste(frame, (x + (312-frame.width)//2, y + (180-frame.height)//2))
        pen.text((x + 10, y + 182), f"{sec:.2f}s", font=ImageFont.load_default(size=18), fill="#ffffff")
    result = {}
    for key, image in (("thumbnail", frames[0][1]), ("contact_sheet", sheet)):
        run_id = os.environ.get("GITHUB_RUN_ID")
        filename = f"{name}_{key}" + (f"_{run_id}" if run_id else "") + ".jpg"
        output = folder / filename
        image.save(output, quality=87)
        if run_id and os.environ.get("GITHUB_REPOSITORY"):
            repo = os.environ["GITHUB_REPOSITORY"]
            result[key] = f"https://github.com/{repo}/releases/download/muse-renders/{filename}"
        else:
            result[key] = to_media_url(output) if JOBS_DIR.resolve() in output.resolve().parents else filename
    return result


async def inspect_videos(cards, folder, out_dir, previews=True):
    for i, card in enumerate(cards):
        for j, src in enumerate(card.video_urls):
            entry = {"type": "video", "index": j, "id": f"{card.card_id}_v{j}"}
            card.videos.append(entry)
            if not previews:
                continue
            try:
                folder.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(dir=folder) as tmp:
                    file = await source_file(src, Path(tmp))
                    entry.update(await asyncio.to_thread(probe, file))
                    entry.update(await asyncio.to_thread(contact_sheet, file, entry["duration"], out_dir,
                                                         f"post_{i}_v{j}"))
            except (ValueError, OSError, subprocess.TimeoutExpired):
                entry["preview_error"] = "Chưa lấy được video hoặc ảnh xem trước."


async def video_attachment(spec: MediaSpec, src, folder, media_id, voice, speed):
    path = await source_file(src, folder)
    meta = await asyncio.to_thread(probe, path)
    start = spec.start_time or 0
    end = spec.end_time if spec.end_time is not None else meta["duration"]
    if not 0 <= start < end <= meta["duration"] + 0.001:
        raise ValueError(f"{media_id}: khoảng cắt phải nằm trong 0–{meta['duration']:.3f} giây.")
    length = (end - start) / spec.playback_speed
    if length < 1 / 30:
        raise ValueError(f"{media_id}: đoạn video ngắn hơn một khung hình.")
    return AttachedVideo(media_id=media_id, path=to_rel_path(path),
                         source_duration=meta.pop("duration"), **meta,
                         start_time=start, end_time=end, playback_speed=spec.playback_speed,
                         duration=spec.duration or (length * 2 if spec.loop else length),
                         original_volume=spec.original_volume, bgm_volume=spec.bgm_volume,
                         fit=spec.fit, scale=spec.scale, loop=spec.loop, transition=spec.transition,
                         tts_text=spec.tts_text, subtitle_text=spec.subtitle_text,
                         voice_id=voice, voice_speed_sps=speed, sfx=spec.sfx)


def prepare_clip(attachment, work):
    """Cut once in source time, retime both streams, then loop only the selected interval."""
    att = attachment
    source = (BASE_DIR / att.path).resolve()
    if not source.is_relative_to(BASE_DIR) or source.suffix.lower() not in VIDEO_EXTS:
        raise ValueError("Đường dẫn video đính kèm không hợp lệ.")
    if not 0 <= att.start_time < att.end_time <= att.source_duration + .001:
        raise ValueError("Khoảng cắt video không hợp lệ.")
    video = work / f"{att.media_id}.mp4"
    audio = work / f"{att.media_id}.wav" if att.has_audio and att.original_volume else None
    speed = att.playback_speed
    width, height = (1080, 1920) if att.fit == "cover" else MAX_CONTENT
    if att.fit == "original":
        width, height = min(width, att.width), min(height, att.height)
    w, h = [max(2, int(n * att.scale / 2) * 2) for n in (width, height)]
    fit = "increase" if att.fit == "cover" else "decrease"
    vf = (f"setpts=(PTS-STARTPTS)/{speed},fps=30,"
          f"scale={w}:{h}:force_original_aspect_ratio={fit}:force_divisible_by=2,setsar=1")
    if att.fit == "cover":
        vf += f",crop={w}:{h}"
    args = [FFMPEG_BIN, "-loglevel", "error", "-y", "-protocol_whitelist", "file",
            "-format_whitelist", "mov,matroska,webm", "-ss", str(att.start_time),
            "-t", str(att.end_time - att.start_time), "-i", str(source),
            "-map", "0:v:0", "-vf", vf, "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-preset", "veryfast", "-crf", "17", str(video)]
    if audio:
        args.extend(["-map", "0:a:0", "-vn", "-af", f"atempo={speed}",
                     "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(audio)])
    _run(args, timeout=360)
    return video, audio, probe(video)["duration"]
