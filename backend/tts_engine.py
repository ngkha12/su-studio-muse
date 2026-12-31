"""Bộ sinh giọng đọc Tiếng Việt miễn phí theo quy luật 'Mix Random Có Quy Luật' (Edge-TTS + gTTS)."""

from __future__ import annotations

import asyncio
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
from gtts import gTTS

from .config import FFMPEG_BIN
from .models import StoryCard, VoiceModeType

# Tốc độ đọc chuẩn 1.0x = 4.5 âm tiết/giây; mặc định Su Studio là 1.2x = 5.4 âm tiết/giây
BASE_SPS = 4.5
DEFAULT_SPEED_MULT = 1.2
DEFAULT_SPS = round(BASE_SPS * DEFAULT_SPEED_MULT, 2)
MAX_INLINE_PAUSE_SEC = 10.0

# Thẻ dừng chủ ý & chèn SFX ngay trong lời dub:
# - Dừng: "bích phương [dừng 1s] khá bảnh", "[dừng 1.5s]", "[pause 0.8s]"
# - SFX:  "bích phương [sfx: vine_boom] khá bảnh", "[sfx: vine_boom, vol=0.8]", "[sfx: vine_boom, wait]"
_INLINE_PAUSE_RE = re.compile(
    r"\[\s*(?:dừng|dung|nghỉ|nghi|pause|break|wait)\s*(?:[:=]\s*)?(\d+(?:[.,]\d+)?)\s*(?:s|sec|secs|giây|giay)?\s*\]",
    re.IGNORECASE,
)
_INLINE_SFX_RE = re.compile(
    r"\[\s*(sfx(?:_wait)?)\s*(?:[:=]\s*|\s+)([^\[\]]+?)\s*\]",
    re.IGNORECASE,
)
_INLINE_MARKER_RE = re.compile(
    r"(?P<pause>\[\s*(?:dừng|dung|nghỉ|nghi|pause|break|wait)\s*(?:[:=]\s*)?\d+(?:[.,]\d+)?\s*(?:s|sec|secs|giây|giay)?\s*\])"
    r"|(?P<sfx>\[\s*sfx(?:_wait)?\s*(?:[:=]\s*|\s+)[^\[\]]+?\s*\])",
    re.IGNORECASE,
)
_INLINE_VOL_RE = re.compile(r"^(?:(?:vol|volume)\s*[:=]\s*)?(\d+(?:[.,]\d+)?)$", re.IGNORECASE)

