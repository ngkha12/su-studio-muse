"""Phân tích biểu cảm từng câu bằng Gemini API -> Map & Shuffle Meme/SFX (Mặc định Vine Boom)."""

from __future__ import annotations

from collections import deque
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import random
import re
from typing import Any, Literal, Optional

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from .asset_manager import probe_media_info, to_media_url, to_rel_path
from .config import (
    AUDIO_EXTS,
    EMOTION_FALLBACKS,
    EMOTION_LABELS_VI,
    EMOTIONS,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    IMAGE_EXTS,
    MEMES_DIR,
    SFX_MEMES_DIR,
    SFX_TRANSITIONS_DIR,
    VIDEO_EXTS,
)
from .models import EmotionType, MemeChoice, StoryCard, StoryboardProject

# Bộ nhớ vòng chống lặp meme & SFX giữa các lần bấm liên tiếp
RECENT_MEME_HISTORY: deque[str] = deque(maxlen=18)
RECENT_SFX_HISTORY: deque[str] = deque(maxlen=8)


class SingleCardGeminiResponse(BaseModel):
    """Schema JSON trả về cho TỪNG câu riêng lẻ khi gửi Gemini API."""

    clean_tts_text: str
    emotion: Literal[
        "laugh",
        "happy",
        "sad",
        "confused",
        "angry",
        "shock",
        "sarcasm",
        "cringe",
        "approve",
        "fear",
    ]
    confidence: float = Field(ge=0.0, le=1.0)
    intensity: int = Field(default=3, ge=1, le=5)
    op_gender_guess: Literal["male", "female", "neutral"] = "neutral"
    reason_vi: str


# Bảng từ điển mở rộng viết tắt tiếng Việt dự phòng khi mất mạng hoặc fallback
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
    r"\bvl\b": "vãi lìn",
    r"\bvcl\b": "vãi chưởng",
    r"\btk\b": "tài khoản",
    r"\bck\b": "chuyển khoản",
    r"\bđh\b": "đại học",
    r"\bcty\b": "công ty",
}


