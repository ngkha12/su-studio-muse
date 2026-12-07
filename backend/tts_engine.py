"""Bộ sinh giọng đọc Tiếng Việt theo quy luật 'Mix Random Có Quy Luật' (Edge-TTS, gTTS, Gemini TTS)."""

from __future__ import annotations

import asyncio
import base64
from pathlib import Path
import random
import re
import socket
import subprocess
from typing import Any, Optional
import wave

import aiohttp
import edge_tts
from google import genai
from google.genai import types
from gtts import gTTS

from .config import FFMPEG_BIN, GEMINI_API_KEY, GEMINI_TTS_MODEL
from .models import StoryCard, VoiceModeType

# Đủ 6 Persona giọng đọc tự nhiên cho TikTok (100% Miễn phí, tốc độ chuẩn 1.2x = 5.4 chữ/giây)
# Pitch chỉ tinh chỉnh nhẹ (-3Hz..+3Hz) để không bị the thé hoặc méo tiếng
VOICE_PERSONAS: dict[str, dict[str, Any]] = {
    "nam_hong_bien": {
        "id": "nam_hong_bien",
        "label": "Thanh Niên Hóng Biến",
        "engine": "edge",
        "edge_voice": "vi-VN-NamMinhNeural",
        "rate": "+18%",
        "pitch": "+0Hz",
        "gemini_voice": "Puck",
        "fallback_tempo": 1.25,
    },
    "nu_ke_chuyen": {
        "id": "nu_ke_chuyen",
        "label": "Chị Đẹp Kể Phốt",
        "engine": "edge",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "rate": "+16%",
        "pitch": "+0Hz",
        "gemini_voice": "Aoede",
        "fallback_tempo": 1.24,
    },
    "chi_google_speed": {
        "id": "chi_google_speed",
        "label": "Chị Google Vô Tri",
        "engine": "gtts",
        "tempo": 1.25,
        "gemini_voice": "Aoede",
        "fallback_tempo": 1.25,
    },
    "ba_hang_xom": {
        "id": "ba_hang_xom",
        "label": "Bà Hàng Xóm Xéo Xắt",
        "engine": "edge",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "rate": "+20%",
        "pitch": "+3Hz",
        "gemini_voice": "Kore",
        "fallback_tempo": 1.25,
    },
    "khua_tau_hai": {
        "id": "khua_tau_hai",
        "label": "Khứa Tấu Hài Nhây",
        "engine": "edge",
        "edge_voice": "vi-VN-NamMinhNeural",
        "rate": "+22%",
        "pitch": "+3Hz",
        "gemini_voice": "Puck",
        "fallback_tempo": 1.26,
    },
    "ong_chu_tram_cam": {
        "id": "ong_chu_tram_cam",
        "label": "Ông Chú Bất Lực",
        "engine": "edge",
        "edge_voice": "vi-VN-NamMinhNeural",
        "rate": "+14%",
        "pitch": "-3Hz",
        "gemini_voice": "Charon",
        "fallback_tempo": 1.22,
    },
}

GEMINI_EMOTION_PROMPTS: dict[str, str] = {
    "laugh": "Đọc bằng giọng tiếng Việt vui nhộn, cười cợt, tấu hài nhanh gọn",
    "happy": "Đọc bằng giọng tiếng Việt vui tươi, phấn khích, tràn đầy năng lượng",
    "sad": "Đọc bằng giọng tiếng Việt buồn bã, trầm lắng, đồng cảm",
    "confused": "Đọc bằng giọng tiếng Việt ngơ ngác, khó hiểu, tò mò",
    "angry": "Đọc bằng giọng tiếng Việt bức xúc, cay cú, gay gắt",
    "shock": "Đọc bằng giọng tiếng Việt cực kỳ bất ngờ, hốt hoảng như vừa quay xe gắt",
    "sarcasm": "Đọc bằng giọng tiếng Việt mỉa mai, cà khịa, châm biếm sâu cay",
    "cringe": "Đọc bằng giọng tiếng Việt ngại ngùng, sượng trân, cạn lời",
    "approve": "Đọc bằng giọng tiếng Việt hào hứng, tán thưởng, gật gù đồng ý",
    "fear": "Đọc bằng giọng tiếng Việt hoảng hốt, lo lắng như sắp toang",
}