# Đủ 6 Persona giọng đọc tự nhiên cho TikTok (100% Miễn phí)
VOICE_PERSONAS: dict[str, dict[str, Any]] = {
    "nam_hong_bien": {
        "id": "nam_hong_bien",
        "label": "Thanh Niên Hóng Biến",
        "engine": "edge",
        "edge_voice": "vi-VN-NamMinhNeural",
        "rate_offset_pct": 2,
        "rate": "+2%",
        "pitch": "+0Hz",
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
        "fallback_tempo": 1.00,
    },
    "chi_google_speed": {
        "id": "chi_google_speed",
        "label": "Chị Google Vô Tri",
        "engine": "gtts",
        "tempo": 1.00,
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
    "chi_google_speed": "chi_google_speed",
    "chi_google": "chi_google_speed",
    "google": "chi_google_speed",
    "chi_google_vo_tri": "chi_google_speed",
    "nam_hong_bien": "nam_hong_bien",
    "thanh_nien_hong_bien": "nam_hong_bien",
    "thanh_nien": "nam_hong_bien",
    "hong_bien": "nam_hong_bien",
    "nam_minh": "nam_hong_bien",
    "nam": "nam_hong_bien",
    "nu_ke_chuyen": "nu_ke_chuyen",
    "chi_dep_ke_phot": "nu_ke_chuyen",
    "chi_dep": "nu_ke_chuyen",
    "ke_phot": "nu_ke_chuyen",
    "hoai_my": "nu_ke_chuyen",
    "nu": "nu_ke_chuyen",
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


def _strip_vi_accents(text: str) -> str:
    """Loại bỏ dấu tiếng Việt để chuẩn hóa tên giọng hoặc từ khóa điều khiển từ Muse AI."""
    s = unicodedata.normalize("NFD", text or "")
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return s.replace("đ", "d").replace("Đ", "D")


def strip_pause_markers(text: str) -> str:
    """Xóa các thẻ điều khiển inline ([dừng 1s], [sfx: vine_boom], ...) để lấy câu văn sạch cho phụ đề/hiển thị."""
    if not text:
        return ""
    cleaned = _INLINE_MARKER_RE.sub(" ", str(text))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = re.sub(r"\s+([,.;:!?…])", r"\1", cleaned)
    return cleaned


strip_dub_markers = strip_pause_markers


def _parse_inline_sfx_spec(tag: str, body: str) -> Optional[dict[str, Any]]:
    """Giải mã nội dung thẻ [sfx: tên_sfx, vol=0.8, wait] thành dict cấu hình chuẩn."""
    parts = [p.strip() for p in re.split(r"[,;|]+", body or "") if p.strip()]
    if not parts:
        return None
    sfx_name = parts[0]
    if not sfx_name:
        return None
    wait = str(tag or "").strip().lower().endswith("_wait")
    volume: Optional[float] = None
    for opt in parts[1:]:
        norm_opt = _strip_vi_accents(opt).strip().lower()
        if norm_opt in {"wait", "cho", "block", "dung", "sync"}:
            wait = True
            continue
        m_vol = _INLINE_VOL_RE.match(opt.strip())
        if m_vol:
            try:
                volume = max(0.0, min(1.5, float(m_vol.group(1).replace(",", "."))))
            except ValueError:
                pass
    return {"sfx": sfx_name, "volume": volume, "wait": wait}


def parse_tts_segments(text: str) -> list[tuple[str, Any]]:
    """
    Tách chuỗi lời dub thành danh sách tuần tự ('text', str), ('pause', float_sec), và ('sfx', dict).
    Ví dụ: 'bích phương [sfx: vine_boom] [dừng 1s] khá bảnh'
      -> [('text', 'bích phương'), ('sfx', {'sfx': 'vine_boom', 'volume': None, 'wait': False}),
          ('pause', 1.0), ('text', 'khá bảnh')].
    """
    raw = str(text or "")
    segments: list[tuple[str, Any]] = []
    pos = 0
    for match in _INLINE_MARKER_RE.finditer(raw):
        before = raw[pos : match.start()].strip()
        if before and re.search(r"[0-9A-Za-zÀ-ỹ]", before):
            segments.append(("text", before))

        token = match.group(0)
        if match.group("pause"):
            pm = _INLINE_PAUSE_RE.fullmatch(token)
            sec = 0.0
            if pm:
                try:
                    sec = float(pm.group(1).replace(",", "."))
                except ValueError:
                    sec = 0.0
            if sec > 0.0:
                clamped = max(0.05, min(MAX_INLINE_PAUSE_SEC, sec))
                if segments and segments[-1][0] == "pause":
                    segments[-1] = ("pause", min(MAX_INLINE_PAUSE_SEC, float(segments[-1][1]) + clamped))
                else:
                    segments.append(("pause", clamped))
        elif match.group("sfx"):
            sm = _INLINE_SFX_RE.fullmatch(token)
            if sm:
                spec = _parse_inline_sfx_spec(sm.group(1), sm.group(2))
                if spec:
                    segments.append(("sfx", spec))
        pos = match.end()

    tail = raw[pos:].strip()
    if tail and re.search(r"[0-9A-Za-zÀ-ỹ]", tail):
        segments.append(("text", tail))
    return segments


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

    valid_pool = set(VOICE_PERSONAS.keys())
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
    if norm_mode in VOICE_PERSONAS or norm_mode in {"mix_rule", "no_tts"}:
        resolved_mode: VoiceModeType = norm_mode  # type: ignore[assignment]
    elif len(allowed) == 1:
        resolved_mode = allowed[0]  # type: ignore[assignment]
    else:
        resolved_mode = "mix_rule"

    norm_op = normalize_voice_token(op_voice)
    if norm_op not in VOICE_PERSONAS:
        norm_op = None

    return resolved_mode, allowed, norm_op


def resolve_speech_sps(
    voice_speed: Any = None,
    speech_sps: Any = None,
    default_sps: float = DEFAULT_SPS,
) -> float:
    """
    Chuẩn hóa tốc độ nói từ Muse AI / CLI về chữ/giây (SPS).
    Mặc định 1.2x (5.4 chữ/giây).
    - 'natural' / 'tu_nhien' / '0' -> 0.0 (giữ nguyên nhịp đọc tự nhiên của engine)
    - Hệ số nhân ('0.9', '1.0x', '1.2x', '1.35', <= 2.5) -> nhân với BASE_SPS (4.5)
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
    """Trả về đầy đủ danh sách 6 giọng đọc miễn phí."""
    return [
        {"id": vid, "label": info["label"], "engine": info["engine"]}
        for vid, info in VOICE_PERSONAS.items()
    ]


def _weighted_pick(rng: random.Random, weights: dict[str, int]) -> str:
    choices = list(weights.keys())
    vals = [max(1, weights[c]) for c in choices]
    return rng.choices(choices, weights=vals, k=1)[0]


def _voice_label(voice_id: str) -> str:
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
    Gán giọng đọc theo quy luật (giọng Muse ghim từng thẻ qua pinned_card_voices luôn được ưu tiên tuyệt đối):
    1. Chủ tus (main_post + author_chain) giữ nhất quán 1 giọng (hoặc op_voice / pinned).
    2. Cùng 1 người bình luận giữ nguyên giọng cũ nếu không trùng liền kề.
    3. Hai thẻ liên tiếp không trùng giọng.
    4. Ưu tiên trọng số giọng phù hợp biểu cảm từng thẻ.
    """
    if not cards:
        return cards

    norm_mode = normalize_voice_token(voice_mode) or "mix_rule"
    valid_pool = set(VOICE_PERSONAS.keys())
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
            existing = user_voice_map.get(card.username)
            if (
                existing in pool
                and (existing != prev_voice or len(pool) == 1)
                and (existing != next_pinned or len(pool) == 1)
            ):
                vid = existing
            else:
                emo = card.emotion or (card.meme.emotion if card.meme else "laugh")
                base_weights: dict[str, int] = {v: 3 for v in pool}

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
    return len(re.findall(r"[0-9A-Za-zÀ-ỹ]+", text or ""))


def _build_atempo_filter(ratio: float) -> list[str]:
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
    target_sps: float = DEFAULT_SPS,
    base_tempo: float = 1.0,
) -> float:
    """Chuẩn hóa file audio về WAV 44100Hz stereo 16-bit, cắt khoảng lặng thừa và chỉnh tốc độ đọc."""
    step1_wav = dst_wav.with_suffix(".step1.wav")
    filters: list[str] = []
    filters.extend(_build_atempo_filter(base_tempo))
    # Cắt khoảng lặng chết đầu/cuối + EQ nhẹ & chuẩn hóa độ lớn -16 LUFS đồng bộ 1:1 với SFX meme
    filters.append(
        "highpass=f=80,"
        "silenceremove=start_periods=1:start_duration=0.02:start_threshold=-48dB,"
        "areverse,silenceremove=start_periods=1:start_duration=0.03:start_threshold=-48dB,areverse,"
        "loudnorm=I=-16:TP=-1.5:LRA=9"
    )

    cmd1 = [
        FFMPEG_BIN, "-y", "-i", str(src_path),
        "-af", ",".join(filters),
        "-ar", "44100", "-ac", "2", "-sample_fmt", "s16", "-c:a", "pcm_s16le",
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
                    FFMPEG_BIN, "-y", "-i", str(step1_wav),
                    "-af", ",".join(tempo_chain),
                    "-ar", "44100", "-ac", "2", "-sample_fmt", "s16", "-c:a", "pcm_s16le",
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
    target_sps: float = DEFAULT_SPS,
) -> float:
    tmp_mp3 = dst_wav.with_suffix(".gtts.mp3")
    tts = gTTS(text=text, lang="vi", slow=False)
    tts.save(str(tmp_mp3))
    try:
        return _normalize_wav_to_reading_speed(
            tmp_mp3, dst_wav, text, target_sps=target_sps, base_tempo=tempo
        )
    finally:
        tmp_mp3.unlink(missing_ok=True)


def get_word_timings_path(wav_path: Path) -> Path:
    """Đường dẫn file JSON lưu mốc thời gian từng từ (WordBoundary) song hành với file WAV TTS."""
    return wav_path.with_suffix(".words.json")


def get_sfx_cues_path(wav_path: Path) -> Path:
    """Đường dẫn file JSON lưu các mốc SFX inline ([sfx: ...]) song hành với file WAV TTS."""
    return wav_path.with_suffix(".sfx.json")


def load_word_timings(wav_path: Path) -> list[dict[str, Any]]:
    """Đọc danh sách mốc thời gian từng từ đã hiệu chuẩn cho file WAV (nếu có)."""
    meta = get_word_timings_path(wav_path)
    if not meta.exists():
        return []
    try:
        data = json.loads(meta.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict) and x.get("text")]
    except Exception:
        pass
    return []


