"""Quản lý kho tài nguyên (Video nền Việt Nam, SFX biểu cảm, Nhạc nền Việt) và công cụ tải tự động."""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any, Optional

import httpx
from bs4 import BeautifulSoup

from .config import (
    AUDIO_EXTS,
    BACKGROUND_CATEGORIES,
    BACKGROUND_SEARCH_QUERIES,
    BACKGROUNDS_DIR,
    BASE_DIR,
    BGM_DIR,
    EMOTION_LABELS_VI,
    FFMPEG_BIN,
    FFPROBE_BIN,
    SFX_DIR,
    SFX_MEMES_DIR,
    SFX_TRANSITIONS_DIR,
    VIDEO_EXTS,
    YTDLP_BIN,
    ensure_directories,
)

# Bộ từ khóa SFX biểu cảm Việt & quốc tế từ Myinstants
STARTER_MEME_QUERIES: list[tuple[str, str, str]] = [
    ("vine boom", "shock", "vine_boom"),
    ("oh my god meme", "shock", "omg_wow"),
    ("ối dồi ôi", "shock", "oi_zoi_oi"),
    ("fahhh", "shock", "fahhh"),
    ("troi oi cuu toi", "shock", "troi_oi"),
    ("cai quan que gi vay", "shock", "cai_quan_que"),
    ("cai gi day", "confused", "cai_gi_day"),
    ("ao that day", "confused", "ao_that_day"),
    ("con cai nit", "sarcasm", "con_cai_nit"),
    ("troi oi khoan haha", "laugh", "troi_oi_khoan_haha"),
    ("a chet chi linda", "fear", "chet_chi_linda"),
    ("what the hell meme", "shock", "what_the_hell"),
    ("dun dun dun", "shock", "dun_dun_dun"),
    ("nani what", "shock", "nani"),
    ("duck quack", "laugh", "quack"),
    ("wheeze laugh", "laugh", "wheeze_laugh"),
    ("laugh meme", "laugh", "laugh_meme"),
    ("ba dum tss", "laugh", "drum_sting"),
    ("happy happy happy cat", "happy", "happy_cat"),
    ("yippee", "happy", "yippee"),
    ("airhorn", "happy", "airhorn"),
    ("cricket sound", "sarcasm", "cricket"),
    ("crow sound effect", "sarcasm", "crow_caw"),
    ("sad violin", "sad", "sad_violin"),
    ("spongebob fail", "sad", "spongebob_fail"),
    ("emotional damage", "angry", "emotional_damage"),
    ("slap sound effect", "angry", "slap"),
    ("bonk", "angry", "bonk"),
    ("metal pipe clang", "angry", "metal_pipe"),
    ("bruh", "cringe", "bruh"),
    ("record scratch clean", "cringe", "record_scratch"),
    ("roblox oof", "cringe", "oof"),
    ("windows xp error", "cringe", "windows_xp_error"),
    ("fart reverb", "cringe", "fart_reverb"),
    ("anime wow", "approve", "anime_wow"),
    ("lets go meme", "approve", "lets_go"),
    ("sheesh meme", "approve", "sheesh"),
    ("huh cat", "confused", "huh_cat"),
    ("among us", "confused", "among_us"),
    ("directed by robert b weide", "fear", "robert_weide"),
    ("to be continued meme", "fear", "to_be_continued"),
]

STARTER_TRANSITION_QUERIES: list[tuple[str, str]] = [
    ("duck quack", "quack"),
    ("bonk", "bonk"),
    ("slap sound effect", "slap"),
    ("vine boom", "boom_short"),
]

BACKGROUND_TASKS: dict[str, dict[str, Any]] = {}


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_\-\.]+", "_", name.strip().lower())
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    return cleaned or f"file_{uuid.uuid4().hex[:6]}"


def to_media_url(path: Path) -> str:
    rel = path.resolve().relative_to(BASE_DIR.resolve())
    return "/media/" + rel.as_posix()


def to_rel_path(path: Path) -> str:
    return path.resolve().relative_to(BASE_DIR.resolve()).as_posix()


