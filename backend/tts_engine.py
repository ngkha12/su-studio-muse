"""Bộ sinh giọng đọc Tiếng Việt theo quy luật 'Mix Random Có Quy Luật' (Edge-TTS, gTTS, Gemini TTS)."""

from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
import random
import re
import socket
import subprocess
from typing import Any, Optional
import unicodedata
import wave

import aiohttp
import edge_tts
from google import genai
from google.genai import types
from gtts import gTTS

from .config import FFMPEG_BIN, GEMINI_API_KEY, GEMINI_TTS_MODEL
from .models import StoryCard, VoiceModeType

# Tốc độ đọc chuẩn 1.0x = 4.5 âm tiết/giây (không khóa cứng preset)
BASE_SPS = 4.5

# Đủ 6 Persona giọng đọc tự nhiên cho TikTok (100% Miễn phí, tốc độ nền chuẩn 1.0x)
# Pitch chỉ tinh chỉnh nhẹ (-3Hz..+3Hz) để không bị the thé hoặc méo tiếng
VOICE_PERSONAS: dict[str, dict[str, Any]] = {
    "nam_hong_bien": {
        "id": "nam_hong_bien",
        "label": "Thanh Niên Hóng Biến",
        "engine": "edge",
        "edge_voice": "vi-VN-NamMinhNeural",
        "rate_offset_pct": 2,
        "rate": "+2%",
        "pitch": "+0Hz",
        "gemini_voice": "Puck",
        "fallback_tempo": 1.02,
    },
    "nu_ke_chuyen": {
        "id": "nu_ke_chuyen",
        "label": "Chị Đẹp Kể Phốt",
        "engine": "edge",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "rate_offset_pct": 0,
        "rate": "+0%",
        "pitch": "+0Hz",
        "gemini_voice": "Aoede",
        "fallback_tempo": 1.00,
    },
    "chi_google_speed": {
        "id": "chi_google_speed",
        "label": "Chị Google Vô Tri",
        "engine": "gtts",
        "tempo": 1.00,
        "gemini_voice": "Aoede",
        "fallback_tempo": 1.00,
    },
    "ba_hang_xom": {
        "id": "ba_hang_xom",
        "label": "Bà Hàng Xóm Xéo Xắt",
        "engine": "edge",
        "edge_voice": "vi-VN-HoaiMyNeural",
        "rate_offset_pct": 4,
        "rate": "+4%",
        "pitch": "+3Hz",
        "gemini_voice": "Kore",
        "fallback_tempo": 1.04,
    },
    "khua_tau_hai": {
        "id": "khua_tau_hai",
        "label": "Khứa Tấu Hài Nhây",
        "engine": "edge",
        "edge_voice": "vi-VN-NamMinhNeural",
        "rate_offset_pct": 6,
        "rate": "+6%",
        "pitch": "+3Hz",
        "gemini_voice": "Puck",
        "fallback_tempo": 1.05,
    },
    "ong_chu_tram_cam": {
        "id": "ong_chu_tram_cam",
        "label": "Ông Chú Bất Lực",
        "engine": "edge",
        "edge_voice": "vi-VN-NamMinhNeural",
        "rate_offset_pct": -4,
        "rate": "-4%",
        "pitch": "-3Hz",
        "gemini_voice": "Charon",
        "fallback_tempo": 0.98,
    },
}