def load_sfx_cues(wav_path: Optional[Path]) -> list[dict[str, Any]]:
    """Đọc danh sách sự kiện SFX inline đã gắn với file WAV TTS (nếu có)."""
    if not wav_path:
        return []
    meta = get_sfx_cues_path(wav_path)
    if not meta.exists():
        return []
    try:
        data = json.loads(meta.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict) and x.get("sfx")]
    except Exception:
        pass
    return []


def _calibrate_and_save_word_timings(
    raw_boundaries: list[dict[str, Any]],
    final_dur: float,
    dst_wav: Path,
) -> None:
    """
    Hiệu chuẩn mốc WordBoundary gốc của Edge-TTS về đúng trục thời gian [0, final_dur]
    sau khi đã cắt khoảng lặng đầu/cuối (silenceremove) và chuẩn tốc độ (atempo).
    """
    if not raw_boundaries or final_dur <= 0.05:
        return
    first_start = min(float(b["start"]) for b in raw_boundaries)
    last_end = max(float(b["end"]) for b in raw_boundaries)
    raw_span = last_end - first_start
    if raw_span <= 0.05:
        return

    calibrated: list[dict[str, Any]] = []
    for b in raw_boundaries:
        s = ((float(b["start"]) - first_start) / raw_span) * final_dur
        e = ((float(b["end"]) - first_start) / raw_span) * final_dur
        s = max(0.0, min(final_dur, s))
        e = max(s + 0.03, min(final_dur, e))
        calibrated.append({
            "text": str(b["text"]).strip(),
            "start": round(s, 4),
            "end": round(e, 4),
        })
    try:
        get_word_timings_path(dst_wav).write_text(
            json.dumps(calibrated, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception:
        pass


async def _synthesize_edge_to_wav(
    text: str,
    dst_wav: Path,
    edge_voice: str,
    rate: str,
    pitch: str,
    target_sps: float = DEFAULT_SPS,
) -> float:
    tmp_mp3 = dst_wav.with_suffix(".edge.mp3")
    last_exc: Optional[Exception] = None
    try:
        for attempt in range(2):
            conn = aiohttp.TCPConnector(family=socket.AF_INET)
            try:
                communicate = edge_tts.Communicate(
                    text=text,
                    voice=edge_voice,
                    rate=rate,
                    pitch=pitch,
                    boundary="WordBoundary",
                    connector=conn,
                )
                raw_boundaries: list[dict[str, Any]] = []

                async def _stream_to_file() -> None:
                    with open(tmp_mp3, "wb") as f_out:
                        async for chunk in communicate.stream():
                            ctype = chunk.get("type")
                            if ctype == "audio":
                                f_out.write(chunk["data"])
                            elif ctype == "WordBoundary":
                                wtxt = str(chunk.get("text") or "").strip()
                                if wtxt:
                                    off_s = float(chunk.get("offset", 0)) / 10_000_000.0
                                    dur_s = float(chunk.get("duration", 0)) / 10_000_000.0
                                    raw_boundaries.append({
                                        "text": wtxt,
                                        "start": off_s,
                                        "end": off_s + max(0.03, dur_s),
                                    })

                await asyncio.wait_for(_stream_to_file(), timeout=24.0)
                final_dur = await asyncio.to_thread(
                    _normalize_wav_to_reading_speed, tmp_mp3, dst_wav, text, target_sps, 1.0
                )
                if raw_boundaries and final_dur > 0.05:
                    _calibrate_and_save_word_timings(raw_boundaries, final_dur, dst_wav)
                return final_dur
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


def _build_proportional_word_timings(
    text: str,
    offset_sec: float,
    duration_sec: float,
) -> list[dict[str, Any]]:
    """Tạo mốc thời gian từ tỷ lệ theo độ dài âm tiết khi engine không trả WordBoundary (vd: gTTS)."""
    tokens = [tok for tok in re.sub(r"\s+", " ", (text or "").strip()).split(" ") if tok]
    if not tokens or duration_sec <= 0.02:
        return []
    weights = [max(1, len(re.sub(r"[^0-9A-Za-zÀ-ỹ]", "", tok))) for tok in tokens]
    total_w = float(sum(weights)) or 1.0
    timings: list[dict[str, Any]] = []
    acc = 0.0
    for tok, w in zip(tokens, weights):
        s = offset_sec + (acc / total_w) * duration_sec
        e = offset_sec + ((acc + w) / total_w) * duration_sec
        e = max(s + 0.03, min(offset_sec + duration_sec, e))
        timings.append({"text": tok, "start": round(s, 4), "end": round(e, 4)})
        acc += w
    return timings


def _resolve_inline_sfx_wait_duration(
    sfx_name: str,
    emotion: str = "laugh",
    exclude_sfx: Optional[set[str]] = None,
) -> float:
    """Đo thời lượng SFX (tối đa 1.65s) khi biên tập bật cờ wait cho thẻ [sfx: ..., wait]."""
    try:
        from .analyzer import resolve_sfx_path
        from .asset_manager import probe_media_info

        sfx_path = resolve_sfx_path(
            sfx_name,
            emotion=emotion,
            exclude_sfx=exclude_sfx,
            allow_default_fallback=False,
        )
        if not sfx_path or not sfx_path.exists():
            return 0.0
        dur = float(probe_media_info(sfx_path).get("duration") or 0.0)
        if dur <= 0.05:
            return 0.0
        return min(1.65, dur)
    except Exception:
        return 0.0


def _stitch_tts_segments_wav(
    items: list[tuple[str, Any]],
    dst_wav: Path,
) -> float:
    """
    Ghép nối tuần tự các đoạn WAV chuẩn (44100Hz stereo 16-bit) xen kẽ khoảng im lặng chính xác từng mili-giây
    và ghi nhận mốc thời gian các sự kiện SFX inline ([sfx: ...]), đồng thời lưu .words.json và .sfx.json.
    items: list gồm ('wav', (wav_path, chunk_text)), ('pause', pause_sec), hoặc ('sfx', spec_dict).
    """
    sample_rate = 44100
    n_channels = 2
    sampwidth = 2
    combined_frames = bytearray()
    combined_words: list[dict[str, Any]] = []
    sfx_cues: list[dict[str, Any]] = []
    cursor_sec = 0.0

    for kind, payload in items:
        if kind == "pause":
            sec = max(0.0, float(payload))
            n_frames = int(round(sec * sample_rate))
            if n_frames > 0:
                combined_frames.extend(b"\x00" * (n_frames * n_channels * sampwidth))
                cursor_sec += n_frames / float(sample_rate)
        elif kind == "sfx":
            spec = dict(payload)
            sfx_cues.append({
                "sfx": str(spec.get("sfx") or "").strip(),
                "offset": round(cursor_sec, 4),
                "volume": spec.get("volume"),
                "wait": bool(spec.get("wait", False)),
            })
        elif kind == "wav":
            wav_path, chunk_text = payload
            if not wav_path.exists():
                continue
            with wave.open(str(wav_path), "rb") as wf:
                if wf.getframerate() != sample_rate or wf.getnchannels() != n_channels or wf.getsampwidth() != sampwidth:
                    continue
                n_frames = wf.getnframes()
                raw = wf.readframes(n_frames)
            if n_frames <= 0:
                continue
            seg_dur = n_frames / float(sample_rate)
            combined_frames.extend(raw)

            seg_words = load_word_timings(wav_path)
            if seg_words:
                for w in seg_words:
                    s = cursor_sec + max(0.0, float(w["start"]))
                    e = cursor_sec + max(float(w["start"]) + 0.03, float(w["end"]))
                    combined_words.append({
                        "text": str(w["text"]).strip(),
                        "start": round(s, 4),
                        "end": round(min(cursor_sec + seg_dur, e), 4),
                    })
            else:
                combined_words.extend(_build_proportional_word_timings(chunk_text, cursor_sec, seg_dur))

            cursor_sec += seg_dur

    # Nếu đoạn dub chỉ có thẻ [sfx: ...] mà không có chữ nào, vẫn ghi 0.12s im lặng để giữ cache & phát SFX
    if not combined_frames and sfx_cues:
        n_pad = int(round(0.12 * sample_rate))
        combined_frames.extend(b"\x00" * (n_pad * n_channels * sampwidth))

    if not combined_frames:
        return 0.0

    with wave.open(str(dst_wav), "wb") as out_wf:
        out_wf.setnchannels(n_channels)
        out_wf.setsampwidth(sampwidth)
        out_wf.setframerate(sample_rate)
        out_wf.writeframes(bytes(combined_frames))

    if combined_words:
        try:
            get_word_timings_path(dst_wav).write_text(
                json.dumps(combined_words, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception:
            pass

    sfx_meta = get_sfx_cues_path(dst_wav)
    if sfx_cues:
        try:
            sfx_meta.write_text(json.dumps(sfx_cues, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass
    else:
        sfx_meta.unlink(missing_ok=True)

    return get_wav_duration(dst_wav)


async def _synthesize_single_chunk_wav(
    spoken: str,
    persona: dict[str, Any],
    dst_wav: Path,
    target_sps: float = DEFAULT_SPS,
) -> float:
    speed_mult = max(0.6, min(2.5, float(target_sps) / BASE_SPS)) if target_sps > 0 else 1.0
    gtts_tempo = (
        max(0.75, min(1.85, float(persona.get("tempo", 1.0)) * speed_mult))
        if target_sps > 0
        else float(persona.get("tempo", 1.0))
    )

    if persona["engine"] == "gtts":
        return await asyncio.to_thread(
            _synthesize_gtts_to_wav, spoken, dst_wav, gtts_tempo, target_sps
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

    # Fallback sang gTTS chuẩn khi Edge-TTS tạm thời gián đoạn
    fallback_tempo = (
        max(0.75, min(1.85, float(persona.get("fallback_tempo", 1.0)) * speed_mult))
        if target_sps > 0
        else float(persona.get("fallback_tempo", 1.0))
    )
    return await asyncio.to_thread(
        _synthesize_gtts_to_wav, spoken, dst_wav, fallback_tempo, target_sps
    )


async def synthesize_voice_wav(
    text: str,
    voice_id: str,
    dst_wav: Path,
    emotion: str = "laugh",
    target_sps: float = DEFAULT_SPS,
    exclude_sfx: Optional[set[str]] = None,
) -> float:
    """
    Tổng hợp giọng đọc WAV chuẩn hóa tốc độ bằng Edge-TTS (fallback tự động sang gTTS).
    Hỗ trợ chèn thẻ dừng & SFX inline theo sự kiện ngay trong lời dub, ví dụ:
      'bích phương [sfx: vine_boom] [dừng 1s] khá bảnh'
    """
    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    spoken = (text or "").strip() or "Nội dung bài viết"

    norm_vid = normalize_voice_token(voice_id) or "nam_hong_bien"
    if norm_vid == "no_tts":
        return 0.0

    persona = VOICE_PERSONAS.get(norm_vid, VOICE_PERSONAS["nam_hong_bien"])
    segments = parse_tts_segments(spoken)
    has_markers = any(kind in {"pause", "sfx"} for kind, _ in segments)
    if not has_markers:
        get_sfx_cues_path(dst_wav).unlink(missing_ok=True)
        return await _synthesize_single_chunk_wav(spoken, persona, dst_wav, target_sps=target_sps)

    tmp_wavs: list[Path] = []
    stitch_items: list[tuple[str, Any]] = []
    try:
        for idx, (kind, val) in enumerate(segments):
            if kind == "pause":
                stitch_items.append(("pause", float(val)))
            elif kind == "sfx":
                stitch_items.append(("sfx", val))
                if val.get("wait"):
                    wait_dur = await asyncio.to_thread(
                        _resolve_inline_sfx_wait_duration,
                        str(val.get("sfx") or ""),
                        emotion,
                        exclude_sfx,
                    )
                    if wait_dur > 0.05:
                        stitch_items.append(("pause", wait_dur))
            else:
                seg_wav = dst_wav.with_name(f"{dst_wav.stem}_pseg{idx:02d}.wav")
                tmp_wavs.append(seg_wav)
                seg_dur = await _synthesize_single_chunk_wav(str(val), persona, seg_wav, target_sps=target_sps)
                if seg_dur > 0.02 and seg_wav.exists():
                    stitch_items.append(("wav", (seg_wav, str(val))))
        return await asyncio.to_thread(_stitch_tts_segments_wav, stitch_items, dst_wav)
    finally:
        for seg_wav in tmp_wavs:
            seg_wav.unlink(missing_ok=True)
            get_word_timings_path(seg_wav).unlink(missing_ok=True)
            get_sfx_cues_path(seg_wav).unlink(missing_ok=True)
