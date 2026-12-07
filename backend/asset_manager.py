"""Quản lý kho tài nguyên (Video nền, SFX, Meme) và công cụ tải/tách tự động."""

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
    EMOTIONS,
    FFMPEG_BIN,
    FFPROBE_BIN,
    IMAGE_EXTS,
    MEMES_DIR,
    SFX_DIR,
    SFX_MEMES_DIR,
    SFX_TRANSITIONS_DIR,
    UNTAGGED_MEMES_DIR,
    VIDEO_EXTS,
    YTDLP_BIN,
    ensure_directories,
)

# Bộ từ khóa 24+ âm thanh meme huyền thoại từ Myinstants trải đều 10 biểu cảm
STARTER_MEME_QUERIES: list[tuple[str, str, str]] = [
    ("vine boom", "shock", "vine_boom"),
    ("oh my god meme", "shock", "omg_wow"),
    ("what the hell meme", "shock", "what_the_hell"),
    ("dun dun dun", "shock", "dun_dun_dun"),
    ("duck quack", "laugh", "quack"),
    ("wheeze laugh", "laugh", "wheeze_laugh"),
    ("laugh meme", "laugh", "laugh_meme"),
    ("happy happy happy cat", "happy", "happy_cat"),
    ("yippee", "happy", "yippee"),
    ("cricket sound", "sarcasm", "cricket"),
    ("crow sound effect", "sarcasm", "crow_caw"),
    ("sad violin", "sad", "sad_violin"),
    ("spongebob fail", "sad", "spongebob_fail"),
    ("emotional damage", "angry", "emotional_damage"),
    ("slap sound effect", "angry", "slap"),
    ("bonk", "angry", "bonk"),
    ("bruh", "cringe", "bruh"),
    ("windows xp error", "cringe", "windows_xp_error"),
    ("fart reverb", "cringe", "fart_reverb"),
    ("anime wow", "approve", "anime_wow"),
    ("lets go meme", "approve", "lets_go"),
    ("huh cat", "confused", "huh_cat"),
    ("among us", "confused", "among_us"),
    ("directed by robert b weide", "fear", "robert_weide"),
    ("to be continued meme", "fear", "to_be_continued"),
]

# Các tiếng chuyển cảnh ngắn vui tai tải từ Myinstants vào assets/sfx/transitions/
STARTER_TRANSITION_QUERIES: list[tuple[str, str]] = [
    ("duck quack", "quack"),
    ("bonk", "bonk"),
    ("slap sound effect", "slap"),
    ("vine boom", "boom_short"),
]

# Lưu trạng thái các tác vụ nền (tải yt-dlp / tách gói meme)
BACKGROUND_TASKS: dict[str, dict[str, Any]] = {}


def sanitize_filename(name: str) -> str:
    """Làm sạch tên file để an toàn trên ổ đĩa."""
    cleaned = re.sub(r"[^a-zA-Z0-9_\-\.]+", "_", name.strip().lower())
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    return cleaned or f"file_{uuid.uuid4().hex[:6]}"


def to_media_url(path: Path) -> str:
    """Chuyển đường dẫn tuyệt đối trong workspace thành URL /media/..."""
    rel = path.resolve().relative_to(BASE_DIR.resolve())
    return "/media/" + rel.as_posix()


def to_rel_path(path: Path) -> str:
    """Chuyển đường dẫn tuyệt đối thành đường dẫn tương đối so với gốc dự án."""
    return path.resolve().relative_to(BASE_DIR.resolve()).as_posix()


def probe_media_info(path: Path) -> dict[str, Any]:
    """Đọc thông tin độ dài, kích thước, và có track âm thanh hay không bằng ffprobe."""
    cmd = [
        FFPROBE_BIN,
        "-v",
        "error",
        "-show_entries",
        "stream=codec_type,width,height",
        "-show_entries",
        "format=duration",
        "-of",
        "json",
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
            FFMPEG_BIN,
            "-y",
            "-f",
            "lavfi",
            "-i",
            filter_expr,
            "-ar",
            "44100",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(out_path),
        ]
        subprocess.run(cmd, capture_output=True, check=False)


def ensure_starter_assets() -> None:
    """Khởi tạo thư mục và các hiệu ứng âm thanh UI cơ bản."""
    ensure_directories()
    _generate_transition_sfx(SFX_TRANSITIONS_DIR)


