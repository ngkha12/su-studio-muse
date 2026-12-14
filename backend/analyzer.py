"""Tiện ích chuẩn hóa văn bản TTS và ánh xạ kho SFX biểu cảm Việt/quốc tế cho Su Studio (0 AI API)."""

from __future__ import annotations

from collections import deque
from pathlib import Path
import random
import re
from typing import Any, Optional
import unicodedata

from .asset_manager import to_rel_path
from .config import (
    AUDIO_EXTS,
    EMOTION_FALLBACKS,
    EMOTIONS,
    SFX_MEMES_DIR,
    SFX_TRANSITIONS_DIR,
)
from .models import EmotionType, MemeChoice, StoryCard, StoryboardProject

# Bộ nhớ vòng chống lặp SFX liên tiếp
RECENT_SFX_HISTORY: deque[str] = deque(maxlen=10)

# Bảng từ điển mở rộng viết tắt tiếng Việt cơ bản khi Muse không truyền sẵn tts_text
VIET_ABBREV_MAP: dict[str, str] = {
    r"\bko\b": "không",
    r"\bk\b": "không",
    r"\bkhum\b": "không",
    r"\bđc\b": "được",
    r"\bdc\b": "được",
    r"\bny\b": "người yêu",
    r"\bmn\b": "mọi người",
    r"\bmng\b": "mọi người",
    r"\bbt\b": "bình thường",
    r"\bvs\b": "với",
    r"\bj\b": "gì",
    r"\btrc\b": "trước",
    r"\bae\b": "anh em",
    r"\bbh\b": "bây giờ",
    r"\bntn\b": "như thế nào",
    r"\btk\b": "tài khoản",
    r"\bck\b": "chuyển khoản",
    r"\bđh\b": "đại học",
    r"\bcty\b": "công ty",
    r"\bngta\b": "người ta",
}

# Bảng alias SFX biểu cảm Việt/quốc tế (đã bỏ dấu và chuẩn hóa lowercase)
SFX_ALIASES: dict[str, str] = {
    "omg": "omg_wow",
    "oh_my_god": "omg_wow",
    "omg_wow": "omg_wow",
    "oi_zoi_oi": "oi_zoi_oi",
    "oi_doi_oi": "oi_zoi_oi",
    "oi_gioi_oi": "oi_zoi_oi",
    "oizoioi": "oi_zoi_oi",
    "slap": "slap",
    "tat": "slap",
    "bo_tat": "slap",
    "bonk": "bonk",
    "go_dau": "bonk",
    "huh": "huh_cat",
    "huh_cat": "huh_cat",
    "ha": "huh_cat",
    "fahhh": "fahhh",
    "fahh": "fahhh",
    "fah": "fahhh",
    "faah": "fahhh",
    "faaah": "fahhh",
    "vine_boom": "vine_boom",
    "vineboom": "vine_boom",
    "boom": "vine_boom",
    "bruh": "bruh",
    "troi_oi": "troi_oi",
    "troi_dat_oi": "troi_oi",
    "troi_oi_cuu_toi": "troi_oi",
    "cai_gi_day": "cai_gi_day",
    "cai_gi_vay": "cai_gi_day",
    "cai_gi_do": "cai_gi_day",
    "cai_quan_que": "cai_quan_que",
    "cai_quan_que_gi_vay": "cai_quan_que",
    "quan_que": "cai_quan_que",
    "con_cai_nit": "con_cai_nit",
    "cai_nit": "con_cai_nit",
    "ao_that_day": "ao_that_day",
    "ao_ma": "ao_that_day",
    "kha_banh": "ao_that_day",
    "troi_oi_khoan": "troi_oi_khoan_haha",
    "troi_oi_khoan_haha": "troi_oi_khoan_haha",
    "khoan_haha": "troi_oi_khoan_haha",
    "chet_chi_linda": "chet_chi_linda",
    "a_chet_chi_linda": "chet_chi_linda",
    "chi_linda": "chet_chi_linda",
    "chet_cha": "chet_chi_linda",
    "record_scratch": "record_scratch",
    "scratch": "record_scratch",
    "re_dia": "record_scratch",
    "drum_sting": "drum_sting",
    "ba_dum_tss": "drum_sting",
    "badumtss": "drum_sting",
    "trong": "drum_sting",
    "quack": "quack",
    "vit": "quack",
    "cricket": "cricket",
    "de_keu": "cricket",
    "crow": "crow_caw",
    "crow_caw": "crow_caw",
    "qua_keu": "crow_caw",
    "sad_violin": "sad_violin",
    "violin": "sad_violin",
    "emotional_damage": "emotional_damage",
    "dun_dun_dun": "dun_dun_dun",
    "what_the_hell": "what_the_hell",
    "laugh": "laugh_meme",
    "laugh_meme": "laugh_meme",
    "wheeze": "wheeze_laugh",
    "wheeze_laugh": "wheeze_laugh",
    "happy_cat": "happy_cat",
    "yippee": "yippee",
    "anime_wow": "anime_wow",
    "wow": "anime_wow",
    "lets_go": "lets_go",
    "among_us": "among_us",
    "windows_xp": "windows_xp_error",
    "windows_xp_error": "windows_xp_error",
    "fart": "fart_reverb",
    "fart_reverb": "fart_reverb",
    "robert_weide": "robert_weide",
    "to_be_continued": "to_be_continued",
    "spongebob_fail": "spongebob_fail",
    "nani": "nani",
    "oof": "oof",
    "metal_pipe": "metal_pipe",
    "ong_sat": "metal_pipe",
    "sheesh": "sheesh",
    "airhorn": "airhorn",
    "coi": "airhorn",
    "pop": "pop",
    "whoosh": "whoosh",
    "ding": "ding",
    "boing": "boing",
    "shutter": "shutter",
}

