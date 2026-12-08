"""CLI Headless điều phối toàn bộ quy trình Su Studio cho GitHub Actions (0đ) và Muse AI."""

from __future__ import annotations

import argparse
import asyncio
import datetime
import html
import json
from pathlib import Path
import random
import shutil
import sys
from typing import Any, Optional
import uuid

from .analyzer import (
    _pick_meme_sfx_for_emotion,
    analyze_thread_emotions,
    auto_curate_comments_with_ai,
    fallback_clean_vietnamese_tts,
    generate_viral_caption,
    is_asset_excluded,
    normalize_ban_tokens,
    pick_memes_for_cards,
)
from .asset_manager import ensure_starter_assets, probe_media_info, to_media_url, to_rel_path
from .config import EMOTIONS, IMAGE_EXTS, JOBS_DIR, MEMES_DIR, VIDEO_EXTS, ensure_directories
from .main import _raw_to_story_card
from .models import RenderConfig, StoryboardProject
from .renderer import _resolve_manual_sfx, render_storyboard_video
from .scraper import (
    create_demo_thread_cards,
    parse_comment_usernames,
    scrape_threads_post,
    select_comments_by_usernames,
)
from .telegram_notifier import (
    send_publish_notification,
    send_telegram_message,
    send_telegram_video_report,
)
from .tts_engine import (
    VOICE_PERSONAS,
    _voice_label,
    assign_voices_with_rules,
    format_speed_label,
    normalize_voice_token,
    resolve_speech_sps,
    resolve_voice_selection,
)