def fallback_clean_vietnamese_tts(text: str) -> str:
    """Làm sạch văn bản tiếng Việt cơ bản nếu không gọi được Gemini."""
    cleaned = re.sub(r"https?://\S+", "", text)
    cleaned = re.sub(r"[:;=][)D(P]+", " ", cleaned)
    cleaned = re.sub(r"\)\)+", " ", cleaned)
    cleaned = re.sub(r"^·\s*Tác giả\s*", "", cleaned, flags=re.IGNORECASE)
    for pattern, repl in VIET_ABBREV_MAP.items():
        cleaned = re.sub(pattern, repl, cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or "Nội dung bài viết"


def _heuristic_emotion(text: str) -> tuple[EmotionType, float, str]:
    """Đoán biểu cảm nhanh bằng từ khóa để dự phòng (độ tin cậy 0.55 -> mặc định đánh Vine Boom)."""
    lower = text.lower()
    if any(k in lower for k in ["sợ", "hoảng", "xuất cảnh", "chặn", "toang", "chết rồi", "nợ thuế"]):
        return "fear", 0.55, "Tình huống lo lắng, hơi toang"
    if any(k in lower for k in ["haha", "cười", "hài", "mặn", "xỉu", "=))", ":))"]):
        return "laugh", 0.58, "Nghe khá hài hước và mặn mà"
    if any(k in lower for k in ["tuyệt vời", "hạnh phúc", "chúc mừng", "vui quá", "trúng"]):
        return "happy", 0.56, "Không khí vui vẻ phấn khích"
    if any(k in lower for k in ["quay xe", "sốc", "hoảng hồn", "trời ơi", "thật luôn", "hết hồn"]):
        return "shock", 0.58, "Cú quay xe gây bất ngờ"
    if any(k in lower for k in ["chắc chưa", "khịa", "tưởng", "ảo tưởng", "đỉnh quá ha", "lừa đảo"]):
        return "sarcasm", 0.56, "Giọng điệu cà khịa mỉa mai"
    if any(k in lower for k in ["chạy lẹ", "bào", "tức", "cay", "đấm", "vô lý"]):
        return "angry", 0.58, "Bức xúc trước tình huống vô lý"
    if any(k in lower for k in ["buồn", "khóc", "tội", "thương", "suy", "hủy vé", "tiếc"]):
        return "sad", 0.56, "Tâm trạng buồn và đồng cảm"
    if any(k in lower for k in ["uy tín", "10 điểm", "chuẩn", "đúng rồi", "cảm ơn"]):
        return "approve", 0.56, "Đồng tình, cảm ơn uy tín"
    if any(k in lower for k in ["quê", "sượng", "cạn lời", "im phăng phắc"]):
        return "cringe", 0.55, "Tình huống hơi sượng trân"
    return "confused", 0.52, "Đang load thông tin hơi lú"


def normalize_ban_tokens(raw: Any) -> set[str]:
    """Chuẩn hóa danh sách tên file/stem SFX hoặc meme bị cấm thành tập chữ thường."""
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
        tokens.add(t)
        tokens.add(stem)
        if "__" in stem:
            tokens.add(stem.split("__", 1)[1])
    return {t for t in tokens if t}


def is_asset_excluded(path: Path, banned: Optional[set[str]]) -> bool:
    """Kiểm tra file asset có khớp danh sách loại trừ (exclude_sfx / exclude_memes) hay không."""
    if not banned:
        return False
    name = path.name.lower()
    stem = path.stem.lower()
    short_stem = stem.split("__", 1)[1] if "__" in stem else stem
    if name in banned or stem in banned or short_stem in banned:
        return True
    return any(len(tok) >= 4 and tok in stem for tok in banned)


def _list_meme_files_in_emotion(emotion: str) -> list[Path]:
    """Liệt kê tất cả file meme hợp lệ trong thư mục biểu cảm."""
    emo_dir = MEMES_DIR / emotion
    if not emo_dir.exists():
        return []
    valid_exts = VIDEO_EXTS | IMAGE_EXTS | AUDIO_EXTS
    return [p for p in sorted(emo_dir.iterdir()) if p.is_file() and p.suffix.lower() in valid_exts]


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


def _pick_meme_sfx_for_emotion(
    emotion: str,
    rng: random.SystemRandom,
    used_sfx: set[str],
    allow_fallback_to_any: bool = True,
    exclude_sfx: Optional[set[str]] = None,
) -> Optional[Path]:
    """Tìm và shuffle=True 1 SFX thuộc biểu cảm trong assets/sfx/memes/, hạn chế trùng lặp."""
    if not SFX_MEMES_DIR.exists():
        return None
    all_sfx = [
        p for p in sorted(SFX_MEMES_DIR.iterdir())
        if p.is_file()
        and p.suffix.lower() in AUDIO_EXTS
        and "vine_boom" not in p.name
        and not is_asset_excluded(p, exclude_sfx)
    ]
    if not all_sfx:
        return None

    search_order = [emotion] + EMOTION_FALLBACKS.get(emotion, [])
    for emo in search_order:
        matched = [p for p in all_sfx if p.name.startswith(f"{emo}__") or emo in p.stem.lower()]
        if not matched:
            continue
        rng.shuffle(matched)
        fresh = [
            p for p in matched
            if to_rel_path(p) not in used_sfx and to_rel_path(p) not in RECENT_SFX_HISTORY
        ]
        if not fresh:
            fresh = [p for p in matched if to_rel_path(p) not in used_sfx]
        pool = fresh or matched
        picked = pool[0]
        rel = to_rel_path(picked)
        used_sfx.add(rel)
        RECENT_SFX_HISTORY.append(rel)
        return picked

    if allow_fallback_to_any:
        pool = list(all_sfx)
        rng.shuffle(pool)
        fresh = [p for p in pool if to_rel_path(p) not in used_sfx]
        picked = (fresh or pool)[0]
        used_sfx.add(to_rel_path(picked))
        RECENT_SFX_HISTORY.append(to_rel_path(picked))
        return picked
    return None


def pick_sfx_for_card(
    emotion: str,
    confidence: float,
    confidence_threshold: float = 0.80,
    used_sfx: Optional[set[str]] = None,
    rng: Optional[random.SystemRandom] = None,
    exclude_sfx: Optional[set[str]] = None,
) -> Optional[Path]:
    """
    Quy tắc chọn SFX sau mỗi câu/thẻ:
    - Nếu Gemini tin cậy cao (confidence >= confidence_threshold): shuffle=True từ SFX của biểu cảm đó.
    - Nếu không chắc chắn (< threshold): mặc định luôn dùng Vine Boom.
    """
    rng = rng or random.SystemRandom()
    used_sfx = used_sfx if used_sfx is not None else set()
    boom_sfx = resolve_default_boom_sfx()
    if boom_sfx and is_asset_excluded(boom_sfx, exclude_sfx):
        boom_sfx = None

    if confidence >= confidence_threshold:
        picked = _pick_meme_sfx_for_emotion(
            emotion, rng, used_sfx, allow_fallback_to_any=False, exclude_sfx=exclude_sfx
        )
        if picked is not None:
            return picked

    return boom_sfx


def pick_memes_for_cards(
    cards: list[StoryCard],
    confidence_threshold: float = 0.80,
    exclude_sfx: Optional[set[str]] = None,
    exclude_memes: Optional[set[str]] = None,
) -> list[StoryCard]:
    """
    Map biểu cảm từng thẻ -> shuffle=True ngẫu nhiên meme & SFX trong thư viện:
    - Tuyệt đối không lặp cùng 1 meme trong 1 video và ưu tiên tránh meme vừa dùng gần đây.
    - Gán kèm selected_sfx_path (Vine Boom mặc định nếu confidence < 0.80, hoặc SFX biểu cảm shuffle nếu chắc chắn).
    """
    rng = random.SystemRandom()
    used_memes: set[str] = set()
    used_sfx: set[str] = set()

    for idx, card in enumerate(cards):
        is_last_op_card = (
            card.role in {"main_post", "author_chain"}
            and (idx + 1 >= len(cards) or cards[idx + 1].role == "comment")
        )
        emotion = card.meme.emotion if card.meme.emotion in EMOTIONS else "laugh"
        conf = float(card.meme.confidence if card.meme else 0.0)

        # Luôn chọn SFX theo quy tắc Vine Boom / High-Confidence Shuffle cho MỌI thẻ
        sfx_path = pick_sfx_for_card(
            emotion=emotion,
            confidence=conf,
            confidence_threshold=confidence_threshold,
            used_sfx=used_sfx,
            rng=rng,
            exclude_sfx=exclude_sfx,
        )
        if sfx_path is not None:
            card.meme.selected_sfx_path = to_rel_path(sfx_path)
            card.meme.selected_sfx_name = sfx_path.name
        else:
            card.meme.selected_sfx_path = None
            card.meme.selected_sfx_name = None

        # Chỉ giữ mặc định chèn meme hình sau phần kết bài chính & sau từng comment cấp 1
        if not is_last_op_card and card.role != "comment":
            card.meme.enabled = False
            continue

        card.meme.enabled = True
        search_order = [emotion] + EMOTION_FALLBACKS.get(emotion, [])

        chosen_path: Optional[Path] = None
        for emo in search_order:
            candidates = [
                p for p in _list_meme_files_in_emotion(emo)
                if not is_asset_excluded(p, exclude_memes)
            ]
            if not candidates:
                continue
            rng.shuffle(candidates)
            fresh_global = [
                p for p in candidates
                if to_rel_path(p) not in used_memes and to_rel_path(p) not in RECENT_MEME_HISTORY
            ]
            fresh_video = [p for p in candidates if to_rel_path(p) not in used_memes]
            pool = fresh_global or fresh_video or candidates
            videos = [p for p in pool if p.suffix.lower() in VIDEO_EXTS]
            sub_pool = videos if videos else pool
            rng.shuffle(sub_pool)
            chosen_path = sub_pool[0]
            break

        if chosen_path is not None:
            rel = to_rel_path(chosen_path)
            used_memes.add(rel)
            RECENT_MEME_HISTORY.append(rel)
            ext = chosen_path.suffix.lower()
            if ext in VIDEO_EXTS:
                kind = "video"
            elif ext in IMAGE_EXTS:
                kind = "image"
            else:
                kind = "audio"

            needs_sfx = kind in {"image", "audio"}
            if kind == "video":
                info = probe_media_info(chosen_path)
                needs_sfx = not info.get("has_audio", False)

            fb_sfx = (
                _pick_meme_sfx_for_emotion(emotion, rng, used_sfx, exclude_sfx=exclude_sfx)
                if needs_sfx
                else None
            )
            card.meme.meme_path = rel
            card.meme.meme_url = to_media_url(chosen_path)
            card.meme.meme_kind = kind
            card.meme.meme_name = chosen_path.name
            card.meme.fallback_sfx_path = to_rel_path(fb_sfx) if fb_sfx else None
        else:
            if sfx_path:
                card.meme.fallback_sfx_path = to_rel_path(sfx_path)
                card.meme.meme_kind = "audio"
                card.meme.meme_name = sfx_path.name
                card.meme.meme_url = to_media_url(sfx_path)

    return cards


def _build_emotion_menu_text() -> str:
    """Liệt kê danh sách 10 biểu cảm rõ ràng để Gemini chọn đúng 1 nhãn cho từng câu."""
    descriptions = {
        "laugh": "hài hước, mắc cười, tấu hài",
        "happy": "vui vẻ, phấn khích, tích cực",
        "sad": "buồn bã, tiếc nuối, đồng cảm, suy",
        "confused": "khó hiểu, ngơ ngác, lú lẫn, thắc mắc",
        "angry": "tức giận, bức xúc, cay cú, gay gắt",
        "shock": "bất ngờ, sốc nặng, quay xe khét lẹt",
        "sarcasm": "cà khịa, mỉa mai, châm biếm",
        "cringe": "quê độ, sượng trân, cạn lời",
        "approve": "đồng tình, khen ngợi, quá chuẩn, cảm ơn uy tín",
        "fear": "hoảng sợ, lo lắng, cảnh báo sắp toang",
    }
    return "\n".join(
        f"- {emo}: {EMOTION_LABELS_VI.get(emo, emo)} ({descriptions.get(emo, '')})"
        for emo in EMOTIONS
    )


def _analyze_single_card_with_gemini(
    client: genai.Client,
    candidate_models: list[str],
    card: StoryCard,
    main_post_context: str,
) -> tuple[Optional[SingleCardGeminiResponse], str]:
    """Gửi TỪNG CÂU / TỪNG THẺ riêng lẻ cho Gemini kèm kho 10 biểu cảm để phân loại + chấm confidence."""
    emotion_menu = _build_emotion_menu_text()
    context_line = (
        f'Bài viết chính mở đầu chuỗi: """{main_post_context[:320]}"""\n'
        if card.role != "main_post" and main_post_context
        else ""
    )
    prompt = (
        "Bạn là biên tập viên meme TikTok Việt Nam.\n"
        "Hãy đọc KỸ CÂU DƯỚI ĐÂY và chọn 1 biểu cảm phù hợp nhất từ kho biểu cảm cố định.\n\n"
        f"{context_line}"
        f'Câu cần phân loại (vai trò="{card.role}", tác giả="@{card.username}"):\n'
        f'"""{card.raw_text}"""\n\n'
        "KHO BIỂU CẢM CỐ ĐỊNH (CHỌN ĐÚNG 1 MÃ):\n"
        f"{emotion_menu}\n\n"
        "YÊU CẦU TRẢ VỀ JSON:\n"
        "- emotion: chọn 1 mã trong 10 mã trên.\n"
        "- confidence: mức độ chắc chắn cảm xúc từ 0.0 đến 1.0 (hãy chấm thật khắt khe và đa dạng trong khoảng 0.45..0.95: "
        "CHỈ đặt >= 0.82 khi câu mang cảm xúc CỰC KỲ MẠNH RÕ RỆT như chửi thề bức xúc, cười sặc sụa, sốc tột độ, cà khịa cực gắt; "
        "với các câu hỏi thông thường, khuyên nhủ nhẹ, chia sẻ bình tĩnh hay trả lời trung tính HÃY ĐẶT <= 0.72 để âm thanh dùng Vine Boom mặc định).\n"
        "- intensity: mức độ mạnh 1..5.\n"
        "- clean_tts_text: viết lại câu tiếng Việt thật tự nhiên để máy đọc: dịch toàn bộ viết tắt "
        "(ko/k->không, đc/dc->được, mn->mọi người, ny->người yêu, bh->bây giờ, b->bạn, ngta->người ta...), bỏ ký tự ':))', '=))', URL rác.\n"
        "- op_gender_guess: 'male', 'female' hoặc 'neutral' theo cách xưng hô.\n"
        "- reason_vi: giải thích ngắn gọn 4-8 chữ tiếng Việt."
    )

    last_exc: Optional[Exception] = None
    for idx_m, cand_model in enumerate(candidate_models):
        try:
            resp = client.models.generate_content(
                model=cand_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=SingleCardGeminiResponse,
                    temperature=0.35 + idx_m * 0.05,
                ),
            )
            parsed = SingleCardGeminiResponse.model_validate_json(resp.text)
            return parsed, cand_model
        except Exception as exc:
            last_exc = exc
            continue
    return None, str(last_exc or "Gemini lỗi")