def probe_media_info(path: Path) -> dict[str, Any]:
    """Đọc thông tin độ dài, kích thước, và có track âm thanh hay không bằng ffprobe."""
    cmd = [
        FFPROBE_BIN,
        "-v", "error",
        "-show_entries", "stream=codec_type,width,height",
        "-show_entries", "format=duration",
        "-of", "json",
        str(path),
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=15)
        data = json.loads(res.stdout or "{}")
        streams = data.get("streams", [])
        fmt = data.get("format", {})
        has_audio = any(s.get("codec_type") == "audio" for s in streams)
        video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
        return {
            "duration": float(fmt.get("duration") or 0.0),
            "has_audio": has_audio,
            "width": int(video_stream.get("width", 0)) if video_stream else 0,
            "height": int(video_stream.get("height", 0)) if video_stream else 0,
        }
    except Exception:
        return {"duration": 0.0, "has_audio": False, "width": 0, "height": 0}


def _generate_transition_sfx(target_dir: Path) -> None:
    """Tạo bộ âm thanh chuyển cảnh UI sạch bằng FFmpeg nếu chưa có."""
    specs = {
        "pop.wav": "aevalsrc=0.5*sin(2*PI*520*t*exp(-12*t))*exp(-14*t):s=44100:d=0.18",
        "whoosh.wav": "anoisesrc=color=pink:r=44100:d=0.28,bandpass=f=900:width_type=h:w=700,afade=t=in:st=0:d=0.06,afade=t=out:st=0.12:d=0.16",
        "ding.wav": "aevalsrc=0.4*sin(2*PI*1180*t)*exp(-7*t)+0.25*sin(2*PI*1770*t)*exp(-9*t):s=44100:d=0.38",
        "boing.wav": "aevalsrc=0.45*sin(2*PI*(320+260*t)*t)*exp(-6*t):s=44100:d=0.30",
        "shutter.wav": "aevalsrc='0.45*sin(2*PI*1850*t)*exp(-48*t)+0.35*sin(2*PI*920*(t-0.065))*gt(t,0.065)*exp(-42*max(0,t-0.065))':s=44100:d=0.22",
    }
    for fname, filter_expr in specs.items():
        out_path = target_dir / fname
        if out_path.exists():
            continue
        cmd = [
            FFMPEG_BIN, "-y", "-f", "lavfi", "-i", filter_expr,
            "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", str(out_path),
        ]
        subprocess.run(cmd, capture_output=True, check=False)


def ensure_starter_assets() -> None:
    ensure_directories()
    _generate_transition_sfx(SFX_TRANSITIONS_DIR)


async def search_myinstants(query: str, limit: int = 12) -> list[dict[str, str]]:
    url = "https://www.myinstants.com/en/search/"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        )
    }
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
        resp = await client.get(url, params={"name": query}, headers=headers)
        resp.raise_for_status()

    soup = BeautifulSoup(resp.text, "html.parser")
    results: list[dict[str, str]] = []
    seen_urls: set[str] = set()

    for instant in soup.select(".instant"):
        btn = instant.select_one("button.small-button")
        link = instant.select_one("a.instant-link")
        if not btn:
            continue
        onclick = btn.get("onclick", "")
        match = re.search(r"play\('([^']+\.mp3)'", onclick)
        if not match:
            continue
        rel_mp3 = match.group(1)
        full_mp3 = rel_mp3 if rel_mp3.startswith("http") else f"https://www.myinstants.com{rel_mp3}"
        if full_mp3 in seen_urls:
            continue
        seen_urls.add(full_mp3)
        title = link.get_text(strip=True) if link else Path(rel_mp3).stem
        results.append({"title": title, "mp3_url": full_mp3})
        if len(results) >= limit:
            break

    return results


async def import_myinstants_sound(
    mp3_url: str,
    title: str,
    target_type: str = "sfx_meme",
    emotion: Optional[str] = None,
) -> Path:
    ensure_directories()
    headers = {"User-Agent": "Mozilla/5.0"}
    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
        resp = await client.get(mp3_url, headers=headers)
        resp.raise_for_status()

    safe_name = sanitize_filename(title)
    dest_dir = SFX_TRANSITIONS_DIR if target_type == "sfx_transition" else SFX_MEMES_DIR
    prefix = f"{emotion}__" if (dest_dir == SFX_MEMES_DIR and emotion) else ""
    out_path = dest_dir / f"{prefix}{safe_name}.mp3"
    out_path.write_bytes(resp.content)
    return out_path


