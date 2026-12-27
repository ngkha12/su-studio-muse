"""Tầng 4: Pre-Dubbing 0đ — tách BGM (Demucs), bóc thoại (Groq Whisper / faster-whisper), dịch nén câu (Gemini) & tạo SRT/draft."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import re
import shutil
import subprocess
import time
from typing import Any, Optional

import httpx

from .config import DouyinSettings
from .ocr_mask import detect_burned_text_mask, rescue_whisper_gaps_with_ocr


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


def _call_gemini_json_with_retry(
    url: str,
    api_key: str,
    prompt: str,
    *,
    timeout_sec: float = 90.0,
    max_attempts: int = 3,
) -> dict[str, Any]:
    """Gọi Gemini generateContent JSON có retry backoff (chịu lỗi 429/5xx/cắt JSON) cho video dài."""
    last_err: Optional[Exception] = None
    for attempt in range(max_attempts):
        try:
            with httpx.Client(timeout=timeout_sec) as client:
                resp = client.post(
                    url,
                    params={"key": api_key},
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {
                            "temperature": 0.35,
                            "maxOutputTokens": 8192,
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
            ).strip()
            # Gỡ hàng rào markdown nếu model vô tình bọc ```json ... ```
            if raw_text.startswith("```"):
                raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text, flags=re.IGNORECASE | re.DOTALL).strip()
            parsed = json.loads(raw_text)
            if isinstance(parsed, dict):
                return parsed
        except Exception as exc:
            last_err = exc
            if attempt < max_attempts - 1:
                time.sleep(1.5 * (2 ** attempt))
                continue
    raise RuntimeError(f"Gemini JSON thất bại sau {max_attempts} lần thử: {last_err}")


def translate_and_compress_segments(
    segments_zh: list[dict[str, Any]],
    video_record: dict[str, Any],
    settings: DouyinSettings,
    *,
    batch_size: int = 55,
) -> dict[str, Any]:
    """Dịch & nén độ dài câu Trung -> Việt tự nhiên chuẩn văn nói TikTok bằng Gemini API (chia lô 55 câu/request cho video dài 15-30p!)."""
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
        fallback_segs = [{**s, "text_vi": s["text_zh"]} for s in segments_zh]
        return {
            "hook_vi": segments_zh[0]["text_zh"][:90],
            "summary_vi": "Chưa cấu hình GEMINI_API_KEY — hãy dịch trực tiếp từ script_zh.srt.",
            "caption_vi": str(video_record.get("title") or ""),
            "hashtags_vi": ["xuhuong"],
            "segments": fallback_segs,
            "translator": "passthrough",
        }

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{settings.gemini_model}:generateContent"
    )
    eff_batch = max(10, int(batch_size or 55))
    batches = [segments_zh[i : i + eff_batch] for i in range(0, len(segments_zh), eff_batch)]

    vi_by_id: dict[int, str] = {}
    hook_vi = ""
    summary_vi = ""
    caption_vi = ""
    hashtags_vi: list[str] = []
    batch_errors: list[str] = []

    def _translate_chunk(chunk: list[dict[str, Any]], *, include_meta: bool) -> dict[str, Any]:
        compact = [
            {
                "id": s["id"],
                "max_words_vi": max(4, int(round((float(s["end"]) - float(s["start"])) * 4.2))),
                "text_zh": s["text_zh"],
            }
            for s in chunk
        ]
        if include_meta:
            schema_desc = (
                '{"hook_vi": "...", "summary_vi": "...", "caption_vi": "...", "hashtags_vi": ["..."], '
                '"segments": [{"id": 1, "text_vi": "..."}]}'
            )
        else:
            schema_desc = '{"segments": [{"id": 56, "text_vi": "..."}]}'

        prompt = (
            "Bạn là biên kịch TikTok Việt Nam chuyên chuyển thể video Douyin.\n"
            "Hãy dịch mảng segments tiếng Trung dưới đây sang tiếng Việt văn nói tự nhiên, bắt tai, KHÔNG dịch cứng.\n"
            "QUY TẮC BẮT BUỘC:\n"
            "1. Câu mở đầu phải cực gọn và giữ chân người xem.\n"
            "2. Mỗi câu dịch `text_vi` nén độ dài xấp xỉ `max_words_vi` từ để khi dubbing không bị nói gấp.\n"
            "3. Giữ nguyên ĐÚNG `id` của từng segment và dịch ĐỦ 100% mọi câu trong mảng.\n"
            f"4. Trả về DUY NHẤT một JSON object hợp lệ (không bọc markdown): {schema_desc}\n\n"
            f"Tiêu đề gốc Douyin: {video_record.get('title', '')}\n"
            f"Dữ liệu segments:\n{json.dumps(compact, ensure_ascii=False)}"
        )
        return _call_gemini_json_with_retry(url, settings.gemini_api_key, prompt)

    for b_idx, batch in enumerate(batches):
        include_meta = b_idx == 0
        try:
            parsed = _translate_chunk(batch, include_meta=include_meta)
        except Exception as exc:
            # Nếu 1 lô quá nặng/cắt JSON -> tự chẻ đôi lô đó thành 2 nửa nhỏ hơn trước khi chịu thua!
            if len(batch) >= 16:
                mid = len(batch) // 2
                sub_ok = False
                for sub_i, sub_chunk in enumerate((batch[:mid], batch[mid:])):
                    try:
                        sub_parsed = _translate_chunk(sub_chunk, include_meta=(include_meta and sub_i == 0))
                        if include_meta and sub_i == 0:
                            hook_vi = str(sub_parsed.get("hook_vi") or "")[:140]
                            summary_vi = str(sub_parsed.get("summary_vi") or "")[:280]
                            caption_vi = str(sub_parsed.get("caption_vi") or "")[:400]
                            hashtags_vi = [str(t).lstrip("#") for t in (sub_parsed.get("hashtags_vi") or [])][:10]
                        for item in sub_parsed.get("segments") or []:
                            if isinstance(item, dict) and "id" in item and str(item.get("text_vi") or "").strip():
                                vi_by_id[int(item["id"])] = str(item["text_vi"]).strip()
                        sub_ok = True
                    except Exception as sub_exc:
                        batch_errors.append(f"batch_{b_idx}_{sub_i}: {str(sub_exc)[:120]}")
                if sub_ok:
                    continue
            batch_errors.append(f"batch_{b_idx}: {str(exc)[:120]}")
            continue

        if include_meta:
            hook_vi = str(parsed.get("hook_vi") or "")[:140]
            summary_vi = str(parsed.get("summary_vi") or "")[:280]
            caption_vi = str(parsed.get("caption_vi") or "")[:400]
            hashtags_vi = [str(t).lstrip("#") for t in (parsed.get("hashtags_vi") or [])][:10]
        for item in parsed.get("segments") or []:
            if isinstance(item, dict) and "id" in item and str(item.get("text_vi") or "").strip():
                vi_by_id[int(item["id"])] = str(item["text_vi"]).strip()

        if b_idx + 1 < len(batches):
            time.sleep(0.4)

    merged_segments = [
        {
            "id": s["id"],
            "start": s["start"],
            "end": s["end"],
            "text_zh": s["text_zh"],
            "text_vi": vi_by_id.get(int(s["id"]), s["text_zh"]),
        }
        for s in segments_zh
    ]
    return {
        "hook_vi": hook_vi or str(merged_segments[0]["text_vi"])[:140],
        "summary_vi": summary_vi or str(video_record.get("title") or "")[:280],
        "caption_vi": caption_vi or str(video_record.get("title") or "")[:400],
        "hashtags_vi": hashtags_vi or ["xuhuong"],
        "segments": merged_segments,
        "translator": f"gemini:{settings.gemini_model}",
        "translation_batches": len(batches),
        "translation_errors": batch_errors,
    }


def synthesize_draft_voice(segments: list[dict[str, Any]], out_mp3: Path, voice: str) -> Optional[Path]:
    """Tạo bản nháp giọng đọc tiếng Việt miễn phí bằng Edge-TTS (hỗ trợ proxy/system CA trên VM)."""
    full_text = " ".join(str(s.get("text_vi") or "").strip() for s in segments if s.get("text_vi")).strip()
    if not full_text:
        return None
    try:
        from .studio_editor import run_edge_tts_to_file

        run_edge_tts_to_file(full_text, out_mp3, voice=voice)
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

    # Quét OCR dày 1.5fps + Dynamic-Y TRƯỚC khi dịch để tự cứu các đoạn thoại hiện trường mà Whisper bỏ sót!
    ocr_info: dict[str, Any] = {"mask_path": None, "preview_path": None, "data": {}, "aligned_detections": []}
    ocr_rescued_count = 0
    try:
        ocr_info = detect_burned_text_mask(
            video_path=target_mp4,
            out_dir=bundle_dir,
            segments=segments_zh,
            sample_fps=1.5,
            gemini_api_key=settings.gemini_api_key,
            gemini_model=settings.gemini_model,
        )
        aligned_dets = ocr_info.get("aligned_detections") or []
        eff_fps = float((ocr_info.get("data") or {}).get("effective_fps") or 1.5)
        vid_dur = float(((ocr_info.get("data") or {}).get("video") or {}).get("duration_seconds") or 0.0)
        if aligned_dets:
            segments_zh, ocr_rescued_count = rescue_whisper_gaps_with_ocr(
                segments_zh,
                aligned_dets,
                video_duration=vid_dur,
                sample_fps=eff_fps,
            )
    except Exception:
        pass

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

    ocr_data = ocr_info.get("data") or {}
    meta = {
        "aweme_id": str(video_record.get("aweme_id")),
        "short_code": short_code,
        "share_url": video_record.get("share_url"),
        "author_name": video_record.get("author_name"),
        "author_sec_uid": video_record.get("author_sec_uid"),
        "source_query": video_record.get("source_query"),
        "niche": video_record.get("niche"),
        "duration_seconds": video_record.get("duration_seconds"),
        "viral_score": video_record.get("viral_score"),
        "low_fan_ratio": video_record.get("low_fan_ratio"),
        "title_zh": video_record.get("title"),
        "ocr_rescued_cues": ocr_rescued_count,
        "hook_vi": translated["hook_vi"],
        "summary_vi": translated["summary_vi"],
        "caption_vi": translated["caption_vi"],
        "hashtags_vi": translated["hashtags_vi"],
        "asr_engine": asr_engine,
        "translator": translated["translator"],
        "bgm_separated": bgm_info["separated"],
        "ocr_status": ocr_data.get("status"),
        "subtitle_zone_box": ocr_data.get("subtitle_zone_box"),
        "header_zone_box": ocr_data.get("header_zone_box"),
        "files": {
            "source_mp4": str(target_mp4),
            "bgm_wav": bgm_info["bgm_path"],
            "vocals_wav": bgm_info["vocals_path"],
            "script_zh_srt": str(srt_zh),
            "script_vi_srt": str(srt_vi),
            "dub_draft_mp3": str(draft_mp3) if draft_mp3 else None,
            "ocr_mask_json": ocr_info.get("mask_path"),
            "ocr_mask_preview": ocr_info.get("preview_path"),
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


def _probe_duration(media_path: Path) -> float:
    """Đọc tổng thời lượng (giây) của file MP4/WAV bằng ffprobe."""
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(media_path),
        ],
        capture_output=True,
        text=True,
        timeout=20,
    )
    try:
        return max(0.0, float((proc.stdout or "0").strip()))
    except ValueError:
        return 0.0


def plan_auto_split_ranges(
    segments: list[dict[str, Any]],
    total_duration: float,
    *,
    target_sec: float = 60.0,
    min_part_sec: float = 20.0,
) -> list[dict[str, Any]]:
    """Tự động chia video dài thành các phần ~target_sec giây đúng tại ranh giới câu thoại SRT (không cắt ngang câu)."""
    target = max(15.0, float(target_sec))
    min_part = max(5.0, min(float(min_part_sec), target * 0.6))
    total = max(0.0, float(total_duration))

    if not segments:
        if total <= 0:
            return []
        ranges: list[dict[str, Any]] = []
        cursor = 0.0
        idx = 1
        while cursor < total:
            end = min(total, cursor + target)
            # Nếu đoạn cuối còn dư ngắn hơn min_part thì gộp luôn vào phần hiện tại
            if 0 < (total - end) < min_part:
                end = total
            ranges.append({"label": f"P{idx}", "start": round(cursor, 3), "end": round(end, 3)})
            cursor = end
            idx += 1
        return ranges

    ordered = sorted(segments, key=lambda s: float(s.get("start", 0.0)))
    last_end = max(total, float(ordered[-1].get("end", 0.0)))
    ranges = []
    part_start = 0.0
    part_end = 0.0
    idx = 1

    for seg in ordered:
        s_start = float(seg.get("start", 0.0))
        s_end = max(s_start, float(seg.get("end", s_start)))
        # Cho biên mềm +10% quanh target để không cắt vụn đoạn gần chạm ngưỡng (vd 62s vẫn giữ trọn 1 phần)
        if part_end > part_start and (s_end - part_start) > (target * 1.10) and (part_end - part_start) >= min_part:
            ranges.append({"label": f"P{idx}", "start": round(part_start, 3), "end": round(part_end, 3)})
            idx += 1
            part_start = part_end
        part_end = max(part_end, s_end)

    final_end = max(part_end, last_end)
    if final_end > part_start:
        # Nếu phần cuối ngắn hơn min_part và đã có phần trước đó -> gộp vào phần trước để không bị đuôi cụt
        if ranges and (final_end - part_start) < min_part:
            ranges[-1]["end"] = round(final_end, 3)
        else:
            ranges.append({"label": f"P{idx}", "start": round(part_start, 3), "end": round(final_end, 3)})
    return ranges


def slice_segments_for_window(
    segments: list[dict[str, Any]],
    start_sec: float,
    end_sec: float,
) -> list[dict[str, Any]]:
    """Lọc và dời timestamp các câu thoại nằm trong [start_sec, end_sec] về mốc bắt đầu 00:00:00,000."""
    sliced: list[dict[str, Any]] = []
    part_len = max(0.1, end_sec - start_sec)
    new_id = 1
    for seg in segments:
        s = float(seg.get("start", 0.0))
        e = float(seg.get("end", s))
        # Chỉ lấy câu có ít nhất 0.15s giao với khoảng cắt
        ov_start = max(s, start_sec)
        ov_end = min(e, end_sec)
        if (ov_end - ov_start) < 0.15:
            continue
        rel_start = max(0.0, round(ov_start - start_sec, 3))
        rel_end = min(part_len, max(rel_start + 0.25, round(ov_end - start_sec, 3)))
        sliced.append(
            {
                **seg,
                "id": new_id,
                "start": rel_start,
                "end": rel_end,
            }
        )
        new_id += 1
    return sliced


def _cut_video_segment(src_mp4: Path, dst_mp4: Path, start_sec: float, end_sec: float) -> None:
    """Cắt video chuẩn xác từng khung hình (re-encode nhẹ để không lệch tiếng ở ranh giới keyframe)."""
    dur = max(0.2, end_sec - start_sec)
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-ss", f"{start_sec:.3f}",
            "-i", str(src_mp4),
            "-t", f"{dur:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
            str(dst_mp4),
        ],
        check=True,
        capture_output=True,
        timeout=240,
    )


def _cut_audio_segment(src_wav: Path, dst_wav: Path, start_sec: float, end_sec: float) -> None:
    dur = max(0.2, end_sec - start_sec)
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-ss", f"{start_sec:.3f}",
            "-i", str(src_wav),
            "-t", f"{dur:.3f}",
            "-acodec", "pcm_s16le",
            str(dst_wav),
        ],
        check=True,
        capture_output=True,
        timeout=120,
    )


def split_predub_bundle(
    *,
    bundle_dir: Path,
    settings: DouyinSettings,
    parts: Optional[list[dict[str, Any]]] = None,
    auto_split: bool = False,
    target_part_sec: float = 60.0,
    min_part_sec: float = 20.0,
    generate_draft_tts: bool = True,
) -> dict[str, Any]:
    """Cắt một gói ready_for_dub (hoặc inbox source.mp4) thành nhiều phần độc lập để Muse AI dựng series."""
    meta_path = bundle_dir / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    src_mp4 = bundle_dir / "source.mp4"
    if not src_mp4.exists():
        raise FileNotFoundError(f"Không tìm thấy source.mp4 trong {bundle_dir}")

    total_duration = _probe_duration(src_mp4) or float(meta.get("duration_seconds") or 0.0)
    segments = list(meta.get("segments") or [])

    if parts:
        plan = []
        for idx, p in enumerate(parts, start=1):
            start = max(0.0, float(p.get("start", 0.0)))
            raw_end = p.get("end")
            end = float(raw_end) if raw_end is not None else total_duration
            if end <= start:
                raise ValueError(f"Khoảng cắt không hợp lệ ở phần {idx}: start={start}, end={end}")
            plan.append(
                {
                    "label": str(p.get("label") or f"P{idx}"),
                    "start": round(start, 3),
                    "end": round(min(end, total_duration) if total_duration > 0 else end, 3),
                    "title_vi": str(p.get("title_vi") or "").strip(),
                }
            )
    elif auto_split:
        plan = plan_auto_split_ranges(
            segments,
            total_duration,
            target_sec=target_part_sec,
            min_part_sec=min_part_sec,
        )
    else:
        raise ValueError("Cần truyền danh sách `parts` trong JSON hoặc bật `--auto` để chia tự động.")

    if not plan:
        raise ValueError("Không tạo được khoảng cắt nào (kiểm tra thời lượng video gốc).")

    bgm_src = bundle_dir / "bgm.wav"
    vocals_src = bundle_dir / "vocals.wav"
    parts_root = bundle_dir / "parts"
    parts_root.mkdir(parents=True, exist_ok=True)

    outputs: list[dict[str, Any]] = []
    total_parts = len(plan)
    for idx, spec in enumerate(plan, start=1):
        label = spec["label"]
        start_s = float(spec["start"])
        end_s = float(spec["end"])
        part_dir = parts_root / f"part_{idx:02d}_{label}"
        part_dir.mkdir(parents=True, exist_ok=True)

        part_mp4 = part_dir / "source.mp4"
        _cut_video_segment(src_mp4, part_mp4, start_s, end_s)

        part_bgm: Optional[Path] = None
        if bgm_src.exists():
            part_bgm = part_dir / "bgm.wav"
            _cut_audio_segment(bgm_src, part_bgm, start_s, end_s)

        part_vocals: Optional[Path] = None
        if vocals_src.exists():
            part_vocals = part_dir / "vocals.wav"
            _cut_audio_segment(vocals_src, part_vocals, start_s, end_s)

        part_segs = slice_segments_for_window(segments, start_s, end_s)
        srt_zh = write_srt(part_segs, part_dir / "script_zh.srt", text_key="text_zh")
        srt_vi = write_srt(part_segs, part_dir / "script_vi.srt", text_key="text_vi")

        draft_mp3: Optional[Path] = None
        if generate_draft_tts and part_segs:
            draft_mp3 = synthesize_draft_voice(
                part_segs, part_dir / "dub_draft.mp3", settings.edge_tts_voice
            )

        part_meta = {
            "short_code": meta.get("short_code") or bundle_dir.name,
            "parent_short_code": meta.get("short_code") or bundle_dir.name,
            "aweme_id": meta.get("aweme_id"),
            "author_name": meta.get("author_name"),
            "author_sec_uid": meta.get("author_sec_uid"),
            "source_query": meta.get("source_query"),
            "niche": meta.get("niche"),
            "part_index": idx,
            "total_parts": total_parts,
            "part_label": label,
            "title_vi": spec.get("title_vi") or f"Phần {idx}/{total_parts} · {meta.get('summary_vi') or ''}".strip(" ·"),
            "start_sec": start_s,
            "end_sec": end_s,
            "duration_seconds": round(end_s - start_s, 3),
            "bgm_separated": bool(meta.get("bgm_separated")),
            "files": {
                "source_mp4": str(part_mp4),
                "bgm_wav": str(part_bgm) if part_bgm else None,
                "vocals_wav": str(part_vocals) if part_vocals else None,
                "script_zh_srt": str(srt_zh),
                "script_vi_srt": str(srt_vi),
                "dub_draft_mp3": str(draft_mp3) if draft_mp3 else None,
            },
            "segments": part_segs,
        }
        part_meta_path = part_dir / "meta.json"
        part_meta_path.write_text(json.dumps(part_meta, ensure_ascii=False, indent=2), encoding="utf-8")

        # Chép & dời mốc ocr_mask.json sang từng phần nếu gói gốc đã quét OCR (tránh phải quét OCR lại!)
        parent_ocr = bundle_dir / "ocr_mask.json"
        if parent_ocr.exists():
            try:
                p_ocr = json.loads(parent_ocr.read_text(encoding="utf-8"))
                shifted_blur: list[dict[str, Any]] = []
                for sp in p_ocr.get("chinese_blur_spans") or []:
                    if not isinstance(sp, dict):
                        continue
                    sp0 = float(sp.get("start", 0.0))
                    sp1 = float(sp.get("end", sp0))
                    if sp1 <= start_s + 0.03 or sp0 >= end_s - 0.03:
                        continue
                    ns = max(0.0, round(sp0 - start_s, 3))
                    ne = min(round(end_s - start_s, 3), round(sp1 - start_s, 3))
                    if ne > ns + 0.03:
                        shifted_blur.append({**sp, "start": ns, "end": ne})
                part_ocr_payload = {
                    **p_ocr,
                    "chinese_blur_spans": shifted_blur,
                    "per_cue_boxes": [],
                }
                (part_dir / "ocr_mask.json").write_text(
                    json.dumps(part_ocr_payload, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
            except Exception:
                pass
        outputs.append(
            {
                "part_index": idx,
                "label": label,
                "start": start_s,
                "end": end_s,
                "duration_seconds": round(end_s - start_s, 3),
                "part_dir": str(part_dir),
                "meta_path": str(part_meta_path),
            }
        )

    # Ghi danh sách parts ngược vào meta.json gốc để Muse tra nhanh
    if meta_path.exists():
        meta["parts"] = outputs
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "bundle_dir": str(bundle_dir),
        "total_duration": round(total_duration, 3),
        "total_parts": total_parts,
        "parts": outputs,
    }