def analyze_thread_emotions(
    cards: list[StoryCard],
    api_key: Optional[str] = None,
    model_name: Optional[str] = None,
    confidence_threshold: float = 0.80,
    exclude_sfx: Optional[set[str]] = None,
    exclude_memes: Optional[set[str]] = None,
) -> tuple[str, list[StoryCard], bool, str]:
    """
    Gửi TỪNG CÂU một tới Gemini Free API + danh sách 10 biểu cảm để lấy emotion & confidence,
    sau đó map từ biểu cảm -> shuffle=True chọn meme không trùng & SFX (Vine Boom mặc định nếu chưa chắc).
    """
    key = (api_key or GEMINI_API_KEY or os.getenv("GEMINI_API_KEY", "")).strip()
    model = (model_name or GEMINI_MODEL or "gemini-2.5-flash").strip()

    if not cards:
        return "neutral", cards, False, "Danh sách thẻ trống."

    last_op_idx = 0
    for idx, c in enumerate(cards):
        if c.role in {"main_post", "author_chain"}:
            last_op_idx = idx

    main_context = cards[0].raw_text.strip()

    if not key:
        for idx, c in enumerate(cards):
            emo, conf, reason = _heuristic_emotion(c.raw_text)
            c.clean_tts_text = fallback_clean_vietnamese_tts(c.raw_text)
            c.meme = MemeChoice(
                enabled=(idx == last_op_idx) or (c.role == "comment"),
                emotion=emo,
                confidence=conf,
                intensity=3,
                reason_vi=reason,
            )
        pick_memes_for_cards(
            cards,
            confidence_threshold=confidence_threshold,
            exclude_sfx=exclude_sfx,
            exclude_memes=exclude_memes,
        )
        return "neutral", cards, False, "Thiếu GEMINI_API_KEY, đã dùng bộ phân loại dự phòng (mặc định Vine Boom)."

    client = genai.Client(api_key=key)
    candidate_models: list[str] = []
    for m in [model, "gemini-2.5-flash-lite", "gemini-flash-latest"]:
        if m and m not in candidate_models:
            candidate_models.append(m)

    def worker(idx_card: tuple[int, StoryCard]) -> tuple[int, Optional[SingleCardGeminiResponse], str]:
        i, card = idx_card
        parsed, info = _analyze_single_card_with_gemini(client, candidate_models, card, main_context)
        return i, parsed, info

    results_by_idx: dict[int, tuple[Optional[SingleCardGeminiResponse], str]] = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        for i, parsed, info in pool.map(worker, list(enumerate(cards))):
            results_by_idx[i] = (parsed, info)

    op_gender = "neutral"
    used_models: set[str] = set()
    gemini_ok_count = 0

    for idx, c in enumerate(cards):
        parsed, info = results_by_idx.get(idx, (None, ""))
        should_meme = (idx == last_op_idx) or (c.role == "comment")
        if parsed is not None:
            gemini_ok_count += 1
            used_models.add(info)
            if idx == 0 and parsed.op_gender_guess in {"male", "female", "neutral"}:
                op_gender = parsed.op_gender_guess
            c.clean_tts_text = parsed.clean_tts_text.strip() or fallback_clean_vietnamese_tts(c.raw_text)
            c.meme = MemeChoice(
                enabled=should_meme,
                emotion=parsed.emotion,
                confidence=round(float(parsed.confidence), 2),
                intensity=parsed.intensity,
                reason_vi=parsed.reason_vi,
            )
        else:
            emo, conf, reason = _heuristic_emotion(c.raw_text)
            c.clean_tts_text = fallback_clean_vietnamese_tts(c.raw_text)
            c.meme = MemeChoice(
                enabled=should_meme,
                emotion=emo,
                confidence=conf,
                intensity=3,
                reason_vi=f"{reason} (fallback)",
            )

    pick_memes_for_cards(
        cards,
        confidence_threshold=confidence_threshold,
        exclude_sfx=exclude_sfx,
        exclude_memes=exclude_memes,
    )

    if gemini_ok_count > 0:
        model_str = ", ".join(sorted(used_models))
        return (
            op_gender,
            cards,
            True,
            f"Đã phân tích từng câu qua {model_str} ({gemini_ok_count}/{len(cards)} câu) + Shuffle Meme/SFX.",
        )
    return (
        op_gender,
        cards,
        False,
        "Gemini tạm gián đoạn, đã dùng phân tích dự phòng & mặc định Vine Boom.",
    )