_VOICE_ALIASES: dict[str, str] = {
    "mix_rule": "mix_rule",
    "mix": "mix_rule",
    "random": "mix_rule",
    "auto": "mix_rule",
    "all": "mix_rule",
    "no_tts": "no_tts",
    "off": "no_tts",
    "mute": "no_tts",
    "none": "no_tts",
    "tat_giong": "no_tts",
    "sfx": "no_tts",
    "chi_sfx": "no_tts",
    "gemini_cam_xuc": "gemini_cam_xuc",
    "gemini_tts": "gemini_cam_xuc",
    "gemini": "gemini_cam_xuc",
    "ai": "gemini_cam_xuc",
    "chi_google_speed": "chi_google_speed",
    "chi_google": "chi_google_speed",
    "google": "chi_google_speed",
    "chi_google_vo_tri": "chi_google_speed",
    "nam_hong_bien": "nam_hong_bien",
    "thanh_nien_hong_bien": "nam_hong_bien",
    "thanh_nien": "nam_hong_bien",
    "hong_bien": "nam_hong_bien",
    "nam_minh": "nam_hong_bien",
    "nu_ke_chuyen": "nu_ke_chuyen",
    "chi_dep_ke_phot": "nu_ke_chuyen",
    "chi_dep": "nu_ke_chuyen",
    "ke_phot": "nu_ke_chuyen",
    "hoai_my": "nu_ke_chuyen",
    "ba_hang_xom": "ba_hang_xom",
    "ba_hang_xom_xeo_xat": "ba_hang_xom",
    "hang_xom": "ba_hang_xom",
    "xeo_xat": "ba_hang_xom",
    "khua_tau_hai": "khua_tau_hai",
    "khua_tau_hai_nhay": "khua_tau_hai",
    "tau_hai": "khua_tau_hai",
    "ong_chu_tram_cam": "ong_chu_tram_cam",
    "ong_chu_bat_luc": "ong_chu_tram_cam",
    "ong_chu": "ong_chu_tram_cam",
    "bat_luc": "ong_chu_tram_cam",
    "tram_cam": "ong_chu_tram_cam",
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


def _strip_vi_accents(text: str) -> str:
    """Loại bỏ dấu tiếng Việt để chuẩn hóa tên giọng hoặc từ khóa điều khiển từ Muse AI."""
    s = unicodedata.normalize("NFD", text or "")
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return s.replace("đ", "d").replace("Đ", "D")


def normalize_voice_token(raw: Optional[str]) -> Optional[str]:
    """Chuẩn hóa mọi ID hoặc tên gọi tự nhiên của giọng đọc sang voice_id chuẩn."""
    if raw is None:
        return None
    cleaned = _strip_vi_accents(str(raw)).strip().lower()
    cleaned = re.sub(r"[\s\-]+", "_", cleaned)
    cleaned = re.sub(r"[^a-z0-9_]", "", cleaned).strip("_")
    if not cleaned:
        return None
    if cleaned in _VOICE_ALIASES:
        return _VOICE_ALIASES[cleaned]
    if cleaned in VOICE_PERSONAS:
        return cleaned
    return None


def parse_voice_list(raw: Any) -> list[str]:
    """Chuyển chuỗi hoặc mảng giọng đọc (từ Muse AI / CLI) thành danh sách voice_id hợp lệ không trùng."""
    tokens: list[str] = []
    if raw is None:
        return []
    if isinstance(raw, (list, tuple, set)):
        tokens = [str(item) for item in raw]
    else:
        s = str(raw).strip()
        if not s:
            return []
        if s.startswith("[") and s.endswith("]"):
            try:
                loaded = json.loads(s)
                if isinstance(loaded, list):
                    tokens = [str(item) for item in loaded]
                else:
                    tokens = [s]
            except Exception:
                tokens = re.split(r"[,;|]+", s)
        else:
            tokens = re.split(r"[,;|]+", s)

    valid_pool = set(VOICE_PERSONAS.keys()) | {"gemini_cam_xuc"}
    norm_tokens = [normalize_voice_token(tok) for tok in tokens]
    if any(t == "mix_rule" for t in norm_tokens) and not any(t in valid_pool for t in norm_tokens):
        return []

    seen: set[str] = set()
    result: list[str] = []
    for norm in norm_tokens:
        if norm in valid_pool and norm not in seen:
            seen.add(norm)
            result.append(norm)
    return result


def resolve_voice_selection(
    voice_mode: Optional[str] = None,
    voices: Any = None,
    op_voice: Optional[str] = None,
) -> tuple[VoiceModeType, list[str], Optional[str]]:
    """Giải mã linh hoạt cấu hình chế độ giọng, tập giọng được phép và giọng chủ tus."""
    allowed = parse_voice_list(voices)
    raw_mode_str = str(voice_mode or "").strip()

    # Trường hợp voice_mode chứa danh sách nhiều giọng cách nhau bằng dấu phẩy
    if raw_mode_str and (
        any(sep in raw_mode_str for sep in (",", ";", "|"))
        or raw_mode_str.startswith("[")
    ):
        mode_list = parse_voice_list(raw_mode_str)
        if len(mode_list) == 1 and not allowed:
            raw_mode_str = mode_list[0]
        elif mode_list:
            for item in mode_list:
                if item not in allowed:
                    allowed.append(item)
            raw_mode_str = "mix_rule"

    norm_mode = normalize_voice_token(raw_mode_str)
    if norm_mode == "gemini_cam_xuc":
        resolved_mode: VoiceModeType = "gemini_tts"
    elif norm_mode in VOICE_PERSONAS or norm_mode in {"mix_rule", "no_tts"}:
        resolved_mode = norm_mode  # type: ignore[assignment]
    elif len(allowed) == 1:
        single = allowed[0]
        resolved_mode = "gemini_tts" if single == "gemini_cam_xuc" else single  # type: ignore[assignment]
    else:
        resolved_mode = "mix_rule"

    norm_op = normalize_voice_token(op_voice)
    if norm_op not in (set(VOICE_PERSONAS.keys()) | {"gemini_cam_xuc"}):
        norm_op = None

    return resolved_mode, allowed, norm_op


def resolve_speech_sps(
    voice_speed: Any = None,
    speech_sps: Any = None,
    default_sps: float = BASE_SPS,
) -> float:
    """
    Chuẩn hóa tốc độ nói từ Muse AI / CLI về chữ/giây (SPS).
    - 'natural' / 'tu_nhien' / '0' -> 0.0 (giữ nguyên nhịp đọc tự nhiên của engine)
    - Hệ số nhân ('0.9', '1.0x', '1.25x', '1.5', <= 2.5) -> nhân với BASE_SPS (4.5)
    - Giá trị SPS trực tiếp (> 2.5, ví dụ '5.4', '6.8') -> giữ nguyên trong khoảng 2.7..11.0
    """
    for candidate in (voice_speed, speech_sps):
        if candidate is None:
            continue
        raw_s = _strip_vi_accents(str(candidate)).strip().lower()
        if not raw_s:
            continue
        if raw_s in {"natural", "tu_nhien", "tunhien", "goc", "raw", "0", "0x", "0.0", "0.0x"}:
            return 0.0
        has_x = raw_s.endswith("x")
        num_str = raw_s[:-1].strip() if has_x else raw_s
        try:
            val = float(num_str)
        except ValueError:
            continue
        if val <= 0:
            return 0.0
        if has_x or val <= 2.5:
            mult = max(0.6, min(2.5, val))
            return round(mult * BASE_SPS, 2)
        return round(max(2.7, min(11.0, val)), 2)

    return round(float(default_sps), 2)


def format_speed_label(speech_sps: float) -> str:
    """Định dạng chuỗi hiển thị tốc độ nói dễ hiểu cho UI, Telegram và logs."""
    if speech_sps <= 0:
        return "Tự nhiên (gốc)"
    return f"{speech_sps / BASE_SPS:.2f}x ({speech_sps:.1f} chữ/s)"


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


def _voice_label(voice_id: str) -> str:
    if voice_id == "gemini_cam_xuc":
        return "Gemini Cảm Xúc AI"
    if voice_id == "no_tts":
        return "Tắt giọng (Chỉ SFX)"
    return VOICE_PERSONAS.get(voice_id, {}).get("label", voice_id)


def assign_voices_with_rules(
    cards: list[StoryCard],
    op_gender_guess: str = "neutral",
    voice_mode: str = "mix_rule",
    seed: Optional[int] = None,
    allowed_voices: Optional[list[str]] = None,
    op_voice: Optional[str] = None,
    pinned_card_voices: Optional[dict[str, str]] = None,
) -> list[StoryCard]:
    """
    Gán giọng đọc linh hoạt (tham số payload > phân tích sơ bộ):
    - Hỗ trợ ghim cứng giọng theo từng card_id qua pinned_card_voices (luôn ưu tiên tuyệt đối).
    - Hỗ trợ tắt giọng (no_tts), dùng 1 giọng cố định, hoặc mix theo quy luật trên 6 giọng / allowed_voices.
    1. Chủ tus (main_post + author_chain) giữ đúng 1 giọng nhất quán (hoặc op_voice / pinned nếu chỉ định).
    2. Cùng 1 người comment xuất hiện lại giữ nguyên giọng cũ của người đó nếu không đụng giọng liền kề.
    3. Hai thẻ liên tiếp không trùng giọng (kể cả né giọng đã ghim ở thẻ trước và thẻ kế tiếp).
    4. Trọng số chọn giọng ưu tiên theo nhãn biểu cảm từng câu.
    """
    if not cards:
        return cards

    norm_mode = normalize_voice_token(voice_mode) or "mix_rule"
    valid_pool = set(VOICE_PERSONAS.keys()) | {"gemini_cam_xuc"}
    pinned: dict[str, str] = {}
    for cid, raw_v in (pinned_card_voices or {}).items():
        nv = normalize_voice_token(raw_v)
        if nv in (valid_pool | {"no_tts"}):
            pinned[str(cid)] = nv

    if norm_mode == "no_tts":
        for c in cards:
            vid = pinned.get(c.card_id, "no_tts")
            c.voice_id = vid
            c.voice_label = _voice_label(vid)
        return cards

    norm_op_override = normalize_voice_token(op_voice)
    if norm_op_override not in valid_pool:
        norm_op_override = None

    # Chế độ chọn cố định 1 giọng duy nhất (áp dụng cho bất kỳ giọng nào hoặc Gemini TTS)
    if norm_mode in valid_pool:
        for c in cards:
            if c.card_id in pinned:
                vid = pinned[c.card_id]
            elif norm_op_override and c.role in {"main_post", "author_chain"}:
                vid = norm_op_override
            else:
                vid = norm_mode
            c.voice_id = vid
            c.voice_label = _voice_label(vid)
        return cards

    rng = random.Random(seed)
    pool = [
        v for v in (parse_voice_list(allowed_voices) if allowed_voices else list(VOICE_PERSONAS.keys()))
        if v in valid_pool
    ]
    if not pool:
        pool = list(VOICE_PERSONAS.keys())

    # Quy luật 1: Chọn giọng chủ tus (ưu tiên op_voice chỉ định, nếu không thì chọn hợp giới tính trong pool)
    if norm_op_override:
        chosen_op_voice = norm_op_override
    elif op_gender_guess == "female":
        pref = [v for v in ("nu_ke_chuyen", "chi_google_speed", "ba_hang_xom") if v in pool]
        chosen_op_voice = rng.choice(pref or pool)
    elif op_gender_guess == "male":
        pref = [v for v in ("nam_hong_bien", "khua_tau_hai", "ong_chu_tram_cam") if v in pool]
        chosen_op_voice = rng.choice(pref or pool)
    else:
        pref = [v for v in ("nam_hong_bien", "nu_ke_chuyen", "chi_google_speed") if v in pool]
        chosen_op_voice = rng.choice(pref or pool)

    user_voice_map: dict[str, str] = {}
    prev_voice: Optional[str] = None

    for idx, card in enumerate(cards):
        if card.card_id in pinned:
            vid = pinned[card.card_id]
        elif card.role in {"main_post", "author_chain"}:
            vid = chosen_op_voice
        else:
            next_pinned = pinned.get(cards[idx + 1].card_id) if idx + 1 < len(cards) else None
            # Quy luật 2: Nếu người bình luận đã có giọng nằm trong pool và không đụng thẻ trước/kế tiếp thì giữ lại
            existing = user_voice_map.get(card.username)
            if (
                existing in pool
                and (existing != prev_voice or len(pool) == 1)
                and (existing != next_pinned or len(pool) == 1)
            ):
                vid = existing
            else:
                # Quy luật 3 & 4: Trọng số đồng đều + ưu tiên theo cảm xúc + né prev_voice & next_pinned
                emo = card.meme.emotion if card.meme else "laugh"
                base_weights: dict[str, int] = {v: 3 for v in pool}

                boosts: dict[str, int] = {}
                if emo in {"sarcasm", "cringe"}:
                    boosts = {"chi_google_speed": 4, "ba_hang_xom": 3}
                elif emo in {"laugh", "happy", "approve"}:
                    boosts = {"khua_tau_hai": 4, "chi_google_speed": 3, "nu_ke_chuyen": 2}
                elif emo in {"sad", "angry", "fear"}:
                    boosts = {"ong_chu_tram_cam": 4, "nam_hong_bien": 2, "nu_ke_chuyen": 2}
                else:
                    boosts = {"nam_hong_bien": 3, "chi_google_speed": 2, "nu_ke_chuyen": 2}

                for k, bonus in boosts.items():
                    if k in base_weights:
                        base_weights[k] += bonus

                if prev_voice in base_weights and len(base_weights) > 1:
                    del base_weights[prev_voice]
                if next_pinned in base_weights and len(base_weights) > 1:
                    del base_weights[next_pinned]

                vid = _weighted_pick(rng, base_weights)

        user_voice_map.setdefault(card.username, vid)
        card.voice_id = vid
        card.voice_label = _voice_label(vid)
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
    target_sps: float = BASE_SPS,
    base_tempo: float = 1.0,
) -> float:
    """
    Chuẩn hóa file audio về WAV 44100Hz stereo 16-bit, cắt khoảng lặng thừa đầu/cuối
    và điều chỉnh WSOLA atempo theo tốc độ target_sps yêu cầu (nếu target_sps <= 0 thì giữ tốc độ gốc).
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
    tempo: float = 1.0,
    target_sps: float = BASE_SPS,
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
    target_sps: float = BASE_SPS,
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
    target_sps: float = BASE_SPS,
    voice_name: Optional[str] = None,
    base_tempo: float = 1.0,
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
        contents=f"{style_prompt}. Hãy đọc tự nhiên, rõ ràng câu tiếng Việt sau:\n{text}",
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
            return _normalize_wav_to_reading_speed(tmp_wav, dst_wav, text, target_sps=target_sps, base_tempo=base_tempo)
        else:
            tmp_wav.write_bytes(raw_bytes)
            return _normalize_wav_to_reading_speed(tmp_wav, dst_wav, text, target_sps=target_sps, base_tempo=base_tempo)
    finally:
        tmp_pcm.unlink(missing_ok=True)
        tmp_wav.unlink(missing_ok=True)


async def synthesize_voice_wav(
    text: str,
    voice_id: str,
    dst_wav: Path,
    emotion: str = "laugh",
    target_sps: float = BASE_SPS,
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

    norm_vid = normalize_voice_token(voice_id) or "nam_hong_bien"
    if norm_vid == "no_tts":
        return 0.0

    if target_sps > 0:
        speed_mult = max(0.6, min(2.5, float(target_sps) / BASE_SPS))
    else:
        speed_mult = 1.0

    gemini_tempo = max(0.85, min(1.5, speed_mult)) if target_sps > 0 else 1.0

    if norm_vid == "gemini_cam_xuc":
        try:
            dur = await asyncio.to_thread(
                _synthesize_gemini_tts_to_wav, spoken, dst_wav, emotion, None, target_sps, None, gemini_tempo
            )
            if dur > 0.2:
                return dur
        except Exception:
            pass
        norm_vid = "chi_google_speed" if emotion in {"sarcasm", "cringe"} else "nam_hong_bien"

    persona = VOICE_PERSONAS.get(norm_vid, VOICE_PERSONAS["nam_hong_bien"])
    gtts_tempo = (
        max(0.75, min(1.85, float(persona.get("tempo", 1.0)) * speed_mult))
        if target_sps > 0
        else float(persona.get("tempo", 1.0))
    )

    if persona["engine"] == "gtts":
        return await asyncio.to_thread(
            _synthesize_gtts_to_wav,
            spoken,
            dst_wav,
            gtts_tempo,
            target_sps,
        )

    if target_sps > 0:
        rate_pct = int(round((speed_mult - 1.0) * 100)) + int(persona.get("rate_offset_pct", 0))
        rate_pct = max(-35, min(65, rate_pct))
        dynamic_rate = f"{rate_pct:+d}%"
    else:
        dynamic_rate = persona["rate"]

    try:
        dur = await _synthesize_edge_to_wav(
            spoken,
            dst_wav,
            persona["edge_voice"],
            dynamic_rate,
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
            gemini_tempo,
        )
        if dur > 0.2:
            return dur
    except Exception:
        pass

    # Fallback 2: Cuối cùng mới dùng gTTS chuẩn (tuyệt đối không pitch-up làm méo giọng)
    fallback_tempo = (
        max(0.75, min(1.85, float(persona.get("fallback_tempo", 1.0)) * speed_mult))
        if target_sps > 0
        else float(persona.get("fallback_tempo", 1.0))
    )
    return await asyncio.to_thread(
        _synthesize_gtts_to_wav,
        spoken,
        dst_wav,
        fallback_tempo,
        target_sps,
    )