async def search_myinstants(query: str, limit: int = 12) -> list[dict[str, str]]:
    """Tìm kiếm âm thanh meme trực tiếp từ Myinstants."""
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
        full_mp3 = (
            rel_mp3
            if rel_mp3.startswith("http")
            else f"https://www.myinstants.com{rel_mp3}"
        )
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
    """Tải 1 file MP3 từ Myinstants về đúng thư mục trong kho."""
    ensure_directories()
    headers = {"User-Agent": "Mozilla/5.0"}
    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
        resp = await client.get(mp3_url, headers=headers)
        resp.raise_for_status()

    safe_name = sanitize_filename(title)
    if target_type == "sfx_transition":
        dest_dir = SFX_TRANSITIONS_DIR
    elif target_type == "meme_emotion" and emotion in EMOTIONS:
        dest_dir = MEMES_DIR / emotion
    else:
        dest_dir = SFX_MEMES_DIR

    out_path = dest_dir / f"{safe_name}.mp3"
    out_path.write_bytes(resp.content)
    return out_path


async def download_starter_meme_sfx() -> list[dict[str, str]]:
    """Tải tự động gói 20+ SFX meme & tiếng chuyển cảnh kinh điển từ Myinstants vào kho."""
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

        # Tải thêm các tiếng chuyển cảnh ngắn vui nhộn (quack, bonk, slap, boom_short)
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


def list_assets_inventory() -> dict[str, Any]:
    """Liệt kê toàn bộ tài nguyên hiện có trong kho."""
    ensure_directories()

    backgrounds: dict[str, list[dict[str, Any]]] = {}
    for cat, label in BACKGROUND_CATEGORIES.items():
        cat_dir = BACKGROUNDS_DIR / cat
        items = []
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

    memes: dict[str, list[dict[str, Any]]] = {}
    for emo in EMOTIONS:
        emo_dir = MEMES_DIR / emo
        items = []
        for p in sorted(emo_dir.iterdir()):
            if not p.is_file():
                continue
            ext = p.suffix.lower()
            if ext in VIDEO_EXTS:
                kind = "video"
            elif ext in IMAGE_EXTS:
                kind = "image"
            elif ext in AUDIO_EXTS:
                kind = "audio"
            else:
                continue
            items.append(
                {
                    "name": p.name,
                    "emotion": emo,
                    "kind": kind,
                    "rel_path": to_rel_path(p),
                    "url": to_media_url(p),
                }
            )
        memes[emo] = items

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

    untagged_memes = [
        {
            "name": p.name,
            "rel_path": to_rel_path(p),
            "url": to_media_url(p),
            "duration": round(probe_media_info(p)["duration"], 1),
        }
        for p in sorted(UNTAGGED_MEMES_DIR.iterdir())
        if p.is_file() and p.suffix.lower() in VIDEO_EXTS
    ]

    bgm_tracks = [
        {
            "name": p.name,
            "stem": p.stem,
            "rel_path": to_rel_path(p),
            "url": to_media_url(p),
            "duration": round(probe_media_info(p)["duration"], 1),
        }
        for p in sorted(BGM_DIR.iterdir())
        if p.is_file() and p.suffix.lower() in AUDIO_EXTS
    ]

    return {
        "background_categories": BACKGROUND_CATEGORIES,
        "background_search_queries": BACKGROUND_SEARCH_QUERIES,
        "emotions": EMOTION_LABELS_VI,
        "backgrounds": backgrounds,
        "memes": memes,
        "sfx_transitions": sfx_transitions,
        "sfx_memes": sfx_memes,
        "bgm_tracks": bgm_tracks,
        "untagged_memes": untagged_memes,
    }