class CommentCurationItem(BaseModel):
    """Đánh giá chất lượng từng bình luận cấp 1 để lọc spam/nhạt khi chạy tự động."""

    card_id: str
    keep: bool
    score: int = Field(default=5, ge=1, le=10)
    reason_vi: str


class CommentCurationBatch(BaseModel):
    """Danh sách chấm điểm kiểm duyệt bình luận tự động."""

    items: list[CommentCurationItem]


_SPAM_KEYWORDS = [
    "nhận check",
    "check hộ",
    "kiểm tra dùm",
    "ib zalo",
    "inbox mình",
    "nhắn tin mình",
    "zalo.me",
    "shopee.ee",
    "tuyển ctv",
    "bán nick",
    "nhận hỗ trợ",
    "giải ngân",
    "cho vay",
]


def _is_obvious_spam_or_weak(text: str, has_images: bool = False) -> tuple[bool, str]:
    """Lọc nhanh bình luận spam/quảng cáo hoặc quá nhạt (chỉ vài chữ vô nghĩa)."""
    low = (text or "").strip().lower()
    for kw in _SPAM_KEYWORDS:
        if kw in low:
            return True, f"Quảng cáo / mời chào dịch vụ ('{kw}')"
    if not has_images and len(low.split()) <= 3:
        return True, "Quá ngắn, ít nội dung khai thác"
    return False, ""