def get_voice_catalog() -> list[dict[str, str]]:
    """Trả về đầy đủ danh sách giọng đọc để hiển thị trên giao diện."""
    items = [
        {"id": vid, "label": info["label"], "engine": info["engine"]}
        for vid, info in VOICE_PERSONAS.items()
    ]
    items.append({"id": "gemini_cam_xuc", "label": "Gemini Cảm Xúc AI", "engine": "gemini"})
    return items


def _weighted_pick(rng: random.Random, weights: dict[str, int]) -> str:
    """Chọn ngẫu nhiên có trọng số theo bảng điểm."""
    choices = list(weights.keys())
    vals = [max(1, weights[c]) for c in choices]
    return rng.choices(choices, weights=vals, k=1)[0]


def assign_voices_with_rules(
    cards: list[StoryCard],
    op_gender_guess: str = "neutral",
    voice_mode: VoiceModeType = "mix_rule",
    seed: Optional[int] = None,
) -> list[StoryCard]:
    """
    Gán giọng đọc theo cơ chế 'Mix Random Có Quy Luật' trên đủ 6 giọng thư viện:
    1. Chủ tus (main_post + toàn bộ author_chain) giữ đúng 1 giọng nhất quán.
    2. Cùng 1 người comment xuất hiện lại giữ nguyên giọng cũ của người đó.
    3. Hai thẻ liên tiếp KHÔNG trùng giọng.
    4. Trọng số chọn giọng ưu tiên theo nhãn biểu cảm từng câu.
    """
    if not cards:
        return cards

    if voice_mode == "no_tts":
        for c in cards:
            c.voice_id = "no_tts"
            c.voice_label = "Tắt giọng (Chỉ SFX)"
        return cards

    if voice_mode == "chi_google":
        for c in cards:
            c.voice_id = "chi_google_speed"
            c.voice_label = VOICE_PERSONAS["chi_google_speed"]["label"]
        return cards

    if voice_mode == "gemini_tts":
        for c in cards:
            c.voice_id = "gemini_cam_xuc"
            c.voice_label = "Gemini Cảm Xúc AI"
        return cards

    rng = random.Random(seed)

    # Quy luật 1: Chọn giọng chủ tus theo giới tính dự đoán
    if op_gender_guess == "female":
        op_voice = rng.choice(["nu_ke_chuyen", "chi_google_speed"])
    elif op_gender_guess == "male":
        op_voice = rng.choice(["nam_hong_bien", "khua_tau_hai"])
    else:
        op_voice = rng.choice(["nam_hong_bien", "nu_ke_chuyen", "chi_google_speed"])

    user_voice_map: dict[str, str] = {}
    prev_voice: Optional[str] = None

    for card in cards:
        if card.role in {"main_post", "author_chain"}:
            vid = op_voice
            user_voice_map[card.username] = vid
        else:
            # Quy luật 2: Nếu người bình luận đã có giọng và không trùng giọng ngay trước thì giữ lại
            existing = user_voice_map.get(card.username)
            if existing in VOICE_PERSONAS and existing != prev_voice:
                vid = existing
            else:
                # Quy luật 3 & 4: Cấm trùng prev_voice + Ưu tiên theo cảm xúc
                emo = card.meme.emotion if card.meme else "laugh"
                base_weights: dict[str, int] = {
                    "chi_google_speed": 3,
                    "nam_hong_bien": 3,
                    "nu_ke_chuyen": 2,
                    "khua_tau_hai": 3,
                    "ba_hang_xom": 2,
                    "ong_chu_tram_cam": 2,
                }
                if emo in {"sarcasm", "cringe"}:
                    base_weights["chi_google_speed"] += 4
                    base_weights["ba_hang_xom"] += 3
                elif emo in {"laugh", "happy", "approve"}:
                    base_weights["khua_tau_hai"] += 4
                    base_weights["chi_google_speed"] += 3
                elif emo in {"sad", "angry", "fear"}:
                    base_weights["ong_chu_tram_cam"] += 4
                    base_weights["nam_hong_bien"] += 2
                else:
                    base_weights["nam_hong_bien"] += 3
                    base_weights["chi_google_speed"] += 2

                # Loại bỏ giọng liền trước
                if prev_voice in base_weights and len(base_weights) > 1:
                    del base_weights[prev_voice]

                vid = _weighted_pick(rng, base_weights)
                user_voice_map.setdefault(card.username, vid)

        card.voice_id = vid
        card.voice_label = VOICE_PERSONAS.get(vid, {}).get("label", vid)
        prev_voice = vid

    return cards