async def download_starter_meme_sfx() -> list[dict[str, str]]:
    ensure_directories()
    downloaded: list[dict[str, str]] = []
    headers = {"User-Agent": "Mozilla/5.0"}

    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
        for query, emotion, filename_prefix in STARTER_MEME_QUERIES:
            target = SFX_MEMES_DIR / f"{emotion}__{filename_prefix}.mp3"
            if target.exists():
                downloaded.append({"title": filename_prefix, "emotion": emotion, "status": "existed"})
                continue
            try:
                items = await search_myinstants(query, limit=1)
                if not items:
                    downloaded.append({"title": filename_prefix, "emotion": emotion, "status": "not_found"})
                    continue
                resp = await client.get(items[0]["mp3_url"], headers=headers)
                resp.raise_for_status()
                target.write_bytes(resp.content)
                downloaded.append(
                    {
                        "title": items[0]["title"],
                        "emotion": emotion,
                        "status": "downloaded",
                        "url": to_media_url(target),
                    }
                )
            except Exception as exc:
                downloaded.append({"title": filename_prefix, "emotion": emotion, "status": f"error: {exc}"})

        for query, stem in STARTER_TRANSITION_QUERIES:
            target = SFX_TRANSITIONS_DIR / f"{stem}.mp3"
            if target.exists():
                continue
            try:
                items = await search_myinstants(query, limit=1)
                if items:
                    resp = await client.get(items[0]["mp3_url"], headers=headers)
                    resp.raise_for_status()
                    target.write_bytes(resp.content)
            except Exception:
                continue

    return downloaded


def bgm_paths(*, include_social: bool = True) -> list[Path]:
    """Common tracks plus the opt-in Threads/Reddit library, excluding other score groups."""
    folders = (BGM_DIR, BGM_DIR / "social") if include_social else (BGM_DIR,)
    return [p for folder in folders if folder.is_dir() for p in sorted(folder.iterdir())
            if p.is_file() and p.suffix.lower() in AUDIO_EXTS]


def list_assets_inventory() -> dict[str, Any]:
    """Liệt kê toàn bộ Video nền Việt Nam, SFX biểu cảm và Nhạc nền trong kho."""
    ensure_directories()

    backgrounds: dict[str, list[dict[str, Any]]] = {}
    for cat, label in BACKGROUND_CATEGORIES.items():
        cat_dir = BACKGROUNDS_DIR / cat
        items = []
        if cat_dir.exists():
            for p in sorted(cat_dir.iterdir()):
                if p.is_file() and p.suffix.lower() in VIDEO_EXTS:
                    info = probe_media_info(p)
                    items.append(
                        {
                            "name": p.name,
                            "category": cat,
                            "category_label": label,
                            "rel_path": to_rel_path(p),
                            "url": to_media_url(p),
                            "duration": round(info["duration"], 1),
                            "size_mb": round(p.stat().st_size / (1024 * 1024), 2),
                        }
                    )
        backgrounds[cat] = items

    sfx_transitions = [
        {
            "name": p.name,
            "stem": p.stem,
            "rel_path": to_rel_path(p),
            "url": to_media_url(p),
        }
        for p in sorted(SFX_TRANSITIONS_DIR.iterdir())
        if p.is_file() and p.suffix.lower() in AUDIO_EXTS
    ]

    sfx_memes = [
        {
            "name": p.name,
            "stem": p.stem,
            "rel_path": to_rel_path(p),
            "url": to_media_url(p),
        }
        for p in sorted(SFX_MEMES_DIR.iterdir())
        if p.is_file() and p.suffix.lower() in AUDIO_EXTS
    ]

    bgm_tracks = [
        {
            "name": p.name,
            "stem": p.stem,
            "rel_path": to_rel_path(p),
            "url": to_media_url(p),
            "duration": round(probe_media_info(p)["duration"], 1),
            "group": "social" if p.parent.name == "social" else "common",
        }
        for p in bgm_paths()
    ]

    return {
        "background_categories": BACKGROUND_CATEGORIES,
        "background_search_queries": BACKGROUND_SEARCH_QUERIES,
        "emotions": EMOTION_LABELS_VI,
        "backgrounds": backgrounds,
        "memes": {},
        "sfx_transitions": sfx_transitions,
        "sfx_memes": sfx_memes,
        "bgm_tracks": bgm_tracks,
        "untagged_memes": [],
    }