def auto_curate_comments_with_ai(
    main_post_text: str,
    comments: list[StoryCard],
    keep_count: int = 5,
    api_key: Optional[str] = None,
    model_name: Optional[str] = None,
) -> tuple[list[StoryCard], list[dict[str, str]]]:
    """
    Tự động kiểm duyệt & loại bỏ các bình luận spam/nhạt khi chạy không người giám sát (GitHub Actions + Muse AI),
    giữ lại tối đa `keep_count` bình luận cấp 1 cuốn hút/hài hước/có ích nhất.
    """
    if not comments:
        return [], []

    candidates: list[StoryCard] = []
    rejected: list[dict[str, str]] = []

    for c in comments:
        is_spam, spam_reason = _is_obvious_spam_or_weak(c.raw_text, has_images=bool(c.attached_images))
        if is_spam:
            rejected.append(
                {
                    "card_id": c.card_id,
                    "username": c.username,
                    "text": c.raw_text[:80],
                    "reason": spam_reason,
                }
            )
        else:
            candidates.append(c)

    # Nếu lọc từ khóa xong vẫn ít quá thì giữ lại theo điểm từ dài/có ích hơn
    if not candidates:
        candidates = list(comments[:keep_count])
        rejected = [
            {"card_id": c.card_id, "username": c.username, "text": c.raw_text[:80], "reason": "Bị loại bớt"}
            for c in comments[keep_count:]
        ]
        return candidates, rejected

    key = (api_key or GEMINI_API_KEY or os.getenv("GEMINI_API_KEY", "")).strip()
    model = (model_name or GEMINI_MODEL or "gemini-2.5-flash").strip()

    if key and len(candidates) > 1:
        rows = "\n".join(
            f'- card_id="{c.card_id}" | user="@{c.username}" | has_image={bool(c.attached_images)} | text="""{c.raw_text[:280]}"""'
            for c in candidates
        )
        prompt = (
            "Bạn là biên tập viên kênh TikTok Reused Threads Việt Nam.\n"
            f'Bài viết chính: """{main_post_text[:350]}"""\n\n'
            "Dưới đây là các bình luận cấp 1. Hãy chấm điểm 1..10 cho từng bình luận và đánh dấu keep=false nếu nó là:\n"
            "- Quảng cáo/bán hàng/mời check hộ/seeding\n"
            "- Comment quá nhạt, lạc đề hoặc lặp ý\n"
            "Ưu tiên keep=true (điểm cao 8-10) cho bình luận hài hước, phản biện sắc sảo, đồng cảm mạnh hoặc có ảnh minh họa hữu ích.\n\n"
            + rows
        )
        client = genai.Client(api_key=key)
        for cand_model in [model, "gemini-2.5-flash-lite", "gemini-flash-latest"]:
            if not cand_model:
                continue
            try:
                resp = client.models.generate_content(
                    model=cand_model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=CommentCurationBatch,
                        temperature=0.2,
                    ),
                )
                parsed = CommentCurationBatch.model_validate_json(resp.text)
                scores = {it.card_id: it for it in parsed.items}

                kept_pool: list[tuple[int, int, StoryCard]] = []
                for idx, c in enumerate(candidates):
                    ev = scores.get(c.card_id)
                    if ev and not ev.keep:
                        rejected.append(
                            {
                                "card_id": c.card_id,
                                "username": c.username,
                                "text": c.raw_text[:80],
                                "reason": ev.reason_vi,
                            }
                        )
                    else:
                        sc = ev.score if ev else (7 if c.attached_images else 6)
                        kept_pool.append((sc, -idx, c))

                # Bảo toàn thứ tự tự nhiên hoặc ưu tiên top score nhưng đảm bảo đủ số lượng hợp lý
                if kept_pool:
                    kept_pool.sort(key=lambda t: (t[0], t[1]), reverse=True)
                    top_selected = kept_pool[:keep_count]
                    selected_ids = {t[2].card_id for t in top_selected}
                    final_kept = [c for c in candidates if c.card_id in selected_ids]
                    for sc, _, c in kept_pool[keep_count:]:
                        ev = scores.get(c.card_id)
                        rejected.append(
                            {
                                "card_id": c.card_id,
                                "username": c.username,
                                "text": c.raw_text[:80],
                                "reason": (ev.reason_vi if ev else f"Điểm tương tác thấp hơn top {keep_count} ({sc}/10)"),
                            }
                        )
                    return final_kept, rejected
                break
            except Exception:
                continue

    final_kept = candidates[:keep_count]
    for c in candidates[keep_count:]:
        rejected.append(
            {
                "card_id": c.card_id,
                "username": c.username,
                "text": c.raw_text[:80],
                "reason": f"Dự phòng ngoài top {keep_count}",
            }
        )
    return final_kept, rejected