def _run_download_bg_sync(
    task_id: str,
    url: str,
    category: str,
    start_time: Optional[str],
    end_time: Optional[str],
) -> None:
    """Hàm đồng bộ chạy yt-dlp tải video nền trong luồng riêng rồi cắt đoạn bằng FFmpeg nếu cần."""
    BACKGROUND_TASKS[task_id]["status"] = "running"
    BACKGROUND_TASKS[task_id]["message"] = "Đang tải video nền từ YouTube/TikTok bằng yt-dlp..."
    dest_dir = BACKGROUNDS_DIR / category
    dest_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir = dest_dir / f"_tmp_{task_id}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    raw_tpl = str(tmp_dir / f"{category}_%(id)s.%(ext)s")

    cmd = [
        YTDLP_BIN,
        "--js-runtimes",
        "node",
        "--no-playlist",
        "-f",
        "bv*[vcodec^=avc1][height<=1080]+ba[ext=m4a]/bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
        "--merge-output-format",
        "mp4",
        "-o",
        raw_tpl,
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
        final_path = dest_dir / src_video.name
        if start_time or end_time:
            BACKGROUND_TASKS[task_id]["message"] = "Đang cắt đoạn video nền theo mốc thời gian..."
            trim_cmd = [FFMPEG_BIN, "-y"]
            if start_time and start_time.strip():
                trim_cmd.extend(["-ss", start_time.strip()])
            trim_cmd.extend(["-i", str(src_video)])
            if end_time and end_time.strip():
                trim_cmd.extend(["-to", end_time.strip()])
            trim_cmd.extend(["-c", "copy", str(final_path)])
            trim_res = subprocess.run(trim_cmd, capture_output=True, text=True, timeout=180)
            if trim_res.returncode != 0 or not final_path.exists():
                shutil.move(str(src_video), str(final_path))
        else:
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
    """Khởi chạy tác vụ tải video nền bất đồng bộ."""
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


def _detect_scenes_and_split(
    video_path: Path,
    out_dir: Path,
    min_dur: float,
    max_dur: float,
    scene_threshold: float,
) -> list[str]:
    """Dùng FFmpeg phát hiện chuyển cảnh và cắt video tổng hợp thành từng clip meme."""
    out_dir.mkdir(parents=True, exist_ok=True)
    info = probe_media_info(video_path)
    total_dur = info["duration"]
    if total_dur <= 0:
        return []

    cmd = [
        FFMPEG_BIN,
        "-i",
        str(video_path),
        "-vf",
        f"select='gt(scene,{scene_threshold})',showinfo",
        "-f",
        "null",
        "-",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    timestamps = [0.0]
    for match in re.finditer(r"pts_time:([0-9]+\.?[0-9]*)", res.stderr):
        ts = float(match.group(1))
        if ts - timestamps[-1] >= min_dur:
            timestamps.append(ts)
    if total_dur - timestamps[-1] >= min_dur:
        timestamps.append(total_dur)

    created_files: list[str] = []
    prefix = sanitize_filename(video_path.stem)[:18]

    for idx in range(len(timestamps) - 1):
        start_t = timestamps[idx]
        end_t = timestamps[idx + 1]
        seg_dur = end_t - start_t
        if seg_dur < min_dur:
            continue
        if seg_dur > max_dur:
            end_t = start_t + max_dur
            seg_dur = max_dur

        clip_name = f"{prefix}_clip_{idx + 1:03d}.mp4"
        clip_path = out_dir / clip_name
        cut_cmd = [
            FFMPEG_BIN,
            "-y",
            "-ss",
            f"{start_t:.3f}",
            "-i",
            str(video_path),
            "-t",
            f"{seg_dur:.3f}",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "22",
            "-c:a",
            "aac",
            "-pix_fmt",
            "yuv420p",
            str(clip_path),
        ]
        cut_res = subprocess.run(cut_cmd, capture_output=True, timeout=60)
        if cut_res.returncode == 0 and clip_path.exists():
            created_files.append(clip_name)
        if len(created_files) >= 60:
            break

    return created_files


def _run_split_meme_pack_sync(
    task_id: str,
    source_url: Optional[str],
    local_path: Optional[Path],
    min_dur: float,
    max_dur: float,
    scene_threshold: float,
) -> None:
    """Tải (nếu là URL) và tách gói video meme tổng hợp thành các clip lẻ."""
    BACKGROUND_TASKS[task_id]["status"] = "running"
    tmp_dir = UNTAGGED_MEMES_DIR / "_tmp_pack"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    target_video = local_path

    try:
        if source_url:
            BACKGROUND_TASKS[task_id]["message"] = "Đang tải video tổng hợp meme..."
            raw_out = tmp_dir / f"pack_{uuid.uuid4().hex[:6]}.mp4"
            dl_cmd = [
                YTDLP_BIN,
                "--js-runtimes",
                "node",
                "--no-playlist",
                "-f",
                "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
                "--merge-output-format",
                "mp4",
                "-o",
                str(raw_out),
                source_url,
            ]
            dl_res = subprocess.run(dl_cmd, capture_output=True, text=True, timeout=600)
            if dl_res.returncode != 0 or not raw_out.exists():
                BACKGROUND_TASKS[task_id]["status"] = "failed"
                BACKGROUND_TASKS[task_id]["message"] = (dl_res.stderr or "Không tải được video")[-350:]
                return
            target_video = raw_out

        if not target_video or not target_video.exists():
            BACKGROUND_TASKS[task_id]["status"] = "failed"
            BACKGROUND_TASKS[task_id]["message"] = "Không tìm thấy file video nguồn."
            return

        BACKGROUND_TASKS[task_id]["message"] = "Đang dùng FFmpeg phân tích chuyển cảnh và cắt meme..."
        clips = _detect_scenes_and_split(
            target_video, UNTAGGED_MEMES_DIR, min_dur, max_dur, scene_threshold
        )
        BACKGROUND_TASKS[task_id]["status"] = "done"
        BACKGROUND_TASKS[task_id]["message"] = f"Đã tách thành công {len(clips)} clip meme chờ phân loại!"
        BACKGROUND_TASKS[task_id]["clips"] = clips
    except Exception as exc:
        BACKGROUND_TASKS[task_id]["status"] = "failed"
        BACKGROUND_TASKS[task_id]["message"] = str(exc)
    finally:
        if source_url and target_video and target_video.exists():
            target_video.unlink(missing_ok=True)


async def start_split_meme_pack_task(
    url: Optional[str] = None,
    local_path: Optional[Path] = None,
    min_dur: float = 1.0,
    max_dur: float = 5.0,
    scene_threshold: float = 0.32,
) -> str:
    """Khởi chạy tác vụ tách gói meme bất đồng bộ."""
    task_id = f"split_{uuid.uuid4().hex[:8]}"
    BACKGROUND_TASKS[task_id] = {
        "task_id": task_id,
        "kind": "split_meme_pack",
        "status": "pending",
        "message": "Đang khởi tạo...",
    }
    asyncio.create_task(
        asyncio.to_thread(
            _run_split_meme_pack_sync,
            task_id,
            url,
            local_path,
            min_dur,
            max_dur,
            scene_threshold,
        )
    )
    return task_id


def assign_untagged_meme(filename: str, emotion: str) -> Path:
    """Di chuyển một clip meme chưa phân loại vào thư mục cảm xúc tương ứng."""
    if emotion not in EMOTIONS:
        raise ValueError(f"Cảm xúc không hợp lệ: {emotion}")
    src = (UNTAGGED_MEMES_DIR / filename).resolve()
    if not src.exists() or src.parent != UNTAGGED_MEMES_DIR.resolve():
        raise FileNotFoundError("Không tìm thấy clip meme chờ phân loại.")
    dst = MEMES_DIR / emotion / src.name
    shutil.move(str(src), str(dst))
    return dst


def delete_asset_by_rel_path(rel_path: str) -> None:
    """Xoá 1 file tài nguyên theo đường dẫn tương đối (chỉ cho phép trong kho tài nguyên)."""
    target = (BASE_DIR / rel_path).resolve()
    allowed_roots = [
        BACKGROUNDS_DIR.resolve(),
        MEMES_DIR.resolve(),
        SFX_DIR.resolve(),
        BGM_DIR.resolve(),
        UNTAGGED_MEMES_DIR.resolve(),
    ]
    if not any(root in target.parents for root in allowed_roots):
        raise PermissionError("Không được phép xoá tập tin ngoài kho tài nguyên.")
    if target.exists() and target.is_file():
        target.unlink()


def download_bgm_from_youtube(
    query_or_url: str,
    title_hint: Optional[str] = None,
    max_dur: float = 95.0,
) -> Path:
    """Tìm hoặc tải 1 bản nhạc nền từ YouTube và chuẩn hóa âm lượng về MP3 trong assets/bgm/."""
    ensure_directories()
    tmp_dir = BGM_DIR / f"_tmp_bgm_{uuid.uuid4().hex[:6]}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    raw_tpl = str(tmp_dir / "raw_%(id)s.%(ext)s")

    is_url = query_or_url.strip().startswith("http")
    target_query = query_or_url.strip() if is_url else f"ytsearch5:{query_or_url.strip()}"

    cmd = [
        YTDLP_BIN,
        "--js-runtimes",
        "node",
        "--no-playlist",
        "--max-downloads",
        "1",
        "-f",
        "ba[ext=m4a]/ba/b[ext=mp4]/b",
        "-o",
        raw_tpl,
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
        stem = sanitize_filename(title_hint or src_file.stem or query_or_url)[:40]
        out_path = BGM_DIR / f"{stem}.mp3"
        if out_path.exists():
            out_path = BGM_DIR / f"{stem}_{uuid.uuid4().hex[:4]}.mp3"

        norm_cmd = [
            FFMPEG_BIN,
            "-y",
            "-i",
            str(src_file),
            "-vn",
            "-t",
            f"{max_dur:.2f}",
            "-af",
            "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-ar",
            "44100",
            "-ac",
            "2",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "192k",
            str(out_path),
        ]
        norm_res = subprocess.run(norm_cmd, capture_output=True, text=True, timeout=120)
        if norm_res.returncode != 0 or not out_path.exists() or out_path.stat().st_size < 10000:
            out_path.unlink(missing_ok=True)
            raise RuntimeError(f"Lỗi chuyển đổi nhạc nền: {norm_res.stderr[-250:]}")
        return out_path
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def search_and_download_short_meme_ytdlp(
    query: str,
    emotion: str,
    max_clip_dur: float = 2.0,
    filename_hint: Optional[str] = None,
) -> Path:
    """Tìm và tải nhanh 1 video meme ngắn từ YouTube về đúng thư mục cảm xúc."""
    if emotion not in EMOTIONS:
        raise ValueError(f"Cảm xúc không hợp lệ: {emotion}")

    ensure_directories()
    tmp_dir = UNTAGGED_MEMES_DIR / f"_tmp_short_{uuid.uuid4().hex[:6]}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    raw_tpl = str(tmp_dir / "raw_%(id)s.%(ext)s")

    cmd = [
        YTDLP_BIN,
        "--js-runtimes",
        "node",
        "--no-playlist",
        "--match-filter",
        "duration >= 1 & duration <= 28 & !is_live",
        "--max-downloads",
        "1",
        "-f",
        "bv*[vcodec^=avc1][height<=720]+ba[ext=m4a]/bv*[height<=720][ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
        "--merge-output-format",
        "mp4",
        "-o",
        raw_tpl,
        f"ytsearch6:{query}",
    ]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if res.returncode not in (0, 101):
            raise RuntimeError((res.stderr or res.stdout or "Lỗi tải meme từ YouTube")[-350:])

        downloaded_files = [p for p in tmp_dir.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTS]
        if not downloaded_files:
            raise FileNotFoundError(f"Không tìm thấy clip meme ngắn phù hợp cho từ khóa '{query}'.")

        src_file = downloaded_files[0]
        stem = sanitize_filename(filename_hint or query)[:32]
        out_path = MEMES_DIR / emotion / f"{stem}.mp4"
        if out_path.exists():
            out_path = MEMES_DIR / emotion / f"{stem}_{uuid.uuid4().hex[:4]}.mp4"

        trim_cmd = [
            FFMPEG_BIN,
            "-y",
            "-i",
            str(src_file),
            "-t",
            f"{max_clip_dur:.2f}",
            "-vf",
            "fps=30,scale=860:720:force_original_aspect_ratio=decrease,scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1,format=yuv420p",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-c:a",
            "aac",
            "-ar",
            "44100",
            "-ac",
            "2",
            str(out_path),
        ]
        trim_res = subprocess.run(trim_cmd, capture_output=True, text=True, timeout=90)
        if trim_res.returncode != 0 or not out_path.exists() or out_path.stat().st_size < 5000:
            # Dự phòng nếu nguồn không có track âm thanh hoặc odd width
            out_path.unlink(missing_ok=True)
            retry_cmd = [
                FFMPEG_BIN,
                "-y",
                "-i",
                str(src_file),
                "-t",
                f"{max_clip_dur:.2f}",
                "-vf",
                "fps=30,scale='min(860,trunc(iw/2)*2)':-2,setsar=1,format=yuv420p",
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "20",
                str(out_path),
            ]
            retry_res = subprocess.run(retry_cmd, capture_output=True, text=True, timeout=90)
            if retry_res.returncode != 0 or not out_path.exists() or out_path.stat().st_size < 5000:
                out_path.unlink(missing_ok=True)
                raise RuntimeError(f"Lỗi chuẩn hóa clip meme: {trim_res.stderr[-250:]}")
        return out_path
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