def _str2bool(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in {"1", "true", "yes", "y", "on", "bat"}


def _unwrap_payload_dict(data: Any) -> dict[str, Any]:
    """Giải nén một lớp dict/chuỗi JSON nếu payload được bọc thêm trong khóa 'payload'/'config'."""
    if isinstance(data, str):
        s = data.strip()
        if not s:
            return {}
        try:
            data = json.loads(s)
        except Exception:
            return {}
    if not isinstance(data, dict):
        return {}

    merged = dict(data)
    for wrapper_key in ("payload", "config", "config_json", "data"):
        inner = merged.get(wrapper_key)
        if inner is not None:
            inner_dict = _unwrap_payload_dict(inner)
            if inner_dict:
                base = dict(inner_dict)
                for k, v in merged.items():
                    if k != wrapper_key and k not in base:
                        base[k] = v
                return base
    return merged


def load_json_payload(config_file: str = "", config_json: str = "") -> dict[str, Any]:
    """Nạp toàn bộ cấu hình JSON từ file (--config-file) và/hoặc chuỗi (--config-json)."""
    result: dict[str, Any] = {}
    cf = (config_file or "").strip()
    if cf and Path(cf).exists():
        loaded = json.loads(Path(cf).read_text(encoding="utf-8"))
        result.update(_unwrap_payload_dict(loaded))
    cj = (config_json or "").strip()
    if cj:
        result.update(_unwrap_payload_dict(cj))
    return result


def _clamp_float(val: Any, lo: float, hi: float, default: float) -> float:
    if val is None or val == "":
        return default
    try:
        return max(lo, min(hi, float(val)))
    except (TypeError, ValueError):
        return default


def _clamp_int(val: Any, lo: int, hi: int, default: int) -> int:
    if val is None or val == "":
        return default
    try:
        return max(lo, min(hi, int(round(float(val)))))
    except (TypeError, ValueError):
        return default


def _opt_bool(val: Any, default: bool) -> bool:
    if val is None or val == "":
        return default
    return _str2bool(val)


def _filter_excluded_comments(comment_cards: list, exclude_usernames: Any) -> list:
    """Loại bỏ toàn bộ bình luận thuộc các username trong exclude_usernames."""
    excluded = {u for u, _ in parse_comment_usernames(exclude_usernames)}
    if not excluded:
        return list(comment_cards)
    return [
        c for c in comment_cards
        if (getattr(c, "username", "") or "").strip().lstrip("@").lower() not in excluded
    ]


def _resolve_meme_by_query(query: str) -> Optional[Path]:
    """Tìm file meme (video hoặc ảnh) trong assets/memes/ theo tên hoặc một phần tên."""
    q = (query or "").strip()
    if not q or not MEMES_DIR.exists():
        return None
    explicit = Path(q)
    if explicit.exists() and explicit.is_file():
        return explicit

    norm_q = q.lower().removesuffix(".mp4").removesuffix(".gif").removesuffix(".png").removesuffix(".jpg")
    all_memes = [
        p for p in sorted(MEMES_DIR.rglob("*"))
        if p.is_file() and p.suffix.lower() in (VIDEO_EXTS | IMAGE_EXTS)
    ]
    for p in all_memes:
        if p.name.lower() == q.lower() or p.stem.lower() == norm_q:
            return p
    for p in all_memes:
        if norm_q and norm_q in p.stem.lower():
            return p
    return None


_SFX_OFF_VALUES = {"none", "off", "mute", "no_sfx", "false", "0"}
_SFX_SHUFFLE_VALUES = {
    "auto_boom",
    "random_mix",
    "random_meme_sfx",
    "random_all",
    "boom_slap_bonk",
    "boom_slap_bonk_shuffle",
    "boom_slap_bonk_mix",
    "boom slap bonk",
    "bsb",
}
_SFX_KEEP_FALLBACK_MODES = {"auto_boom", "random_meme_sfx", "random_all"}


def _mark_override(card, tag: str) -> None:
    if tag not in card.overrides_applied:
        card.overrides_applied.append(tag)


def _apply_sfx_setting(
    card,
    sfx_val: str,
    exclude_sfx: Optional[set[str]] = None,
    clear_fallback: bool = False,
) -> None:
    """Áp dụng cấu hình SFX chính và đồng bộ ngay selected_sfx_path/selected_sfx_name của thẻ."""
    cleaned = str(sfx_val or "").strip()
    if not cleaned:
        return
    card.transition_sfx = cleaned
    low = cleaned.lower()
    if low in _SFX_OFF_VALUES:
        card.meme.selected_sfx_path = None
        card.meme.selected_sfx_name = None
        card.meme.fallback_sfx_path = None
        return

    # Khi chuyển sang mode transition cố định/shuffle (boom_slap_bonk, random_mix, vine_boom, quack...),
    # xóa sạch fallback_sfx_path của Gemini để không phát lén tiếng biểu cảm cũ trên meme không tiếng.
    must_clear_fb = clear_fallback or (low not in _SFX_KEEP_FALLBACK_MODES)

    if low in _SFX_SHUFFLE_VALUES or "," in cleaned:
        card.meme.selected_sfx_path = None
        card.meme.selected_sfx_name = cleaned
        if must_clear_fb or (
            card.meme.fallback_sfx_path and is_asset_excluded(Path(card.meme.fallback_sfx_path), exclude_sfx)
        ):
            card.meme.fallback_sfx_path = None
        return

    resolved = _resolve_manual_sfx(cleaned, exclude_sfx=exclude_sfx)
    if resolved:
        card.meme.selected_sfx_path = to_rel_path(resolved)
        card.meme.selected_sfx_name = resolved.name
    else:
        card.meme.selected_sfx_path = None
        card.meme.selected_sfx_name = None
    if must_clear_fb:
        card.meme.fallback_sfx_path = None


def _apply_single_override(
    card,
    ov: dict[str, Any],
    exclude_sfx: Optional[set[str]] = None,
    exclude_memes: Optional[set[str]] = None,
) -> Optional[str]:
    """Áp dụng ghi đè từ payload lên 1 thẻ StoryCard và trả về voice_id được ghim (nếu có)."""
    if not isinstance(ov, dict):
        return None

    pinned_voice: Optional[str] = None
    v_raw = ov.get("voice") if ov.get("voice") is not None else ov.get("voice_id")
    if v_raw is not None and str(v_raw).strip():
        norm_v = normalize_voice_token(str(v_raw))
        if norm_v and norm_v != "mix_rule":
            card.voice_id = norm_v
            card.voice_label = _voice_label(norm_v)
            pinned_voice = norm_v
            _mark_override(card, "voice")

    tts_raw = ov.get("tts_text") if ov.get("tts_text") is not None else ov.get("clean_tts_text")
    if tts_raw is not None and str(tts_raw).strip():
        card.clean_tts_text = str(tts_raw).strip()
        _mark_override(card, "tts_text")

    emo_raw = ov.get("emotion")
    meme_raw = ov.get("meme")
    explicit_emo = emo_raw is not None and str(emo_raw).strip().lower() in EMOTIONS
    if explicit_emo:
        card.meme.emotion = str(emo_raw).strip().lower()
        card.meme.confidence = max(card.meme.confidence or 0.0, 0.90)
        _mark_override(card, "emotion")
        if not meme_raw:
            pick_memes_for_cards([card], exclude_sfx=exclude_sfx, exclude_memes=exclude_memes)

    if meme_raw is not None and str(meme_raw).strip():
        mq = str(meme_raw).strip()
        _mark_override(card, "meme")
        if mq.lower() in {"none", "off", "false", "0", "no_meme"}:
            card.meme.enabled = False
            card.meme.fallback_sfx_path = None
        else:
            found = _resolve_meme_by_query(mq)
            if found:
                card.meme.enabled = True
                card.meme.meme_path = to_rel_path(found)
                card.meme.meme_url = to_media_url(found)
                card.meme.meme_name = found.name
                card.meme.meme_kind = "video" if found.suffix.lower() in VIDEO_EXTS else "image"
                if not explicit_emo:
                    parent_emo = found.parent.name.lower()
                    if parent_emo in EMOTIONS:
                        card.meme.emotion = parent_emo
                has_clip_audio = (
                    bool(probe_media_info(found).get("has_audio", False))
                    if found.suffix.lower() in VIDEO_EXTS
                    else False
                )
                if has_clip_audio or (card.transition_sfx or "auto_boom").lower() not in _SFX_KEEP_FALLBACK_MODES:
                    card.meme.fallback_sfx_path = None
                else:
                    fb = _pick_meme_sfx_for_emotion(
                        card.meme.emotion, random.SystemRandom(), set(), exclude_sfx=exclude_sfx
                    )
                    card.meme.fallback_sfx_path = to_rel_path(fb) if fb else None

    if "meme_enabled" in ov and ov["meme_enabled"] is not None:
        card.meme.enabled = _opt_bool(ov["meme_enabled"], card.meme.enabled)
        _mark_override(card, "meme_enabled")

    # Đặt override SFX sau emotion/meme để không bị pick_memes_for_cards ghi đè ngược lại
    sfx_raw = next(
        (ov.get(k) for k in ("transition_sfx", "main_sfx", "sfx") if ov.get(k) not in (None, "")),
        None,
    )
    if sfx_raw is not None and str(sfx_raw).strip():
        _apply_sfx_setting(card, str(sfx_raw).strip(), exclude_sfx=exclude_sfx, clear_fallback=True)
        _mark_override(card, "sfx")

    meme_sfx_raw = ov.get("meme_sfx")
    if meme_sfx_raw is not None and str(meme_sfx_raw).strip():
        ms_q = str(meme_sfx_raw).strip()
        _mark_override(card, "meme_sfx")
        if ms_q.lower() in _SFX_OFF_VALUES:
            card.meme.fallback_sfx_path = None
        else:
            resolved_fb = _resolve_manual_sfx(ms_q, exclude_sfx=exclude_sfx)
            card.meme.fallback_sfx_path = to_rel_path(resolved_fb) if resolved_fb else None

    return pinned_voice


def _normalize_comment_overrides(cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Chuẩn hóa comment_overrides / overrides / card_overrides từ cả dạng dict lẫn mảng list[dict]."""
    normalized: dict[str, dict[str, Any]] = {}
    for key in ("comment_overrides", "overrides", "card_overrides"):
        raw = cfg.get(key)
        if isinstance(raw, dict):
            for k, v in raw.items():
                if isinstance(v, dict):
                    uk = str(k).strip().lstrip("@").lower()
                    if uk:
                        normalized.setdefault(uk, {}).update(v)
        elif isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict):
                    uk = str(item.get("username") or item.get("user") or item.get("handle") or "").strip().lstrip("@").lower()
                    if uk:
                        ov = {k: v for k, v in item.items() if k not in {"username", "user", "handle"}}
                        normalized.setdefault(uk, {}).update(ov)
    return normalized


def apply_card_overrides(
    cards: list,
    cfg: dict[str, Any],
    exclude_sfx: Optional[set[str]] = None,
    exclude_memes: Optional[set[str]] = None,
) -> tuple[list, dict[str, str]]:
    """
    Áp dụng tùy chỉnh toàn cục và chi tiết từng thẻ (OP & từng comment) từ JSON payload.
    Trả về (danh_sach_the_da_override, map_card_id_sang_giong_duoc_ghim).
    """
    pinned_card_voices: dict[str, str] = {}
    if not cards or not cfg:
        return cards, pinned_card_voices

    sfx_enabled = _opt_bool(cfg.get("sfx_enabled"), True)
    global_sfx = cfg.get("transition_sfx") or cfg.get("sfx") or cfg.get("sfx_mode")
    op_sfx = cfg.get("op_sfx")
    memes_enabled = _opt_bool(cfg.get("memes_enabled"), True)
    op_meme_enabled = cfg.get("op_meme_enabled")

    for c in cards:
        if not sfx_enabled:
            _apply_sfx_setting(c, "none", exclude_sfx=exclude_sfx, clear_fallback=True)
            _mark_override(c, "sfx_disabled")
        elif global_sfx:
            _apply_sfx_setting(c, str(global_sfx).strip(), exclude_sfx=exclude_sfx, clear_fallback=False)
            _mark_override(c, "global_sfx")
        if op_sfx and c.role in {"main_post", "author_chain"}:
            _apply_sfx_setting(c, str(op_sfx).strip(), exclude_sfx=exclude_sfx, clear_fallback=False)
            _mark_override(c, "op_sfx")
        if not memes_enabled:
            c.meme.enabled = False
            c.meme.fallback_sfx_path = None
            _mark_override(c, "memes_disabled")
        elif op_meme_enabled is not None and c.role in {"main_post", "author_chain"}:
            c.meme.enabled = _opt_bool(op_meme_enabled, c.meme.enabled)
            _mark_override(c, "op_meme_enabled")

    op_override = cfg.get("op_override")
    if isinstance(op_override, dict):
        for c in cards:
            if c.role in {"main_post", "author_chain"}:
                pv = _apply_single_override(c, op_override, exclude_sfx=exclude_sfx, exclude_memes=exclude_memes)
                if pv:
                    pinned_card_voices[c.card_id] = pv

    comment_overrides_norm = _normalize_comment_overrides(cfg)

    # Gom các dict override viết trực tiếp trong comment_usernames / include_usernames
    inline_items: list[tuple[str, str, dict[str, Any]]] = []
    for key in ("comment_usernames", "usernames", "selected_usernames", "include_usernames", "pin_usernames"):
        raw_list = cfg.get(key)
        if isinstance(raw_list, list):
            for item in raw_list:
                if isinstance(item, dict):
                    u = str(item.get("username") or item.get("user") or item.get("handle") or "").strip().lstrip("@").lower()
                    h = str(item.get("text") or item.get("hint") or item.get("keyword") or "").strip().lower()
                    if u:
                        inline_items.append((u, h, item))

    consumed_inline: set[int] = set()
    for c in cards:
        if c.role != "comment":
            continue
        cu = (getattr(c, "username", "") or "").strip().lstrip("@").lower()
        ct = (getattr(c, "raw_text", "") or "").strip().lower()
        if cu in comment_overrides_norm:
            pv = _apply_single_override(
                c, comment_overrides_norm[cu], exclude_sfx=exclude_sfx, exclude_memes=exclude_memes
            )
            if pv:
                pinned_card_voices[c.card_id] = pv
        else:
            for uk, ov in comment_overrides_norm.items():
                if len(uk) >= 3 and (uk in cu or cu in uk):
                    pv = _apply_single_override(c, ov, exclude_sfx=exclude_sfx, exclude_memes=exclude_memes)
                    if pv:
                        pinned_card_voices[c.card_id] = pv
                    break

        for idx, (iu, ih, iov) in enumerate(inline_items):
            if idx in consumed_inline or iu != cu:
                continue
            if ih and ih not in ct:
                continue
            pv = _apply_single_override(c, iov, exclude_sfx=exclude_sfx, exclude_memes=exclude_memes)
            if pv:
                pinned_card_voices[c.card_id] = pv
            consumed_inline.add(idx)
            break

    return cards, pinned_card_voices


def _serialize_cards_for_manifest(
    cards: list,
    roles: set[str],
    post_render: bool,
) -> list[dict[str, Any]]:
    """Xuất thông tin các thẻ (OP hoặc comment) cho manifest.json, ưu tiên trạng thái thật sau render."""
    items: list[dict[str, Any]] = []
    for c in cards:
        if c.role not in roles:
            continue
        meme_planned = c.meme.meme_name if (c.meme and c.meme.enabled) else None
        meme_actual = (c.meme.meme_name if (c.meme and c.meme.rendered) else None) if post_render else meme_planned

        if post_render:
            sfx_actual = c.rendered_sfx_name
        else:
            t_sfx = (c.transition_sfx or "auto_boom").strip()
            t_low = t_sfx.lower()
            if t_low in _SFX_OFF_VALUES:
                sfx_actual = None
            elif t_low != "auto_boom" and (t_low in _SFX_SHUFFLE_VALUES or "," in t_sfx):
                sfx_actual = f"mode:{t_sfx}"
            else:
                sfx_actual = c.meme.selected_sfx_name if c.meme else None

        entry: dict[str, Any] = {
            "username": c.username,
            "role": c.role,
            "text": c.raw_text,
            "voice_id": c.voice_id,
            "voice_label": c.voice_label,
            "transition_sfx": c.transition_sfx,
            "emotion": c.meme.emotion if c.meme else "laugh",
            "gemini_emotion_guess": getattr(c, "gemini_emotion_guess", None),
            "confidence": c.meme.confidence if c.meme else 0.0,
            "meme": meme_actual,
            "selected_meme": meme_planned,
            "meme_rendered": bool(c.meme.rendered) if post_render and c.meme else bool(c.meme and c.meme.enabled),
            "meme_skip_reason": c.meme.skip_reason if (post_render and c.meme) else None,
            "meme_audio": c.meme.rendered_audio_source if (post_render and c.meme) else None,
            "sfx": sfx_actual,
            "overrides_applied": list(getattr(c, "overrides_applied", []) or []),
        }
        if post_render:
            entry["card_time_range"] = (
                [c.start_sec, c.end_sec]
                if (c.start_sec is not None and c.end_sec is not None)
                else None
            )
            entry["meme_time_range"] = (
                [c.meme.start_sec, c.meme.end_sec]
                if (c.meme and c.meme.rendered and c.meme.start_sec is not None and c.meme.end_sec is not None)
                else None
            )
        items.append(entry)
    return items


def _serialize_kept_comments(cards: list, post_render: bool) -> list[dict[str, Any]]:
    """Giữ wrapper tương thích ngược để serialize riêng danh sách bình luận."""
    return _serialize_cards_for_manifest(cards, {"comment"}, post_render=post_render)


def build_render_config_from_payload(
    cfg: dict[str, Any],
    resolved_mode: str,
    allowed_voices: list[str],
    resolved_op_voice: Optional[str],
    resolved_sps: float,
    fallback_args: argparse.Namespace,
) -> RenderConfig:
    """Ánh xạ toàn bộ thông số RenderConfig từ JSON payload của Muse AI."""
    sfx_enabled = _opt_bool(cfg.get("sfx_enabled"), True)
    bgm_raw = cfg.get("bgm_file") if cfg.get("bgm_file") is not None else cfg.get("bgm")
    bgm_str = str(bgm_raw).strip() if bgm_raw is not None else ""
    bgm_disabled_by_name = bgm_str.lower() in {"none", "off", "false", "mute", "0"}
    bgm_enabled = _opt_bool(cfg.get("bgm_enabled"), True) and not bgm_disabled_by_name
    bgm_file = None if bgm_str.lower() in {"", "random", "auto", "none", "off", "false", "mute", "0"} else bgm_str

    bg_file_raw = cfg.get("bg_file")
    bg_file = None
    if bg_file_raw is not None:
        bfs = str(bg_file_raw).strip()
        if bfs and bfs.lower() not in {"random", "auto", "none"}:
            bg_file = bfs

    bg_fit = str(cfg.get("bg_fit_mode") or "cover_9_16").strip()
    if bg_fit not in {"cover_9_16", "fit_16_9"}:
        bg_fit = "cover_9_16"

    global_sfx_val = cfg.get("transition_sfx") or cfg.get("sfx") or cfg.get("sfx_mode")
    if not sfx_enabled:
        post_img_sfx = "none"
    elif cfg.get("post_image_sfx") not in (None, ""):
        post_img_sfx = str(cfg["post_image_sfx"]).strip()
    elif global_sfx_val:
        post_img_sfx = str(global_sfx_val).strip()
    else:
        post_img_sfx = "auto_boom"

    return RenderConfig(
        bg_category=str(cfg.get("bg_category") or getattr(fallback_args, "bg_category", "random") or "random"),
        bg_file=bg_file,
        bg_fit_mode=bg_fit,  # type: ignore[arg-type]
        bg_zoom=_clamp_float(cfg.get("bg_zoom"), 1.0, 1.6, 1.0),
        bg_speed=_clamp_float(cfg.get("bg_speed"), 1.0, 2.0, 1.25),
        bg_dim=_clamp_float(cfg.get("bg_dim"), 0.0, 0.85, 0.38),
        voice_mode=resolved_mode,  # type: ignore[arg-type]
        allowed_voices=allowed_voices,
        op_voice=resolved_op_voice,
        speech_sps=resolved_sps,
        meme_duration_limit=_clamp_float(cfg.get("meme_duration_limit"), 0.6, 5.0, 1.4),
        show_post_images=_opt_bool(cfg.get("show_post_images"), True),
        post_image_duration=_clamp_float(cfg.get("post_image_duration"), 0.8, 4.0, 1.6),
        post_image_sfx=post_img_sfx,
        card_y_offset=_clamp_int(cfg.get("card_y_offset"), 140, 750, 340),
        use_bg_audio=_opt_bool(cfg.get("use_bg_audio"), False),
        sfx_confidence_threshold=_clamp_float(cfg.get("sfx_confidence_threshold"), 0.50, 0.98, 0.80),
        sfx_volume=0.0 if not sfx_enabled else _clamp_float(cfg.get("sfx_volume"), 0.0, 1.0, 0.60),
        meme_volume=_clamp_float(cfg.get("meme_volume"), 0.0, 1.0, 0.95),
        tts_volume=_clamp_float(cfg.get("tts_volume"), 0.0, 1.5, 1.0),
        bgm_enabled=bgm_enabled,
        bgm_file=bgm_file,
        bgm_volume=_clamp_float(
            cfg.get("bgm_volume") if cfg.get("bgm_volume") is not None else getattr(fallback_args, "bgm_volume", 0.09),
            0.0,
            0.45,
            0.09,
        ),
    )


def _parse_include_usernames(value: str) -> list[str]:
    """Chuẩn hóa chuỗi include_usernames thành danh sách username duy nhất theo thứ tự."""
    seen: set[str] = set()
    names: list[str] = []
    for u, _ in parse_comment_usernames(value):
        if u not in seen:
            seen.add(u)
            names.append(u)
    return names


def _curate_comments_for_cli(
    op_cards: list,
    comment_cards: list,
    max_comments: int,
    auto_moderate: str,
    comment_usernames: str = "",
    include_usernames: str = "",
    fallback_to_auto: bool = False,
) -> tuple[list, list[dict[str, str]], list[str], str]:
    """
    Chọn bình luận cho CLI theo 3 chế độ (tham số truyền vào luôn là chân lý):
    - strict_order (comment_usernames): chỉ lấy đúng các comment của username chỉ định theo đúng thứ tự;
      nếu không khớp được comment nào trên bài có comment và fallback_to_auto=False -> báo lỗi rõ ràng.
    - pin_and_fill (include_usernames): ghim các comment chỉ định lên đầu, phần còn lại AI/thủ công bù đủ max_comments.
    - auto: lọc tự động bình luận hay nhất hoặc cắt theo max_comments.
    """
    requested_targets = parse_comment_usernames(comment_usernames)
    include_targets = parse_comment_usernames(include_usernames)
    rejected_info: list[dict[str, str]] = []
    missing_usernames: list[str] = []

    if requested_targets:
        kept_comments, missing_usernames = select_comments_by_usernames(
            comment_cards, comment_usernames
        )
        if kept_comments:
            return kept_comments, rejected_info, missing_usernames, "strict_order"
        if not comment_cards:
            return [], rejected_info, missing_usernames, "strict_order"
        if not fallback_to_auto:
            avail = ", ".join(f"@{c.username}" for c in comment_cards[:20])
            raise ValueError(
                f"Không tìm thấy comment nào khớp comment_usernames={missing_usernames}. "
                f"Các comment cấp 1 cào được: [{avail}]"
            )

    if include_targets:
        included_comments, missing_usernames = select_comments_by_usernames(
            comment_cards, include_usernames
        )
        seen_ids = {c.card_id for c in included_comments}
        remaining_comments = [c for c in comment_cards if c.card_id not in seen_ids]
        remaining_slots = max(0, max_comments - len(included_comments))
        if _str2bool(auto_moderate) and remaining_comments:
            main_txt = "\n".join(c.raw_text for c in op_cards)
            if remaining_slots > 0:
                ai_kept, rejected_info = auto_curate_comments_with_ai(
                    main_txt, remaining_comments, keep_count=remaining_slots
                )
            else:
                ai_kept = []
                rejected_info = [
                    {
                        "card_id": c.card_id,
                        "username": c.username,
                        "text": c.raw_text[:80],
                        "reason": "Đã đủ số lượng nhờ comment chỉ định",
                    }
                    for c in remaining_comments
                ]
            return included_comments + ai_kept, rejected_info, missing_usernames, "pin_and_fill"
        return included_comments + remaining_comments[:remaining_slots], rejected_info, missing_usernames, "pin_and_fill"

    if _str2bool(auto_moderate) and comment_cards:
        main_txt = "\n".join(c.raw_text for c in op_cards)
        kept_comments, rejected_info = auto_curate_comments_with_ai(
            main_txt, comment_cards, keep_count=max_comments
        )
        return kept_comments, rejected_info, missing_usernames, "auto"

    return comment_cards[:max_comments], rejected_info, missing_usernames, "auto"


def _build_telegram_messages(
    manifest: dict,
    release_url: str = "",
    publish_note: str = "",
) -> tuple[str, str]:
    """Tạo cặp (caption_ngắn_dưới_1000_ký_tự, báo_cáo_chi_tiết) gửi về Telegram."""
    op_user = manifest.get("op_username", "threads")
    dur = manifest.get("duration", 0)
    caption_ai = manifest.get("caption", "")
    kept = manifest.get("kept_comments", [])
    rejected = manifest.get("rejected_comments", [])
    src_url = manifest.get("source_url", "")

    voice_cfg = manifest.get("voice_config") or {}
    voice_summary = ""
    if voice_cfg:
        v_mode = voice_cfg.get("voice_mode", "mix_rule")
        v_allowed = voice_cfg.get("allowed_voices") or []
        v_op = voice_cfg.get("op_voice") or ""
        v_spd = voice_cfg.get("voice_speed_label") or ""
        parts = [f"Chế độ: <code>{html.escape(str(v_mode))}</code>"]
        if v_allowed:
            parts.append(f"Giọng dùng: <code>{html.escape(', '.join(v_allowed))}</code>")
        if v_op:
            parts.append(f"Giọng chủ tus: <code>{html.escape(str(v_op))}</code>")
        if v_spd:
            parts.append(f"Tốc độ: <b>{html.escape(str(v_spd))}</b>")
        voice_summary = "\n🎙 <b>Cấu hình giọng:</b> " + " · ".join(parts)

    comment_sel = manifest.get("comment_selection") or {}
    sel_requested = comment_sel.get("requested_usernames") or []
    sel_missing = comment_sel.get("missing_usernames") or []
    comment_sel_summary = ""
    if sel_requested:
        order_str = " → ".join(f"@{u}" for u in sel_requested)
        comment_sel_summary = f"\n🎯 <b>Thứ tự comment chỉ định:</b> <code>{html.escape(order_str)}</code>"
        if sel_missing:
            miss_str = ", ".join(f"@{u}" for u in sel_missing)
            comment_sel_summary += f" (Không thấy: <code>{html.escape(miss_str)}</code>)"

    caption_html = (
        f"🎬 <b>SU STUDIO ĐÃ XUẤT XONG VIDEO MỚI!</b>\n"
        f"👤 Chủ tus: <code>@{html.escape(op_user)}</code> · ⏱ {dur}s · 💬 {len(kept)} bình luận cấp 1"
        f"{voice_summary}{comment_sel_summary}\n\n"
        f"📝 <b>Caption gợi ý đăng bài:</b>\n<code>{html.escape(caption_ai[:550])}</code>"
    )
    if publish_note:
        caption_html += f"\n\n🤖 <b>Muse AI:</b> {html.escape(publish_note[:160])}"

    detail_lines = ["📋 <b>CHI TIẾT KIỂM DUYỆT & LINK TẢI (MUSE AI)</b>"]
    if voice_summary:
        detail_lines.append(voice_summary.lstrip("\n"))
    if comment_sel_summary:
        detail_lines.append(comment_sel_summary.lstrip("\n"))
    if src_url:
        detail_lines.append(f"• <b>Bài Threads gốc:</b> {html.escape(src_url)}")
    if release_url:
        detail_lines.append(f"• <b>Link tải MP4 cho Muse AI:</b> {html.escape(release_url)}")

    if kept:
        detail_lines.append(f"\n✅ <b>Đã giữ ({len(kept)} bình luận cấp 1):</b>")
        for idx, item in enumerate(kept, 1):
            detail_lines.append(
                f"{idx}. <code>@{html.escape(item['username'])}</code> ({html.escape(item['emotion'])}) — {html.escape(item['text'][:75])}"
            )

    if rejected:
        detail_lines.append(f"\n🗑 <b>AI đã tự loại ({len(rejected)} bình luận rác/nhạt):</b>")
        for item in rejected[:6]:
            detail_lines.append(
                f"• <code>@{html.escape(item['username'])}</code>: {html.escape(item['reason'])}"
            )

    return caption_html, "\n".join(detail_lines)


async def _run_produce(args: argparse.Namespace) -> int:
    ensure_directories()
    ensure_starter_assets()

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    job_id = f"ci_{uuid.uuid4().hex[:8]}"
    job_dir = JOBS_DIR / job_id

    payload_cfg = getattr(args, "payload_cfg", None)
    if payload_cfg is None:
        payload_cfg = load_json_payload(
            getattr(args, "config_file", ""), getattr(args, "config_json", "")
        )

    comment_usernames_raw = (
        payload_cfg.get("comment_usernames")
        or payload_cfg.get("usernames")
        or payload_cfg.get("selected_usernames")
        or payload_cfg.get("comment_users")
        or payload_cfg.get("specific_comments")
        or getattr(args, "comment_usernames", "")
    )
    include_usernames_raw = (
        payload_cfg.get("include_usernames")
        or payload_cfg.get("pin_usernames")
        or payload_cfg.get("pinned_usernames")
        or getattr(args, "include_usernames", "")
    )
    exclude_usernames_raw = payload_cfg.get("exclude_usernames") or ""

    requested_targets = parse_comment_usernames(comment_usernames_raw)
    include_targets = parse_comment_usernames(include_usernames_raw)
    combined_targets_list = []
    for raw_val in (comment_usernames_raw, include_usernames_raw):
        for u, h in parse_comment_usernames(raw_val):
            combined_targets_list.append(f"{u}:{h}" if h else u)
    combined_target_raw = ",".join(combined_targets_list)
    scrape_limit = max(1, args.max_comments, len(requested_targets), len(include_targets))
    scroll_rounds = _clamp_int(payload_cfg.get("scroll_rounds"), 3, 20, 6)

    use_demo = bool(args.demo) or not (args.threads_url or "").strip()
    if use_demo:
        source_url = "demo://su-studio-sample"
        op_username, raw_cards = await create_demo_thread_cards(job_dir)
    else:
        source_url = args.threads_url.strip()
        op_username, raw_cards = await scrape_threads_post(
            source_url,
            job_dir=job_dir,
            max_comments=scrape_limit,
            reserve_extra=8,
            scroll_rounds=scroll_rounds,
            target_usernames=combined_target_raw,
        )

    all_models = [_raw_to_story_card(rc) for rc in raw_cards]
    op_cards = [c for c in all_models if c.role in {"main_post", "author_chain"}]
    raw_comment_cards = [c for c in all_models if c.role == "comment"]
    comment_cards = _filter_excluded_comments(raw_comment_cards, exclude_usernames_raw)

    kept_comments, rejected_info, missing_usernames, selection_mode = _curate_comments_for_cli(
        op_cards=op_cards,
        comment_cards=comment_cards,
        max_comments=args.max_comments,
        auto_moderate=args.auto_moderate,
        comment_usernames=comment_usernames_raw,
        include_usernames=include_usernames_raw,
        fallback_to_auto=_str2bool(payload_cfg.get("fallback_to_auto_comments", False)),
    )

    explicit_voice = str(payload_cfg.get("voice") or payload_cfg.get("voice_id") or "").strip()
    explicit_mode = str(payload_cfg.get("voice_mode") or "").strip()
    raw_voice_choice = (
        explicit_voice
        if (explicit_voice and normalize_voice_token(explicit_voice) not in {None, "mix_rule"})
        else (explicit_mode or explicit_voice or args.voice_mode)
    )
    resolved_mode, allowed_voices, resolved_op_voice = resolve_voice_selection(
        raw_voice_choice,
        payload_cfg.get("voices") if payload_cfg.get("voices") is not None else (payload_cfg.get("allowed_voices") or args.voices),
        payload_cfg.get("op_voice") or args.op_voice,
    )
    resolved_sps = resolve_speech_sps(
        payload_cfg.get("voice_speed") if payload_cfg.get("voice_speed") not in (None, "") else (payload_cfg.get("speed") or args.voice_speed),
        payload_cfg.get("speech_sps") if payload_cfg.get("speech_sps") not in (None, "") else args.speech_sps,
    )
    speed_label = format_speed_label(resolved_sps)

    exclude_sfx_set = normalize_ban_tokens(
        payload_cfg.get("exclude_sfx") if payload_cfg.get("exclude_sfx") is not None else payload_cfg.get("banned_sfx")
    )
    exclude_memes_set = normalize_ban_tokens(
        payload_cfg.get("exclude_memes") if payload_cfg.get("exclude_memes") is not None else payload_cfg.get("banned_memes")
    )

    active_cards = op_cards + kept_comments
    render_cfg = build_render_config_from_payload(
        cfg=payload_cfg,
        resolved_mode=resolved_mode,
        allowed_voices=allowed_voices,
        resolved_op_voice=resolved_op_voice,
        resolved_sps=resolved_sps,
        fallback_args=args,
    )
    use_gemini_emotion = _opt_bool(
        payload_cfg.get("use_gemini_emotion") if payload_cfg.get("use_gemini_emotion") is not None else payload_cfg.get("ai_analyze"),
        True,
    )
    rewrite_tts_with_ai = _opt_bool(payload_cfg.get("rewrite_tts_with_ai"), True)

    op_gender, analyzed_cards, _, gemini_note = analyze_thread_emotions(
        active_cards,
        api_key=None if use_gemini_emotion else "",
        confidence_threshold=render_cfg.sfx_confidence_threshold,
        exclude_sfx=exclude_sfx_set,
        exclude_memes=exclude_memes_set,
    )
    for c in analyzed_cards:
        c.gemini_emotion_guess = c.meme.emotion if c.meme else None
        if not rewrite_tts_with_ai:
            c.clean_tts_text = fallback_clean_vietnamese_tts(c.raw_text)

    op_gender_override = str(payload_cfg.get("op_gender") or "").strip().lower()
    if op_gender_override in {"male", "female", "neutral"}:
        op_gender = op_gender_override

    overridden_cards, pinned_card_voices = apply_card_overrides(
        analyzed_cards,
        payload_cfg,
        exclude_sfx=exclude_sfx_set,
        exclude_memes=exclude_memes_set,
    )
    voiced_cards = assign_voices_with_rules(
        overridden_cards,
        op_gender_guess=op_gender,
        voice_mode=resolved_mode,
        allowed_voices=allowed_voices,
        op_voice=resolved_op_voice,
        pinned_card_voices=pinned_card_voices,
    )

    project = StoryboardProject(
        job_id=job_id,
        source_url=source_url,
        op_username=op_username,
        op_gender_guess=op_gender,
        cards=voiced_cards,
        render_config=render_cfg,
        created_at=datetime.datetime.now().isoformat(timespec="seconds"),
    )

    custom_cap = str(payload_cfg.get("custom_caption") or "").strip()
    caption_viral = custom_cap or generate_viral_caption(project)
    manifest: dict = {
        "job_id": job_id,
        "action": args.action,
        "source_of_truth": "payload_overrides > gemini_preliminary",
        "source_url": source_url,
        "op_username": op_username,
        "analysis_note": gemini_note,
        "voice_config": {
            "voice_mode": resolved_mode,
            "allowed_voices": allowed_voices,
            "op_voice": resolved_op_voice,
            "speech_sps": resolved_sps,
            "voice_speed_label": speed_label,
            "available_voices": [
                {"id": vid, "label": info["label"]} for vid, info in VOICE_PERSONAS.items()
            ],
        },
        "applied_config": render_cfg.model_dump(),
        "comment_overrides": _normalize_comment_overrides(payload_cfg),
        "exclude_sfx": sorted(exclude_sfx_set),
        "exclude_memes": sorted(exclude_memes_set),
        "include_usernames": [u for u, _ in include_targets],
        "comment_selection": {
            "mode": selection_mode,
            "requested_usernames": [u for u, _ in (requested_targets or include_targets)],
            "matched_usernames": [c.username for c in kept_comments],
            "missing_usernames": missing_usernames,
        },
        "all_scraped_comments": [
            {"username": c.username, "text": c.raw_text}
            for c in raw_comment_cards
        ],
        "caption": caption_viral,
        "op_cards": _serialize_cards_for_manifest(voiced_cards, {"main_post", "author_chain"}, post_render=False),
        "kept_comments": _serialize_cards_for_manifest(voiced_cards, {"comment"}, post_render=False),
        "rejected_comments": rejected_info,
        "release_url": args.release_url or "",
    }

    if args.action == "scrape_preview":
        manifest_path = out_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"PREVIEW_MANIFEST={manifest_path}")
        return 0

    out_mp4 = await render_storyboard_video(
        project,
        progress_cb=lambda pct, msg: print(f"[{pct}%] {msg}", flush=True),
        exclude_sfx=exclude_sfx_set,
    )
    info = probe_media_info(out_mp4)
    duration_sec = round(float(info.get("duration") or 0.0), 1)
    size_mb = round(out_mp4.stat().st_size / (1024 * 1024), 2)

    final_mp4 = out_dir / "su_studio_output.mp4"
    shutil.copy2(str(out_mp4), str(final_mp4))

    manifest["op_cards"] = _serialize_cards_for_manifest(project.cards, {"main_post", "author_chain"}, post_render=True)
    manifest["kept_comments"] = _serialize_cards_for_manifest(project.cards, {"comment"}, post_render=True)
    manifest["video_file"] = str(final_mp4)
    manifest["duration"] = duration_sec
    manifest["size_mb"] = size_mb

    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"RENDER_DONE={final_mp4} ({duration_sec}s, {size_mb}MB)")

    if _str2bool(args.send_telegram):
        try:
            cap_html, detail_html = _build_telegram_messages(
                manifest,
                release_url=args.release_url or "",
                publish_note=args.publish_note or "",
            )
            send_telegram_video_report(final_mp4, cap_html, detail_message_html=detail_html)
            print("TELEGRAM_SENT=ok")
        except Exception as exc:
            print(f"TELEGRAM_WARN={exc}", file=sys.stderr)

    return 0


def _run_send_telegram_from_manifest(args: argparse.Namespace) -> int:
    """Đọc manifest.json vừa xuất + link Release (nếu có) để gửi video & thông báo lên Telegram."""
    out_dir = Path(args.out_dir).resolve()
    manifest_path = out_dir / "manifest.json"
    video_path = out_dir / "su_studio_output.mp4"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Không tìm thấy {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if args.release_url:
        manifest["release_url"] = args.release_url

    cap_html, detail_html = _build_telegram_messages(
        manifest,
        release_url=args.release_url or manifest.get("release_url", ""),
        publish_note=args.publish_note or "",
    )
    if video_path.exists():
        send_telegram_video_report(video_path, cap_html, detail_message_html=detail_html)
    else:
        send_telegram_message(detail_html)
    print("TELEGRAM_DISPATCH_OK=true")
    return 0


def _run_notify_published(args: argparse.Namespace) -> int:
    """Gửi thông báo xác nhận Muse AI đã đăng video thành công lên Telegram."""
    send_publish_notification(
        platform=args.platform or "TikTok / Reels",
        published_url=args.published_url or "",
        source_url=args.threads_url or "",
        note=args.publish_note or "",
        video_title=args.video_title or "",
    )
    print("TELEGRAM_PUBLISH_NOTIFY=ok")
    return 0


def _apply_payload_to_args(args: argparse.Namespace, payload: dict[str, Any], raw_argv: list[str]) -> argparse.Namespace:
    """Hợp nhất các khóa cấp cao từ JSON payload vào argparse Namespace (tôn trọng cờ CLI tường minh)."""
    args.payload_cfg = payload
    if not payload:
        return args

    def has_flag(*names: str) -> bool:
        return any(tok.split("=", 1)[0] in names for tok in raw_argv)

    if not has_flag("--action") and payload.get("action"):
        cand = str(payload["action"]).strip()
        if cand in {"auto_produce", "scrape_preview", "notify_published", "send_telegram_manifest"}:
            args.action = cand
    if not has_flag("--threads-url") and payload.get("threads_url") is not None:
        args.threads_url = str(payload["threads_url"]).strip()
    if not has_flag("--demo") and payload.get("demo") is not None:
        args.demo = _str2bool(payload["demo"])
    if not has_flag("--max-comments") and payload.get("max_comments") not in (None, ""):
        args.max_comments = _clamp_int(payload["max_comments"], 1, 20, args.max_comments)
    if not has_flag("--auto-moderate") and payload.get("auto_moderate") is not None:
        args.auto_moderate = "true" if _str2bool(payload["auto_moderate"]) else "false"
    if not has_flag("--bg-category") and payload.get("bg_category"):
        args.bg_category = str(payload["bg_category"]).strip()
    if not has_flag("--send-telegram") and payload.get("send_telegram") is not None:
        args.send_telegram = "true" if _str2bool(payload["send_telegram"]) else "false"
    if not has_flag("--platform") and (payload.get("platform") or payload.get("publish_platform")):
        args.platform = str(payload.get("platform") or payload.get("publish_platform")).strip()
    if not has_flag("--published-url") and payload.get("published_url") is not None:
        args.published_url = str(payload["published_url"]).strip()
    if not has_flag("--publish-note") and payload.get("publish_note") is not None:
        args.publish_note = str(payload["publish_note"]).strip()
    if not has_flag("--video-title") and payload.get("video_title") is not None:
        args.video_title = str(payload["video_title"]).strip()
    return args


def main() -> int:
    parser = argparse.ArgumentParser(description="Su Studio Headless CLI cho GitHub Actions & Muse AI")
    parser.add_argument(
        "--action",
        default="auto_produce",
        choices=["auto_produce", "scrape_preview", "notify_published", "send_telegram_manifest"],
    )
    parser.add_argument("--config-file", default="")
    parser.add_argument("--config-json", default="")
    parser.add_argument("--threads-url", default="")
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--max-comments", type=int, default=5)
    parser.add_argument("--comment-usernames", default="")
    parser.add_argument(
        "--include-usernames",
        default="",
        help="comma-separated usernames to pin first in order, AI fills the remaining slots up to --max-comments",
    )
    parser.add_argument("--auto-moderate", default="true")
    parser.add_argument("--bg-category", default="random")
    parser.add_argument("--voice-mode", default="mix_rule")
    parser.add_argument("--voices", default="")
    parser.add_argument("--op-voice", default="")
    parser.add_argument("--voice-speed", default="")
    parser.add_argument("--speech-sps", default="")
    parser.add_argument("--bgm-volume", type=float, default=0.09)
    parser.add_argument("--out-dir", default="ci_output")
    parser.add_argument("--send-telegram", default="true")
    parser.add_argument("--release-url", default="")
    parser.add_argument("--platform", default="TikTok / Reels")
    parser.add_argument("--published-url", default="")
    parser.add_argument("--publish-note", default="")
    parser.add_argument("--video-title", default="")

    raw_argv = sys.argv[1:]
    args = parser.parse_args(raw_argv)
    payload_cfg = load_json_payload(args.config_file, args.config_json)
    args = _apply_payload_to_args(args, payload_cfg, raw_argv)

    if args.action == "notify_published":
        return _run_notify_published(args)
    if args.action == "send_telegram_manifest":
        return _run_send_telegram_from_manifest(args)
    return asyncio.run(_run_produce(args))


if __name__ == "__main__":
    raise SystemExit(main())