def get_wav_duration(wav_path: Path) -> float:
    """Đo chính xác độ dài (giây) của file WAV PCM bằng thư viện chuẩn wave."""
    if not wav_path.exists():
        return 0.0
    try:
        with wave.open(str(wav_path), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            return frames / float(rate) if rate > 0 else 0.0
    except Exception:
        return 0.0


def _count_vietnamese_syllables(text: str) -> int:
    """Đếm số âm tiết (chữ) tiếng Việt để tính tốc độ đọc chuẩn."""
    return len(re.findall(r"[0-9A-Za-zÀ-ỹ]+", text or ""))


def _build_atempo_filter(ratio: float) -> list[str]:
    """Tạo chuỗi filter atempo an toàn cho mọi tỷ lệ tốc độ (FFmpeg giới hạn 0.5..2.0 mỗi bước)."""
    r = max(0.55, min(3.2, float(ratio)))
    parts: list[str] = []
    while r > 1.95:
        parts.append("atempo=1.950")
        r /= 1.95
    while r < 0.55:
        parts.append("atempo=0.550")
        r /= 0.55
    if abs(r - 1.0) > 0.02:
        parts.append(f"atempo={r:.3f}")
    return parts


def _normalize_wav_to_reading_speed(
    src_path: Path,
    dst_wav: Path,
    spoken_text: str,
    target_sps: float = 5.4,
    base_tempo: float = 1.0,
) -> float:
    """
    Chuẩn hóa file audio về WAV 44100Hz stereo 16-bit, cắt khoảng lặng thừa đầu/cuối
    và co giãn tốc độ WSOLA atempo sao cho giọng đọc đạt mặc định 1.2x (5.4 chữ/giây).
    """
    step1_wav = dst_wav.with_suffix(".step1.wav")
    filters: list[str] = []
    filters.extend(_build_atempo_filter(base_tempo))

    # Chỉ cắt khoảng lặng chết ở đầu và cuối câu để không nuốt chữ ở giữa
    filters.append(
        "silenceremove=start_periods=1:start_duration=0.02:start_threshold=-48dB,"
        "areverse,silenceremove=start_periods=1:start_duration=0.03:start_threshold=-48dB,areverse"
    )

    cmd1 = [
        FFMPEG_BIN,
        "-y",
        "-i",
        str(src_path),
        "-af",
        ",".join(filters),
        "-ar",
        "44100",
        "-ac",
        "2",
        "-sample_fmt",
        "s16",
        "-c:a",
        "pcm_s16le",
        str(step1_wav),
    ]
    subprocess.run(cmd1, capture_output=True, check=True, timeout=45)

    try:
        raw_dur = get_wav_duration(step1_wav)
        word_count = _count_vietnamese_syllables(spoken_text)
        if word_count >= 2 and raw_dur > 0.22 and target_sps > 0:
            target_dur = (word_count / target_sps) + 0.12
            pace_ratio = max(0.65, min(2.20, raw_dur / target_dur))
            tempo_chain = _build_atempo_filter(pace_ratio)
            if tempo_chain:
                cmd2 = [
                    FFMPEG_BIN,
                    "-y",
                    "-i",
                    str(step1_wav),
                    "-af",
                    ",".join(tempo_chain),
                    "-ar",
                    "44100",
                    "-ac",
                    "2",
                    "-sample_fmt",
                    "s16",
                    "-c:a",
                    "pcm_s16le",
                    str(dst_wav),
                ]
                subprocess.run(cmd2, capture_output=True, check=True, timeout=45)
                return get_wav_duration(dst_wav)

        step1_wav.replace(dst_wav)
        return raw_dur
    finally:
        step1_wav.unlink(missing_ok=True)


def _synthesize_gtts_to_wav(
    text: str,
    dst_wav: Path,
    tempo: float = 1.25,
    target_sps: float = 5.4,
) -> float:
    """Sinh audio bằng gTTS giữ nguyên tông chuẩn (không pitch-up) rồi chuẩn hóa tốc độ."""
    tmp_mp3 = dst_wav.with_suffix(".gtts.mp3")
    tts = gTTS(text=text, lang="vi", slow=False)
    tts.save(str(tmp_mp3))
    try:
        return _normalize_wav_to_reading_speed(
            tmp_mp3, dst_wav, text, target_sps=target_sps, base_tempo=tempo
        )
    finally:
        tmp_mp3.unlink(missing_ok=True)


async def _synthesize_edge_to_wav(
    text: str,
    dst_wav: Path,
    edge_voice: str,
    rate: str,
    pitch: str,
    target_sps: float = 5.4,
) -> float:
    """Sinh audio bằng Microsoft Edge-TTS (IPv4 + timeout 24s) rồi chuẩn hóa tốc độ."""
    tmp_mp3 = dst_wav.with_suffix(".edge.mp3")
    last_exc: Optional[Exception] = None
    try:
        for attempt in range(2):
            conn = aiohttp.TCPConnector(family=socket.AF_INET)
            try:
                communicate = edge_tts.Communicate(
                    text=text, voice=edge_voice, rate=rate, pitch=pitch, connector=conn
                )
                await asyncio.wait_for(communicate.save(str(tmp_mp3)), timeout=24.0)
                return await asyncio.to_thread(
                    _normalize_wav_to_reading_speed, tmp_mp3, dst_wav, text, target_sps, 1.0
                )
            except Exception as exc:
                last_exc = exc
                tmp_mp3.unlink(missing_ok=True)
                if attempt == 0:
                    await asyncio.sleep(0.30)
            finally:
                if not conn.closed:
                    await conn.close()
    finally:
        tmp_mp3.unlink(missing_ok=True)
    raise last_exc or RuntimeError("Edge-TTS không phản hồi")


def _synthesize_gemini_tts_to_wav(
    text: str,
    dst_wav: Path,
    emotion: str = "laugh",
    api_key: Optional[str] = None,
    target_sps: float = 5.4,
    voice_name: Optional[str] = None,
) -> float:
    """Sinh audio biểu cảm tiếng Việt bằng Gemini 2.5 Flash Preview TTS (v1alpha)."""
    key = (api_key or GEMINI_API_KEY).strip()
    if not key:
        raise ValueError("Thiếu GEMINI_API_KEY")

    style_prompt = GEMINI_EMOTION_PROMPTS.get(emotion, GEMINI_EMOTION_PROMPTS["laugh"])
    chosen_voice = voice_name or ("Kore" if emotion in {"sad", "sarcasm", "cringe"} else "Puck")

    client = genai.Client(api_key=key, http_options={"api_version": "v1alpha"})
    response = client.models.generate_content(
        model=GEMINI_TTS_MODEL,
        contents=f"{style_prompt}. Hãy đọc nhanh gọn, tự nhiên câu tiếng Việt sau:\n{text}",
        config=types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=chosen_voice)
                )
            ),
        ),
    )

    inline = response.candidates[0].content.parts[0].inline_data
    raw_bytes = inline.data if isinstance(inline.data, bytes) else base64.b64decode(inline.data)
    mime = (inline.mime_type or "").lower()

    tmp_pcm = dst_wav.with_suffix(".gemini.raw")
    tmp_wav = dst_wav.with_suffix(".gemini.wav")
    try:
        if "pcm" in mime or "l16" in mime or not raw_bytes.startswith(b"RIFF"):
            tmp_pcm.write_bytes(raw_bytes)
            with wave.open(str(tmp_wav), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(24000)
                wf.writeframes(raw_bytes)
            return _normalize_wav_to_reading_speed(tmp_wav, dst_wav, text, target_sps=target_sps, base_tempo=1.18)
        else:
            tmp_wav.write_bytes(raw_bytes)
            return _normalize_wav_to_reading_speed(tmp_wav, dst_wav, text, target_sps=target_sps, base_tempo=1.18)
    finally:
        tmp_pcm.unlink(missing_ok=True)
        tmp_wav.unlink(missing_ok=True)


async def synthesize_voice_wav(
    text: str,
    voice_id: str,
    dst_wav: Path,
    emotion: str = "laugh",
    target_sps: float = 5.4,
) -> float:
    """
    Hàm tổng hợp tạo giọng đọc WAV chuẩn hóa tốc độ cho một câu tiếng Việt.
    Nếu Edge-TTS lỗi trên giọng Nam/Nữ -> fallback ưu tiên sang Gemini TTS đúng giới tính Nam/Nữ trước,
    tránh tình trạng giọng Nam bị biến thành Chị Google tăng pitch.
    """
    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    spoken = (text or "").strip()
    if not spoken:
        spoken = "Nội dung bài viết"

    if voice_id == "no_tts":
        return 0.0

    if voice_id == "gemini_cam_xuc":
        try:
            dur = await asyncio.to_thread(
                _synthesize_gemini_tts_to_wav, spoken, dst_wav, emotion, None, target_sps
            )
            if dur > 0.2:
                return dur
        except Exception:
            pass
        voice_id = "chi_google_speed" if emotion in {"sarcasm", "cringe"} else "nam_hong_bien"

    persona = VOICE_PERSONAS.get(voice_id, VOICE_PERSONAS["nam_hong_bien"])

    if persona["engine"] == "gtts":
        return await asyncio.to_thread(
            _synthesize_gtts_to_wav,
            spoken,
            dst_wav,
            float(persona.get("tempo", 1.25)),
            target_sps,
        )

    try:
        dur = await _synthesize_edge_to_wav(
            spoken,
            dst_wav,
            persona["edge_voice"],
            persona["rate"],
            persona["pitch"],
            target_sps=target_sps,
        )
        if dur > 0.15:
            return dur
    except Exception:
        pass

    # Fallback 1: Thử Gemini TTS với giọng đúng giới tính (Puck/Charon cho nam, Aoede/Kore cho nữ)
    try:
        dur = await asyncio.to_thread(
            _synthesize_gemini_tts_to_wav,
            spoken,
            dst_wav,
            emotion,
            None,
            target_sps,
            persona.get("gemini_voice"),
        )
        if dur > 0.2:
            return dur
    except Exception:
        pass

    # Fallback 2: Cuối cùng mới dùng gTTS chuẩn (tuyệt đối không pitch-up làm méo giọng)
    return await asyncio.to_thread(
        _synthesize_gtts_to_wav,
        spoken,
        dst_wav,
        float(persona.get("fallback_tempo", 1.24)),
        target_sps,
    )