SFX_OFF_VALUES = {"none", "off", "mute", "no_sfx", "false", "0", "empty"}


def _strip_accents_token(text: str) -> str:
    """Chuyển chuỗi tiếng Việt có dấu sang token snake_case ASCII để khớp SFX linh hoạt."""
    s = unicodedata.normalize("NFD", str(text or ""))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = s.replace("đ", "d").replace("Đ", "D").strip().lower()
    s = re.sub(r"\.(mp3|wav|m4a|ogg|aac)$", "", s)
    s = re.sub(r"[\s\-/]+", "_", s)
    s = re.sub(r"[^a-z0-9_]", "", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s


def fallback_clean_vietnamese_tts(text: str) -> str:
    """Làm sạch văn bản tiếng Việt cơ bản bằng regex (khi Muse chưa truyền tts_text)."""
    cleaned = re.sub(r"https?://\S+", "", text or "")
    cleaned = re.sub(r"[:;=][)D(P]+", " ", cleaned)
    cleaned = re.sub(r"\)\)+", " ", cleaned)
    cleaned = re.sub(r"^·\s*Tác giả\s*", "", cleaned, flags=re.IGNORECASE)
    for pattern, repl in VIET_ABBREV_MAP.items():
        cleaned = re.sub(pattern, repl, cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or "Nội dung bài viết"


def clean_vietnamese_tts(text: str) -> str:
    """Alias rõ nghĩa cho bộ chuẩn hóa text TTS cục bộ."""
    return fallback_clean_vietnamese_tts(text)


def normalize_ban_tokens(raw: Any) -> set[str]:
    """Chuẩn hóa danh sách tên file/stem SFX bị cấm thành tập chữ thường."""
    if raw is None:
        return set()
    items: list[str] = []
    if isinstance(raw, (list, tuple, set)):
        items = [str(x) for x in raw]
    else:
        s = str(raw).strip()
        if s:
            items = re.split(r"[,;|\n\r]+", s)

    tokens: set[str] = set()
    for item in items:
        t = item.strip().lower()
        if not t:
            continue
        stem = Path(t).stem.lower()
        norm = _strip_accents_token(t)
        tokens.add(t)
        tokens.add(stem)
        if norm:
            tokens.add(norm)
            if norm in SFX_ALIASES:
                tokens.add(SFX_ALIASES[norm])
        if "__" in stem:
            tokens.add(stem.split("__", 1)[1])
    return {t for t in tokens if t}


def is_asset_excluded(path: Path, banned: Optional[set[str]]) -> bool:
    """Kiểm tra file SFX có khớp danh sách loại trừ (exclude_sfx) hay không."""
    if not banned:
        return False
    name = path.name.lower()
    stem = path.stem.lower()
    short_stem = stem.split("__", 1)[1] if "__" in stem else stem
    if name in banned or stem in banned or short_stem in banned:
        return True
    return any(len(tok) >= 4 and tok in stem for tok in banned)


def resolve_default_boom_sfx() -> Optional[Path]:
    """Trả về file SFX mặc định là tiếng Vine Boom gọn gàng."""
    candidates = [
        SFX_TRANSITIONS_DIR / "vine_boom.mp3",
        SFX_MEMES_DIR / "shock__vine_boom.mp3",
        SFX_TRANSITIONS_DIR / "boom_short.mp3",
    ]
    for cand in candidates:
        if cand.exists() and cand.is_file():
            return cand
    return None


def list_all_sfx_files(exclude_sfx: Optional[set[str]] = None) -> tuple[list[Path], list[Path]]:
    """Liệt kê (sfx_transitions, sfx_memes) hợp lệ hiện có trong kho."""
    trans = (
        [
            p for p in sorted(SFX_TRANSITIONS_DIR.iterdir())
            if p.is_file() and p.suffix.lower() in AUDIO_EXTS and not is_asset_excluded(p, exclude_sfx)
        ]
        if SFX_TRANSITIONS_DIR.exists()
        else []
    )
    memes = (
        [
            p for p in sorted(SFX_MEMES_DIR.iterdir())
            if p.is_file() and p.suffix.lower() in AUDIO_EXTS and not is_asset_excluded(p, exclude_sfx)
        ]
        if SFX_MEMES_DIR.exists()
        else []
    )
    return trans, memes


def list_available_sfx_names() -> list[str]:
    """Trả danh sách tên chuẩn các SFX biểu cảm & chuyển cảnh để gửi cho Muse AI trong manifest."""
    trans, memes = list_all_sfx_files()
    seen: set[str] = set()
    names: list[str] = []
    for p in memes + trans:
        stem = p.stem.lower()
        short = stem.split("__", 1)[1] if "__" in stem else stem
        if short not in seen:
            seen.add(short)
            names.append(short)
    return sorted(names)


def _match_single_sfx_in_lists(
    query: str,
    trans_sfx: list[Path],
    meme_sfx: list[Path],
) -> Optional[Path]:
    """Khớp 1 tên SFX (hỗ trợ tiếng Việt có/không dấu, alias, stem đầy đủ hoặc rút gọn)."""
    q_raw = (query or "").strip().lower()
    if not q_raw or q_raw in SFX_OFF_VALUES:
        return None
    norm_q = _strip_accents_token(q_raw)
    target = SFX_ALIASES.get(norm_q, norm_q)

    # Ưu tiên kho SFX biểu cảm trước, sau đó kho transitions
    all_sfx = meme_sfx + trans_sfx
    for p in all_sfx:
        stem = p.stem.lower()
        short_stem = stem.split("__", 1)[1] if "__" in stem else stem
        if q_raw == p.name.lower() or target in {stem, short_stem} or norm_q in {stem, short_stem}:
            return p
    for p in all_sfx:
        stem = p.stem.lower()
        if (target and target in stem) or (norm_q and norm_q in stem):
            return p
    return None


def pick_meme_sfx_for_emotion(
    emotion: str,
    rng: Optional[random.SystemRandom] = None,
    used_sfx: Optional[set[str]] = None,
    allow_fallback_to_any: bool = True,
    exclude_sfx: Optional[set[str]] = None,
) -> Optional[Path]:
    """Chọn ngẫu nhiên 1 SFX phù hợp biểu cảm trong assets/sfx/memes/, tránh lặp liền kề."""
    rng = rng or random.SystemRandom()
    used_sfx = used_sfx if used_sfx is not None else set()
    _, meme_sfx = list_all_sfx_files(exclude_sfx=exclude_sfx)
    all_sfx = [p for p in meme_sfx if "vine_boom" not in p.name.lower()]
    if not all_sfx:
        return None

    emo_norm = emotion if emotion in EMOTIONS else "laugh"
    search_order = [emo_norm] + EMOTION_FALLBACKS.get(emo_norm, [])
    for emo in search_order:
        matched = [p for p in all_sfx if p.name.lower().startswith(f"{emo}__") or emo in p.stem.lower()]
        if not matched:
            continue
        rng.shuffle(matched)
        fresh = [
            p for p in matched
            if to_rel_path(p) not in used_sfx and to_rel_path(p) not in RECENT_SFX_HISTORY
        ]
        if not fresh:
            fresh = [p for p in matched if to_rel_path(p) not in used_sfx]
        picked = (fresh or matched)[0]
        rel = to_rel_path(picked)
        used_sfx.add(rel)
        RECENT_SFX_HISTORY.append(rel)
        return picked

    if allow_fallback_to_any:
        pool = list(all_sfx)
        rng.shuffle(pool)
        fresh = [p for p in pool if to_rel_path(p) not in used_sfx]
        picked = (fresh or pool)[0]
        rel = to_rel_path(picked)
        used_sfx.add(rel)
        RECENT_SFX_HISTORY.append(rel)
        return picked
    return None


def resolve_sfx_path(
    sfx_query: Optional[str],
    emotion: str = "laugh",
    prev_sfx: Optional[Path] = None,
    exclude_sfx: Optional[set[str]] = None,
    allow_default_fallback: bool = False,
) -> Optional[Path]:
    """
    Giải mã tên/chế độ SFX:
    - Trống hoặc 'none'/'off'/'mute': trả None (tắt SFX).
    - 'boom_slap_bonk' / 'bsb': shuffle 3 tiếng vine_boom/slap/bonk không lặp liền kề.
    - 'auto' / 'auto_emotion': chọn SFX biểu cảm phù hợp emotion.
    - 'auto_boom': Vine Boom mặc định.
    - 'random' / 'random_meme_sfx' / 'random_mix' / 'random_all': shuffle kho SFX.
    - Danh sách cách dấu phẩy (vd 'oi_zoi_oi,fahhh,bonk'): shuffle trong danh sách đó.
    - Tên cụ thể (hỗ trợ tiếng Việt có dấu / không dấu: 'ối zồi ôi', 'trời ơi', 'fahhh', 'record scratch', 'drum sting'...).
    """
    raw = str(sfx_query or "").strip()
    if not raw:
        return None
    low = raw.lower()
    if low in SFX_OFF_VALUES:
        return None

    trans_sfx, meme_sfx = list_all_sfx_files(exclude_sfx=exclude_sfx)
    all_sfx = meme_sfx + trans_sfx
    if not all_sfx:
        boom = resolve_default_boom_sfx()
        return None if (boom and is_asset_excluded(boom, exclude_sfx)) else boom

    sys_rng = random.SystemRandom()
    norm_key = _strip_accents_token(low)

    if norm_key in {"boom_slap_bonk", "boom_slap_bonk_shuffle", "boom_slap_bonk_mix", "bsb"}:
        trio: list[Path] = []
        for stem_target in ("vine_boom", "slap", "bonk"):
            m = _match_single_sfx_in_lists(stem_target, trans_sfx, meme_sfx)
            if m and m not in trio:
                trio.append(m)
        src_pool = trio or trans_sfx or all_sfx
        pool = [p for p in src_pool if prev_sfx is None or p.resolve() != prev_sfx.resolve()]
        return sys_rng.choice(pool or src_pool)

    if norm_key in {"auto", "auto_emotion", "emotion"}:
        return pick_meme_sfx_for_emotion(emotion, rng=sys_rng, exclude_sfx=exclude_sfx)

    if norm_key == "auto_boom":
        boom = resolve_default_boom_sfx()
        if boom and not is_asset_excluded(boom, exclude_sfx):
            return boom
        return sys_rng.choice(trans_sfx or all_sfx)

    if "," in raw:
        custom_pool: list[Path] = []
        for part in raw.split(","):
            m = _match_single_sfx_in_lists(part, trans_sfx, meme_sfx)
            if m and m not in custom_pool:
                custom_pool.append(m)
        if custom_pool:
            pool = [p for p in custom_pool if prev_sfx is None or p.resolve() != prev_sfx.resolve()]
            return sys_rng.choice(pool or custom_pool)

    if norm_key == "random_mix":
        src_pool = trans_sfx or all_sfx
        pool = [p for p in src_pool if prev_sfx is None or p.resolve() != prev_sfx.resolve()]
        return sys_rng.choice(pool or src_pool)

    if norm_key in {"random", "random_meme_sfx", "random_all"}:
        src_pool = meme_sfx if (norm_key in {"random", "random_meme_sfx"} and meme_sfx) else all_sfx
        pool = [p for p in src_pool if prev_sfx is None or p.resolve() != prev_sfx.resolve()]
        return sys_rng.choice(pool or src_pool)

    matched = _match_single_sfx_in_lists(raw, trans_sfx, meme_sfx)
    if matched:
        return matched

    if allow_default_fallback:
        boom = resolve_default_boom_sfx()
        if boom and not is_asset_excluded(boom, exclude_sfx):
            return boom
    return None


def prepare_cards_local(
    cards: list[StoryCard],
    default_sfx: Optional[str] = None,
    exclude_sfx: Optional[set[str]] = None,
) -> list[StoryCard]:
    """Chuẩn bị metadata cục bộ (0 AI): giữ nguyên text/emotion/sfx Muse đã truyền, chỉ chuẩn hóa fallback nếu thiếu."""
    prev_sfx: Optional[Path] = None
    for card in cards:
        if not (card.clean_tts_text or "").strip():
            card.clean_tts_text = clean_vietnamese_tts(card.raw_text)

        emo: EmotionType = card.emotion if card.emotion in EMOTIONS else "laugh"
        card.emotion = emo
        if not card.meme:
            card.meme = MemeChoice(enabled=True, emotion=emo, confidence=1.0)
        else:
            card.meme.emotion = emo

        chosen_query = card.sfx if card.sfx is not None else (card.transition_sfx or default_sfx or "")
        if chosen_query:
            resolved = resolve_sfx_path(
                chosen_query,
                emotion=emo,
                prev_sfx=prev_sfx,
                exclude_sfx=exclude_sfx,
                allow_default_fallback=False,
            )
            if resolved:
                prev_sfx = resolved
                card.meme.selected_sfx_path = to_rel_path(resolved)
                card.meme.selected_sfx_name = resolved.name
            else:
                card.meme.selected_sfx_path = None
                card.meme.selected_sfx_name = None
        else:
            card.meme.selected_sfx_path = None
            card.meme.selected_sfx_name = None

    return cards


def build_default_caption(project: StoryboardProject) -> str:
    """Sinh caption mặc định ngắn gọn tiếng Việt (không gọi AI ngoài)."""
    main_txt = (project.cards[0].raw_text if project.cards else "").strip()
    short_title = main_txt.replace("\n", " ")[:120]
    if not short_title:
        return "Chuyện trên Threads hôm nay căng quá mọi người ơi 😂\n#threads #chuyenthreads #xuhuong #tiktokvietnam"
    return (
        f"Chuyện trên Threads: \"{short_title}\" — Đọc tới mấy bình luận bên dưới mà tỉnh cả người 😂\n"
        "#threads #chuyenthreads #dramenthreads #xuhuong #tiktokvietnam #reels"
    )
