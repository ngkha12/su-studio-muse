"""Tầng 4: Pre-Dubbing 0đ — tách BGM (Demucs), bóc thoại (Groq Whisper / faster-whisper), dịch nén câu (Gemini) & tạo SRT/draft."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import shutil
import subprocess
from typing import Any, Optional

import httpx

from .config import DouyinSettings


def format_srt_timestamp(seconds: float) -> str:
    """Chuyển giây (float) sang định dạng chuẩn SRT: HH:MM:SS,mmm."""
    total_ms = max(0, int(round(seconds * 1000)))
    ms = total_ms % 1000
    total_sec = total_ms // 1000
    sec = total_sec % 60
    total_min = total_sec // 60
    mins = total_min % 60
    hrs = total_min // 60
    return f"{hrs:02d}:{mins:02d}:{sec:02d},{ms:03d}"


def write_srt(segments: list[dict[str, Any]], out_path: Path, text_key: str = "text") -> Path:
    """Xuất danh sách câu thoại kèm timestamp ra file .srt chuẩn."""
    lines: list[str] = []
    idx = 1
    for seg in segments:
        text = str(seg.get(text_key) or "").strip()
        if not text:
            continue
        start = float(seg.get("start", 0.0))
        end = max(start + 0.3, float(seg.get("end", start + 2.0)))
        lines.append(str(idx))
        lines.append(f"{format_srt_timestamp(start)} --> {format_srt_timestamp(end)}")
        lines.append(text)
        lines.append("")
        idx += 1
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path


def extract_audio_tracks(source_mp4: Path, out_dir: Path) -> tuple[Path, Path]:
    """Tách 2 bản audio từ MP4: stereo 44.1kHz (cho Demucs/BGM) và mono 16kHz MP3 (nhẹ cho Whisper)."""
    stereo_wav = out_dir / "audio_stereo.wav"
    asr_mp3 = out_dir / "audio_asr.mp3"

    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(source_mp4),
            "-vn", "-acodec", "pcm_s16le", "-ar", "44100", "-ac", "2",
            str(stereo_wav),
        ],
        check=True,
        capture_output=True,
        timeout=120,
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(source_mp4),
            "-vn", "-ac", "1", "-ar", "16000", "-b:a", "64k",
            str(asr_mp3),
        ],
        check=True,
        capture_output=True,
        timeout=120,
    )
    return stereo_wav, asr_mp3


def separate_bgm_with_demucs(stereo_wav: Path, out_dir: Path, *, enabled: bool = True) -> dict[str, Any]:
    """Tách riêng giọng nói gốc (vocals) và nhạc nền + SFX (bgm) bằng Demucs nếu VM có cài."""
    bgm_out = out_dir / "bgm.wav"
    vocals_out = out_dir / "vocals.wav"
    if not enabled or not shutil.which("demucs"):
        # Dự phòng: copy audio gốc nếu VM chưa cài Demucs (đánh dấu rõ trong meta để Muse AI biết)
        shutil.copy2(stereo_wav, bgm_out)
        return {"separated": False, "bgm_path": str(bgm_out), "vocals_path": None}

    sep_tmp = out_dir / "_demucs_tmp"
    proc = subprocess.run(
        ["demucs", "--two-stems=vocals", "-o", str(sep_tmp), str(stereo_wav)],
        capture_output=True,
        text=True,
        timeout=600,
    )
    no_vocals = list(sep_tmp.rglob("no_vocals.wav"))
    vocals = list(sep_tmp.rglob("vocals.wav"))
    if proc.returncode == 0 and no_vocals:
        shutil.copy2(no_vocals[0], bgm_out)
        if vocals:
            shutil.copy2(vocals[0], vocals_out)
        shutil.rmtree(sep_tmp, ignore_errors=True)
        return {
            "separated": True,
            "bgm_path": str(bgm_out),
            "vocals_path": str(vocals_out) if vocals_out.exists() else None,
        }

    shutil.rmtree(sep_tmp, ignore_errors=True)
    shutil.copy2(stereo_wav, bgm_out)
    return {"separated": False, "bgm_path": str(bgm_out), "vocals_path": None}


def transcribe_audio(asr_mp3: Path, settings: DouyinSettings) -> tuple[list[dict[str, Any]], str]:
    """Bóc thoại tiếng Trung kèm timestamp: ưu tiên Groq Whisper API (free, siêu nhanh), dự phòng faster-whisper local."""
    # Nhánh 1: Groq Whisper API (free tier — không cần GPU trên VM)
    if settings.groq_api_key:
        with asr_mp3.open("rb") as fh, httpx.Client(timeout=120.0) as client:
            resp = client.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {settings.groq_api_key}"},
                data={
                    "model": "whisper-large-v3-turbo",
                    "language": "zh",
                    "response_format": "verbose_json",
                },
                files={"file": (asr_mp3.name, fh, "audio/mpeg")},
            )
            resp.raise_for_status()
            body = resp.json()
        segs = [
            {
                "id": idx + 1,
                "start": round(float(s.get("start", 0.0)), 3),
                "end": round(float(s.get("end", 0.0)), 3),
                "text_zh": str(s.get("text") or "").strip(),
            }
            for idx, s in enumerate(body.get("segments") or [])
            if str(s.get("text") or "").strip()
        ]
        if segs:
            return segs, "groq_whisper"

    # Nhánh 2: faster-whisper chạy local trên VM (0đ hoàn toàn)
    try:
        from faster_whisper import WhisperModel  # type: ignore

        model = WhisperModel("small", device="auto", compute_type="int8")
        raw_segs, _ = model.transcribe(str(asr_mp3), language="zh", vad_filter=True)
        segs = [
            {
                "id": idx + 1,
                "start": round(float(s.start), 3),
                "end": round(float(s.end), 3),
                "text_zh": s.text.strip(),
            }
            for idx, s in enumerate(raw_segs)
            if s.text.strip()
        ]
        if segs:
            return segs, "faster_whisper_local"
    except ImportError:
        pass

    return [], "none"


def translate_and_compress_segments(
    segments_zh: list[dict[str, Any]],
    video_record: dict[str, Any],
    settings: DouyinSettings,
) -> dict[str, Any]:
    """Dịch & nén độ dài câu Trung -> Việt tự nhiên chuẩn văn nói TikTok bằng Gemini API (free tier)."""
    if not segments_zh:
        return {
            "hook_vi": str(video_record.get("title") or "")[:90],
            "summary_vi": "Chưa có thoại (video thiên về hình/nhạc hoặc chưa cấu hình GROQ_API_KEY / faster-whisper).",
            "caption_vi": str(video_record.get("title") or ""),
            "hashtags_vi": ["tiktok", "xuhuong"],
            "segments": [],
            "translator": "none",
        }

    if not settings.gemini_api_key:
        # Không có GEMINI_API_KEY -> giữ nguyên text_zh để Muse AI tự dịch trực tiếp ở round cuối
        fallback_segs = [
            {**s, "text_vi": s["text_zh"]}
            for s in segments_zh
        ]
        return {
            "hook_vi": segments_zh[0]["text_zh"][:90],
            "summary_vi": "Chưa cấu hình GEMINI_API_KEY — Muse AI hãy dịch trực tiếp từ script_zh.srt.",
            "caption_vi": str(video_record.get("title") or ""),
            "hashtags_vi": ["xuhuong"],
            "segments": fallback_segs,
            "translator": "passthrough",
        }

    compact_input = [
        {
            "id": s["id"],
            "start": s["start"],
            "end": s["end"],
            "max_words_vi": max(4, int(round((s["end"] - s["start"]) * 4.2))),
            "text_zh": s["text_zh"],
        }
        for s in segments_zh
    ]
    prompt = (
        "Bạn là biên kịch TikTok Việt Nam chuyên chuyển thể video Douyin.\n"
        "Hãy dịch mảng segments tiếng Trung dưới đây sang tiếng Việt văn nói tự nhiên, bắt tai, KHÔNG dịch cứng.\n"
        "QUY TẮC BẮT BUỘC:\n"
        "1. Câu đầu tiên (hook 3 giây đầu) phải cực gọn và giữ chân người xem.\n"
        "2. Mỗi câu dịch `text_vi` phải nén độ dài xấp xỉ `max_words_vi` từ để khi dubbing không bị nói gấp.\n"
        "3. Giữ nguyên `id`, `start`, `end` của từng segment.\n"
        "4. Trả về DUY NHẤT một JSON object hợp lệ (không bọc markdown) có các khóa:\n"
        '   {"hook_vi": "...", "summary_vi": "...", "caption_vi": "...", "hashtags_vi": ["..."], '
        '"segments": [{"id": 1, "start": 0.0, "end": 2.5, "text_vi": "..."}]}\n\n'
        f"Tiêu đề gốc Douyin: {video_record.get('title', '')}\n"
        f"Dữ liệu segments:\n{json.dumps(compact_input, ensure_ascii=False)}"
    )

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.gemini_model}:generateContent"
    )
    with httpx.Client(timeout=90.0) as client:
        resp = client.post(
            url,
            params={"key": settings.gemini_api_key},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": 0.4,
                    "responseMimeType": "application/json",
                },
            },
        )
        resp.raise_for_status()
        body = resp.json()

    raw_text = (
        body.get("candidates", [{}])[0]
        .get("content", {})
        .get("parts", [{}])[0]
        .get("text", "{}")
    )
    parsed = json.loads(raw_text)
    vi_by_id = {int(s["id"]): str(s.get("text_vi") or "").strip() for s in parsed.get("segments") or [] if "id" in s}
    merged_segments = [
        {
            "id": s["id"],
            "start": s["start"],
            "end": s["end"],
            "text_zh": s["text_zh"],
            "text_vi": vi_by_id.get(s["id"], s["text_zh"]),
        }
        for s in segments_zh
    ]
    return {
        "hook_vi": str(parsed.get("hook_vi") or "")[:140],
        "summary_vi": str(parsed.get("summary_vi") or "")[:280],
        "caption_vi": str(parsed.get("caption_vi") or "")[:400],
        "hashtags_vi": [str(t).lstrip("#") for t in (parsed.get("hashtags_vi") or [])][:10],
        "segments": merged_segments,
        "translator": f"gemini:{settings.gemini_model}",
    }


def synthesize_draft_voice(segments: list[dict[str, Any]], out_mp3: Path, voice: str) -> Optional[Path]:
    """Tạo bản nháp giọng đọc tiếng Việt miễn phí bằng Edge-TTS để Muse AI nghe đối chiếu nhịp nói."""
    full_text = " ".join(str(s.get("text_vi") or "").strip() for s in segments if s.get("text_vi")).strip()
    if not full_text:
        return None
    try:
        import edge_tts  # type: ignore

        async def _run() -> None:
            communicate = edge_tts.Communicate(full_text, voice)
            await communicate.save(str(out_mp3))

        asyncio.run(_run())
        return out_mp3 if out_mp3.exists() and out_mp3.stat().st_size > 1000 else None
    except Exception:
        return None


def prepare_predub_bundle(
    *,
    source_mp4: Path,
    video_record: dict[str, Any],
    settings: DouyinSettings,
    generate_draft_tts: bool = True,
) -> dict[str, Any]:
    """Đóng gói trọn bộ nguyên liệu sạch ở Tầng 4 vào workspace/ready_for_dub/<short_code>/ cho Muse AI."""
    short_code = str(video_record.get("short_code") or video_record.get("aweme_id"))
    bundle_dir = settings.workspace_dir / "ready_for_dub" / short_code
    bundle_dir.mkdir(parents=True, exist_ok=True)

    target_mp4 = bundle_dir / "source.mp4"
    if source_mp4.resolve() != target_mp4.resolve():
        shutil.copy2(source_mp4, target_mp4)

    stereo_wav, asr_mp3 = extract_audio_tracks(target_mp4, bundle_dir)
    bgm_info = separate_bgm_with_demucs(stereo_wav, bundle_dir, enabled=settings.enable_demucs)
    segments_zh, asr_engine = transcribe_audio(asr_mp3, settings)
    translated = translate_and_compress_segments(segments_zh, video_record, settings)
    segments_all = translated["segments"]

    srt_zh = write_srt(segments_zh, bundle_dir / "script_zh.srt", text_key="text_zh")
    srt_vi = write_srt(segments_all, bundle_dir / "script_vi.srt", text_key="text_vi")

    draft_mp3: Optional[Path] = None
    if generate_draft_tts and segments_all:
        draft_mp3 = synthesize_draft_voice(
            segments_all, bundle_dir / "dub_draft.mp3", settings.edge_tts_voice
        )

    # Dọn file trung gian nặng không cần thiết
    for tmp in (stereo_wav, asr_mp3):
        if tmp.exists():
            tmp.unlink(missing_ok=True)

    meta = {
        "aweme_id": str(video_record.get("aweme_id")),
        "short_code": short_code,
        "share_url": video_record.get("share_url"),
        "author_name": video_record.get("author_name"),
        "niche": video_record.get("niche"),
        "duration_seconds": video_record.get("duration_seconds"),
        "viral_score": video_record.get("viral_score"),
        "low_fan_ratio": video_record.get("low_fan_ratio"),
        "title_zh": video_record.get("title"),
        "hook_vi": translated["hook_vi"],
        "summary_vi": translated["summary_vi"],
        "caption_vi": translated["caption_vi"],
        "hashtags_vi": translated["hashtags_vi"],
        "asr_engine": asr_engine,
        "translator": translated["translator"],
        "bgm_separated": bgm_info["separated"],
        "files": {
            "source_mp4": str(target_mp4),
            "bgm_wav": bgm_info["bgm_path"],
            "vocals_wav": bgm_info["vocals_path"],
            "script_zh_srt": str(srt_zh),
            "script_vi_srt": str(srt_vi),
            "dub_draft_mp3": str(draft_mp3) if draft_mp3 else None,
        },
        "segments": segments_all,
    }
    meta_path = bundle_dir / "meta.json"
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "bundle_dir": str(bundle_dir),
        "meta_path": str(meta_path),
        "meta": meta,
    }