def _run_download_bg_sync(
    task_id: str,
    url: str,
    category: str,
    start_time: Optional[str],
    end_time: Optional[str],
) -> None:
    BACKGROUND_TASKS[task_id]["status"] = "running"
    BACKGROUND_TASKS[task_id]["message"] = "Đang tải video nền Việt Nam bằng yt-dlp..."
    dest_dir = BACKGROUNDS_DIR / category
    dest_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir = dest_dir / f"_tmp_{task_id}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    raw_tpl = str(tmp_dir / f"{category}_%(id)s.%(ext)s")

    cmd = [
        YTDLP_BIN,
        "--js-runtimes", "node",
        "--no-playlist",
        "-f", "bv*[height>=1080][height<=2160][ext=mp4]/bv*[height>=720]/b[ext=mp4]/b",
        "-o", raw_tpl,
        url,
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
        dl_files = [p for p in tmp_dir.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTS]
        if res.returncode != 0 or not dl_files:
            BACKGROUND_TASKS[task_id]["status"] = "failed"
            BACKGROUND_TASKS[task_id]["message"] = (res.stderr or res.stdout or "Lỗi yt-dlp")[-400:]
            return

        src_video = dl_files[0]
        final_path = dest_dir / f"{sanitize_filename(src_video.stem)}.mp4"
        conv_cmd = [FFMPEG_BIN, "-y"]
        if start_time and start_time.strip():
            conv_cmd.extend(["-ss", start_time.strip()])
        conv_cmd.extend(["-i", str(src_video), "-an"])
        if end_time and end_time.strip():
            conv_cmd.extend(["-to", end_time.strip()])
        conv_cmd.extend([
            "-vf", "fps=30,scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920,setsar=1,format=yuv420p",
            "-c:v", "libx264", "-preset", "fast", "-crf", "21", "-movflags", "+faststart",
            str(final_path),
        ])
        conv_res = subprocess.run(conv_cmd, capture_output=True, text=True, timeout=240)
        if conv_res.returncode != 0 or not final_path.exists():
            shutil.move(str(src_video), str(final_path))

        BACKGROUND_TASKS[task_id]["status"] = "done"
        BACKGROUND_TASKS[task_id]["message"] = f"Tải video nền thành công: {final_path.name}"
    except Exception as exc:
        BACKGROUND_TASKS[task_id]["status"] = "failed"
        BACKGROUND_TASKS[task_id]["message"] = str(exc)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


async def start_background_download_task(
    url: str,
    category: str,
    start_time: Optional[str] = None,
    end_time: Optional[str] = None,
) -> str:
    task_id = f"bg_{uuid.uuid4().hex[:8]}"
    BACKGROUND_TASKS[task_id] = {
        "task_id": task_id,
        "kind": "download_background",
        "status": "pending",
        "message": "Đang chuẩn bị...",
    }
    asyncio.create_task(
        asyncio.to_thread(_run_download_bg_sync, task_id, url, category, start_time, end_time)
    )
    return task_id


def delete_asset_by_rel_path(rel_path: str) -> None:
    target = (BASE_DIR / rel_path).resolve()
    allowed_roots = [
        BACKGROUNDS_DIR.resolve(),
        SFX_DIR.resolve(),
        BGM_DIR.resolve(),
    ]
    if not any(root in target.parents for root in allowed_roots):
        raise PermissionError("Không được phép xoá tập tin ngoài kho tài nguyên.")
    if target.exists() and target.is_file():
        target.unlink()


BGM_TARGET_LUFS = -16.0
BGM_TARGET_TP = -1.5
BGM_TARGET_LRA = 11.0


def measure_audio_loudness(src_path: Path, max_dur: Optional[float] = None) -> dict[str, float]:
    """Đo thông số loudness EBU R128 (pass 1) bằng FFmpeg loudnorm."""
    cmd = [FFMPEG_BIN, "-hide_banner", "-nostats"]
    if max_dur and max_dur > 0:
        cmd.extend(["-t", f"{max_dur:.3f}"])
    cmd.extend([
        "-i", str(src_path),
        "-vn",
        "-af", f"loudnorm=I={BGM_TARGET_LUFS}:TP={BGM_TARGET_TP}:LRA={BGM_TARGET_LRA}:print_format=json",
        "-f", "null", "-",
    ])
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    match = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", res.stderr or "", re.S)
    if not match:
        raise RuntimeError(f"Không đo được loudness cho {src_path.name}: {(res.stderr or '')[-250:]}")
    raw = json.loads(match.group(0))
    return {
        "input_i": float(raw["input_i"]),
        "input_tp": float(raw["input_tp"]),
        "input_lra": float(raw["input_lra"]),
        "input_thresh": float(raw["input_thresh"]),
        "target_offset": float(raw["target_offset"]),
    }


def normalize_bgm_file(
    src_path: Path,
    dst_path: Path,
    *,
    target_i: float = BGM_TARGET_LUFS,
    target_tp: float = BGM_TARGET_TP,
    target_lra: float = BGM_TARGET_LRA,
    bitrate: str = "128k",
    max_dur: Optional[float] = None,
) -> dict[str, float]:
    """Chuẩn hóa nhạc nền 2-pass loudnorm (EBU R128) về đúng mức chuẩn thư viện (-16 LUFS, TP <= -1.5 dBTP)."""
    stats = measure_audio_loudness(src_path, max_dur=max_dur)
    af = (
        f"loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}"
        f":measured_I={stats['input_i']:.2f}"
        f":measured_TP={stats['input_tp']:.2f}"
        f":measured_LRA={stats['input_lra']:.2f}"
        f":measured_thresh={stats['input_thresh']:.2f}"
        f":offset={stats['target_offset']:.2f}"
        ":linear=true"
    )
    cmd = [FFMPEG_BIN, "-y", "-i", str(src_path), "-vn", "-map", "0:a:0"]
    if max_dur and max_dur > 0:
        cmd.extend(["-t", f"{max_dur:.3f}"])
    cmd.extend([
        "-af", af,
        "-ar", "44100", "-ac", "2",
        "-c:a", "libmp3lame", "-b:a", bitrate,
        str(dst_path),
    ])
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if res.returncode != 0 or not dst_path.exists() or dst_path.stat().st_size < 10000:
        dst_path.unlink(missing_ok=True)
        raise RuntimeError(f"Lỗi chuẩn hóa nhạc nền {src_path.name}: {(res.stderr or '')[-250:]}")
    return stats


def download_bgm_from_youtube(
    query_or_url: str,
    title_hint: Optional[str] = None,
    max_dur: float = 300.0,
) -> Path:
    """Tìm hoặc tải 1 bản nhạc nền từ YouTube/TikTok và chuẩn hóa 2-pass -16 LUFS về MP3 trong assets/bgm/."""
    ensure_directories()
    tmp_dir = BGM_DIR / f"_tmp_bgm_{uuid.uuid4().hex[:6]}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    raw_tpl = str(tmp_dir / "raw_%(id)s.%(ext)s")

    is_url = query_or_url.strip().startswith("http")
    target_query = query_or_url.strip() if is_url else f"ytsearch5:{query_or_url.strip()}"

    cmd = [
        YTDLP_BIN,
        "--js-runtimes", "node",
        "--no-playlist",
        "--max-downloads", "1",
        "-f", "ba[ext=m4a]/ba/b[vcodec^=h264]/b[ext=mp4]/b",
        "-o", raw_tpl,
    ]
    if not is_url:
        cmd.extend(["--match-filter", "duration >= 25 & duration <= 600 & !is_live"])
    cmd.append(target_query)

    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if res.returncode not in (0, 101):
            raise RuntimeError((res.stderr or res.stdout or "Lỗi tải nhạc nền")[-350:])
        dl_files = [p for p in tmp_dir.iterdir() if p.is_file()]
        if not dl_files:
            raise FileNotFoundError(f"Không tìm thấy nhạc nền cho '{query_or_url}'.")

        src_file = dl_files[0]
        stem = sanitize_filename(title_hint or src_file.stem or query_or_url)[:48]
        out_path = BGM_DIR / f"{stem}.mp3"
        if out_path.exists():
            out_path = BGM_DIR / f"{stem}_{uuid.uuid4().hex[:4]}.mp3"

        normalize_bgm_file(src_file, out_path, bitrate="128k", max_dur=max_dur)
        return out_path
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