def generate_viral_caption(
    project: StoryboardProject,
    api_key: Optional[str] = None,
    model_name: Optional[str] = None,
) -> str:
    """Sinh nhanh 1 đoạn caption + hashtag tiếng Việt cuốn hút để Muse AI đăng TikTok/Reels."""
    main_txt = (project.cards[0].raw_text if project.cards else "").strip()
    short_title = main_txt.replace("\n", " ")[:120]
    fallback = (
        f"Chuyện trên Threads: \"{short_title}...\" — Nghe tới mấy bình luận bên dưới mà tỉnh cả người 😂\n"
        "#threads #chuyenthreads #dramenthreads #xuhuong #tiktokvietnam #reels"
    )
    key = (api_key or GEMINI_API_KEY or os.getenv("GEMINI_API_KEY", "")).strip()
    model = (model_name or GEMINI_MODEL or "gemini-2.5-flash").strip()
    if not key or not main_txt:
        return fallback

    prompt = (
        "Viết ĐÚNG 1 caption tiếng Việt thật ngắn gọn (1-2 câu dưới 160 ký tự + 5 hashtag phù hợp) "
        "để đăng video TikTok/Reels kể lại bài Threads dưới đây theo kiểu hài hước, tò mò.\n"
        f'Nội dung bài chính: """{main_txt[:400]}"""'
    )
    client = genai.Client(api_key=key)
    for cand_model in [model, "gemini-2.5-flash-lite", "gemini-flash-latest"]:
        if not cand_model:
            continue
        try:
            resp = client.models.generate_content(model=cand_model, contents=prompt)
            txt = (resp.text or "").strip()
            if txt:
                return txt[:480]
        except Exception:
            continue
    return fallback


def check_gemini_connection(api_key: Optional[str] = None) -> dict[str, str]:
    """Kiểm tra nhanh kết nối tới Gemini Free API."""
    key = (api_key or GEMINI_API_KEY).strip()
    if not key:
        return {"status": "error", "message": "Chưa cấu hình GEMINI_API_KEY trong .env"}
    client = genai.Client(api_key=key)
    last_exc: Optional[Exception] = None
    for cand_model in [GEMINI_MODEL, "gemini-2.5-flash-lite", "gemini-flash-latest"]:
        if not cand_model:
            continue
        try:
            resp = client.models.generate_content(
                model=cand_model,
                contents="Trả lời đúng 2 chữ: Sẵn sàng",
            )
            return {
                "status": "ok",
                "model": cand_model,
                "message": f"Kết nối thành công ({cand_model}): {(resp.text or '').strip()}",
            }
        except Exception as exc:
            last_exc = exc
            continue
    return {"status": "error", "model": GEMINI_MODEL, "message": str(last_exc)}
