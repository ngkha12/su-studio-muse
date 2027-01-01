"""CLI Headless điều phối Su Studio (Máy render thuần túy Flow A cho Muse AI — Threads, Reddit và data story)."""

from __future__ import annotations

import argparse
import asyncio
import datetime
import json
from pathlib import Path
import shutil
import sys
from typing import Any, Optional
import uuid

from .analyzer import (
    SFX_OFF_VALUES,
    build_default_caption,
    clean_vietnamese_tts,
    list_available_sfx_names,
    normalize_ban_tokens,
    prepare_cards_local,
    resolve_sfx_path,
)
from .asset_manager import bgm_paths, ensure_starter_assets, probe_media_info, to_media_url, to_rel_path
from .config import (
    BACKGROUND_CATEGORIES,
    EMOTIONS,
    JOBS_DIR,
    ensure_directories,
)
from .post_media import inspect_videos, video_attachment
from .models import AttachedImage, AttachedVideo, MediaSpec, MemeChoice, RenderConfig, StoryCard, StoryboardProject
from .reddit import muse_login, prepare_reddit_cards, render_reddit_cards, scrape_reddit
from .renderer import render_storyboard_video
from .subtitle_engine import SUBTITLE_PALETTES
from .scraper import (
    capture_threads_storyboard_screenshots,
    download_and_polish_image_url,
    parse_comment_usernames,
    scrape_threads_post,
    select_comments_by_usernames,
)
from .telegram_notifier import (
    send_publish_notification,
    send_telegram_message,
    send_telegram_video_report,
    video_caption,
)
from .tts_engine import (
    DEFAULT_SPS,
    VOICE_PERSONAS,
    _voice_label,
    assign_voices_with_rules,
    format_speed_label,
    normalize_voice_token,
    resolve_speech_sps,
    resolve_voice_selection,
    strip_pause_markers,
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
    for wrapper_key in ("client_payload", "payload", "config", "config_json", "data"):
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


def _opt_float(val: Any, lo: float, hi: float) -> Optional[float]:
    if val is None or val == "":
        return None
    try:
        return max(lo, min(hi, float(val)))
    except (TypeError, ValueError):
        return None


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


def _normalize_card_mode(raw: Any) -> Optional[str]:
    if raw is None:
        return None
    s = str(raw).strip().lower()
    if not s:
        return None
    if s in {"auto"}:
        return "auto"
    if s in {"full", "tron_bai", "full_card", "no_crop", "uncropped"}:
        return "full"
    if s in {"crop", "cat_lung", "truncate", "compact", "preview"}:
        return "crop"
    return None


def _compute_max_full_card_height(cfg: Optional[RenderConfig]) -> int:
    """Tính chiều cao nội dung tối đa của thẻ chế độ full để vừa gọn khung 9:16 và không đè phụ đề."""
    if cfg is None:
        return 1400
    if cfg.subtitle_enabled:
        bottom_limit = max(600, int(cfg.subtitle_y) - 105)
        max_canvas_h = max(480, bottom_limit - 184)
        return max(420, (max_canvas_h - 80) // 2 * 2)
    return 1400


def _raw_to_story_card(raw: Any) -> StoryCard:
    """Chuyển 1 ScrapedCardRaw thành StoryCard (ảnh chụp DOM thật từ Threads)."""
    att_models = [
        AttachedImage(
            image_id=a["image_id"],
            image_path=to_rel_path(a["image_path"]),
            image_url=to_media_url(a["image_path"]),
            width=a.get("width", 900),
            height=a.get("height", 900),
            enabled=True,
        )
        for a in getattr(raw, "attached_images", [])
    ]
    img_path = getattr(raw, "image_path", None)
    rel_img = to_rel_path(img_path) if img_path else ""
    url_img = to_media_url(img_path) if img_path else ""
    return StoryCard(
        card_id=raw.card_id,
        role=raw.role,
        username=raw.username,
        display_name=getattr(raw, "display_name", "") or raw.username,
        raw_text=raw.text,
        clean_tts_text=clean_vietnamese_tts(raw.text),
        likes_str=getattr(raw, "likes_str", ""),
        likes_count=int(getattr(raw, "likes_count", 0) or 0),
        permalink=getattr(raw, "permalink", ""),
        image_path=rel_img,
        image_url=url_img,
        image_width=getattr(raw, "image_width", 940),
        image_height=getattr(raw, "image_height", 360),
        screenshot_source="threads_dom",
        attached_images=att_models,
        transition_sfx="",
    )


def _list_available_bgm_names() -> list[str]:
    return [p.stem for p in bgm_paths()]


def _filter_excluded_comments(comment_cards: list, exclude_usernames: Any) -> list:
    excluded = {u for u, _ in parse_comment_usernames(exclude_usernames)}
    if not excluded:
        return list(comment_cards)
    return [
        c for c in comment_cards
        if (getattr(c, "username", "") or "").strip().lstrip("@").lower() not in excluded
    ]


def _mark_override(card: StoryCard, tag: str) -> None:
    if tag not in card.overrides_applied:
        card.overrides_applied.append(tag)


def _apply_sfx_setting(
    card: StoryCard,
    sfx_val: str,
    exclude_sfx: Optional[set[str]] = None,
) -> None:
    cleaned = str(sfx_val or "").strip()
    card.sfx = cleaned
    card.transition_sfx = cleaned
    if not cleaned or cleaned.lower() in SFX_OFF_VALUES:
        card.meme.selected_sfx_path = None
        card.meme.selected_sfx_name = None
        return

    resolved = resolve_sfx_path(
        cleaned,
        emotion=card.emotion,
        exclude_sfx=exclude_sfx,
        allow_default_fallback=False,
    )
    if resolved:
        card.meme.selected_sfx_path = to_rel_path(resolved)
        card.meme.selected_sfx_name = resolved.name
    else:
        card.meme.selected_sfx_path = None
        card.meme.selected_sfx_name = cleaned


def _apply_single_override(
    card: StoryCard,
    ov: dict[str, Any],
    exclude_sfx: Optional[set[str]] = None,
) -> Optional[str]:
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

    if ov.get("voice_speed") not in (None, ""):
        card.voice_speed_sps = resolve_speech_sps(ov.get("voice_speed"), None, default_sps=DEFAULT_SPS)
        _mark_override(card, "voice_speed")

    tts_raw = ov.get("tts_text") if ov.get("tts_text") is not None else ov.get("clean_tts_text")
    if tts_raw is not None and str(tts_raw).strip():
        card.clean_tts_text = str(tts_raw).strip()
        _mark_override(card, "tts_text")

    sub_raw = ov.get("subtitle_text") if ov.get("subtitle_text") is not None else ov.get("subtitle")
    if sub_raw is not None:
        card.subtitle_text = str(sub_raw).strip() or None
        _mark_override(card, "subtitle_text")

    if ov.get("show_subtitle") is not None:
        card.show_subtitle = _str2bool(ov.get("show_subtitle"))
        _mark_override(card, "show_subtitle")

    if ov.get("subtitle_active_color") not in (None, ""):
        card.subtitle_active_color = str(ov.get("subtitle_active_color")).strip()
        _mark_override(card, "subtitle_active_color")

    emo_raw = ov.get("emotion")
    if emo_raw is not None and str(emo_raw).strip().lower() in EMOTIONS:
        emo = str(emo_raw).strip().lower()
        card.emotion = emo  # type: ignore[assignment]
        card.meme.emotion = emo  # type: ignore[assignment]
        _mark_override(card, "emotion")

    sfx_raw = next(
        (ov.get(k) for k in ("sfx", "transition_sfx", "main_sfx") if ov.get(k) is not None),
        None,
    )
    if sfx_raw is not None:
        _apply_sfx_setting(card, str(sfx_raw).strip(), exclude_sfx=exclude_sfx)
        _mark_override(card, "sfx")

    if ov.get("sfx_volume") not in (None, ""):
        card.sfx_volume = _opt_float(ov.get("sfx_volume"), 0.0, 1.5)
        _mark_override(card, "sfx_volume")

    if ov.get("show_images") is not None:
        card.show_images = _str2bool(ov.get("show_images"))
        _mark_override(card, "show_images")

    cm_raw = next(
        (ov.get(k) for k in ("card_mode", "card_capture_mode", "card_crop_mode", "capture_mode", "crop_mode") if ov.get(k) not in (None, "")),
        None,
    )
    if cm_raw is not None:
        norm_cm = _normalize_card_mode(cm_raw)
        if norm_cm:
            card.card_mode = norm_cm  # type: ignore[assignment]
            _mark_override(card, "card_mode")

    img_dur_raw = next(
        (ov.get(k) for k in ("image_duration", "image_sec", "image_seconds") if ov.get(k) not in (None, "")),
        None,
    )
    if img_dur_raw is not None:
        card.image_duration = _opt_float(img_dur_raw, 0.4, 20.0)
        for att in card.attached_images:
            att.duration = card.image_duration
        _mark_override(card, "image_duration")

    if ov.get("image_screentime") in {"normal", "long"}:
        card.image_screentime = ov["image_screentime"]
        for att in card.attached_images:
            att.screentime = ov["image_screentime"]
        _mark_override(card, "image_screentime")

    img_bgm_raw = next(
        (ov.get(k) for k in ("image_bgm_volume", "preview_bgm_volume") if ov.get(k) not in (None, "")),
        None,
    )
    if img_bgm_raw is not None:
        card.image_bgm_volume = _opt_float(img_bgm_raw, 0.0, 0.45)
        for att in card.attached_images:
            if att.bgm_volume is None:
                att.bgm_volume = card.image_bgm_volume
        _mark_override(card, "image_bgm_volume")

    img_dub_single = next(
        (
            str(ov.get(k)).strip()
            for k in ("image_tts_text", "image_dub", "image_dub_text", "preview_tts_text", "preview_dub")
            if ov.get(k) is not None
        ),
        None,
    )
    img_dubs_raw = next(
        (ov.get(k) for k in ("image_tts_texts", "image_dubs", "preview_dubs") if isinstance(ov.get(k), list)),
        None,
    )
    img_voice_raw = ov.get("image_voice") if ov.get("image_voice") is not None else ov.get("preview_voice")
    img_voice_norm = normalize_voice_token(str(img_voice_raw)) if (img_voice_raw and str(img_voice_raw).strip()) else None
    if img_voice_norm == "mix_rule":
        img_voice_norm = None
    img_spd_raw = ov.get("image_voice_speed") if ov.get("image_voice_speed") is not None else ov.get("preview_voice_speed")
    img_spd_sps = (
        resolve_speech_sps(img_spd_raw, None, default_sps=DEFAULT_SPS)
        if img_spd_raw not in (None, "")
        else None
    )
    img_sub_single = next(
        (str(ov.get(k)).strip() for k in ("image_subtitle_text", "image_subtitle", "preview_subtitle") if ov.get(k) is not None),
        None,
    )
    img_subs_raw = ov.get("image_subtitle_texts") if isinstance(ov.get("image_subtitle_texts"), list) else None

    if img_dub_single is not None or img_dubs_raw is not None:
        for idx_a, att in enumerate(card.attached_images):
            if img_dubs_raw is not None and idx_a < len(img_dubs_raw):
                att.tts_text = str(img_dubs_raw[idx_a] or "").strip() or None
            elif img_dub_single is not None:
                att.tts_text = img_dub_single or None
        _mark_override(card, "image_tts_text")
    if img_voice_norm is not None:
        for att in card.attached_images:
            att.voice_id = img_voice_norm
        _mark_override(card, "image_voice")
    if img_spd_sps is not None:
        for att in card.attached_images:
            att.voice_speed_sps = img_spd_sps
        _mark_override(card, "image_voice_speed")
    if img_sub_single is not None or img_subs_raw is not None:
        for idx_a, att in enumerate(card.attached_images):
            if img_subs_raw is not None and idx_a < len(img_subs_raw):
                att.subtitle_text = str(img_subs_raw[idx_a] or "").strip() or None
            elif img_sub_single is not None:
                att.subtitle_text = img_sub_single or None
        _mark_override(card, "image_subtitle_text")

    pause_raw = ov.get("pause_after") if ov.get("pause_after") is not None else ov.get("tail_pad")
    if pause_raw not in (None, ""):
        card.pause_after = _opt_float(pause_raw, 0.05, 5.0)
        _mark_override(card, "pause_after")

    min_dur_raw = ov.get("min_duration") if ov.get("min_duration") is not None else ov.get("duration")
    if min_dur_raw not in (None, ""):
        card.min_duration = _opt_float(min_dur_raw, 0.5, 25.0)
        _mark_override(card, "min_duration")

    return pinned_voice


def _normalize_comment_overrides(cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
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
    cards: list[StoryCard],
    cfg: dict[str, Any],
    exclude_sfx: Optional[set[str]] = None,
) -> tuple[list[StoryCard], dict[str, str]]:
    pinned_card_voices: dict[str, str] = {}
    if not cards or not cfg:
        return cards, pinned_card_voices

    sfx_enabled = _opt_bool(cfg.get("sfx_enabled"), True)
    global_sfx = cfg.get("transition_sfx") or cfg.get("sfx") or cfg.get("sfx_mode")
    op_sfx = cfg.get("op_sfx")

    for c in cards:
        if not sfx_enabled:
            _apply_sfx_setting(c, "none", exclude_sfx=exclude_sfx)
            _mark_override(c, "sfx_disabled")
        elif global_sfx and not (c.sfx or "").strip():
            _apply_sfx_setting(c, str(global_sfx).strip(), exclude_sfx=exclude_sfx)
            _mark_override(c, "global_sfx")
        if op_sfx and c.role in {"main_post", "author_chain"}:
            _apply_sfx_setting(c, str(op_sfx).strip(), exclude_sfx=exclude_sfx)
            _mark_override(c, "op_sfx")

    op_override = cfg.get("op_override")
    if isinstance(op_override, dict):
        for c in cards:
            if c.role in {"main_post", "author_chain"}:
                pv = _apply_single_override(c, op_override, exclude_sfx=exclude_sfx)
                if pv:
                    pinned_card_voices[c.card_id] = pv

    comment_overrides_norm = _normalize_comment_overrides(cfg)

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
        cu = (c.username or "").strip().lstrip("@").lower()
        ct = (c.raw_text or "").strip().lower()
        if cu in comment_overrides_norm:
            pv = _apply_single_override(c, comment_overrides_norm[cu], exclude_sfx=exclude_sfx)
            if pv:
                pinned_card_voices[c.card_id] = pv
        else:
            for uk, ov in comment_overrides_norm.items():
                if len(uk) >= 3 and (uk in cu or cu in uk):
                    pv = _apply_single_override(c, ov, exclude_sfx=exclude_sfx)
                    if pv:
                        pinned_card_voices[c.card_id] = pv
                    break

        for idx, (iu, ih, iov) in enumerate(inline_items):
            if idx in consumed_inline or iu != cu:
                continue
            if ih and ih not in ct:
                continue
            pv = _apply_single_override(c, iov, exclude_sfx=exclude_sfx)
            if pv:
                pinned_card_voices[c.card_id] = pv
            consumed_inline.add(idx)
            break

    return cards, pinned_card_voices


def _serialize_cards_for_manifest(
    cards: list[StoryCard],
    roles: set[str],
    post_render: bool,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for c in cards:
        if c.role not in roles:
            continue
        sfx_actual = c.rendered_sfx_name if post_render else (c.sfx or (c.meme.selected_sfx_name if c.meme else None))
        entry: dict[str, Any] = {
            "type": "op" if c.role == "main_post" else c.role,
            "role": c.role,
            "username": c.username,
            "display_name": c.display_name,
            "permalink": c.permalink,
            "screenshot_source": c.screenshot_source,
            "text": c.raw_text,
            "tts_text": c.clean_tts_text,
            "subtitle_text": strip_pause_markers(c.subtitle_text or c.clean_tts_text),
            "show_subtitle": c.show_subtitle,
            "likes_str": c.likes_str,
            "likes_count": c.likes_count,
            "voice_id": c.voice_id,
            "voice_label": c.voice_label,
            "emotion": c.emotion,
            "sfx": sfx_actual,
            "show_images": c.show_images,
            "card_mode": c.card_mode,
            "image_screentime": c.image_screentime,
            "image_duration": c.image_duration,
            "image_bgm_volume": c.image_bgm_volume,
            "attached_images": [
                {
                    "image_id": a.image_id,
                    "duration": a.duration,
                    "screentime": a.screentime,
                    "enabled": a.enabled,
                    "tts_text": a.tts_text,
                    "voice_id": a.voice_id,
                    "bgm_volume": a.bgm_volume,
                }
                for a in c.attached_images
            ],
            "overrides_applied": list(c.overrides_applied or []),
        }
        if c.media is not None:
            entry["media"] = [
                {"type": "video", **att.model_dump(exclude={"path"})} if isinstance(att, AttachedVideo)
                else {"type": "image", "image_id": att.image_id, "duration": att.duration, "bgm_volume": att.bgm_volume}
                for att in c.media
            ]
        if c.screenshot_source.startswith("reddit_"):
            entry.update(display_text=c.display_text, text_mode=c.text_mode, subreddit=c.subreddit)
        if post_render:
            entry["card_time_range"] = (
                [c.start_sec, c.end_sec]
                if (c.start_sec is not None and c.end_sec is not None)
                else None
            )
        items.append(entry)
    return items


def build_render_config_from_payload(
    cfg: dict[str, Any],
    resolved_mode: str,
    allowed_voices: list[str],
    resolved_op_voice: Optional[str],
    resolved_sps: float,
    fallback_args: argparse.Namespace,
) -> RenderConfig:
    """Ánh xạ toàn bộ thông số RenderConfig từ JSON payload duy nhất của Muse AI."""
    sfx_enabled = _opt_bool(cfg.get("sfx_enabled"), True)
    bgm_raw = next(
        (cfg.get(k) for k in ("bgm_track", "bgm_file", "bgm") if cfg.get(k) is not None),
        None,
    )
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

    trans_raw = str(cfg.get("transition") or "card_stack").strip().lower()
    if trans_raw in {"cut", "hard_cut", "none"}:
        transition = "cut"
    else:
        # Hỗ trợ card_stack (mặc định) và các alias thân thiện: stack / queue / xep_hang
        transition = "card_stack"

    skip_author_chain = _opt_bool(
        cfg.get("skip_author_chain"),
        bool(getattr(fallback_args, "skip_author_chain", False)),
    )

    card_mode_raw = next(
        (cfg.get(k) for k in ("card_mode", "card_capture_mode", "card_crop_mode", "capture_mode", "crop_mode") if cfg.get(k) not in (None, "")),
        None,
    )
    resolved_card_mode = _normalize_card_mode(card_mode_raw) or "auto"

    video_loop_raw = cfg.get("video_loop") if cfg.get("video_loop") is not None else cfg.get("seamless_loop")
    video_loop_audio_raw = (
        cfg.get("video_loop_audio")
        if cfg.get("video_loop_audio") is not None
        else cfg.get("loop_audio")
    )
    resolved_video_loop = RenderConfig._coerce_video_loop(video_loop_raw)
    resolved_loop_audio = RenderConfig._coerce_video_loop_audio(video_loop_audio_raw)

    bgm_fade_in_raw = cfg.get("bgm_fade_in_sec") if cfg.get("bgm_fade_in_sec") is not None else cfg.get("bgm_fade_in")
    bgm_fade_out_raw = cfg.get("bgm_fade_out_sec") if cfg.get("bgm_fade_out_sec") is not None else cfg.get("bgm_fade_out")
    default_fade_in = 0.35 if (resolved_video_loop != "off" and resolved_loop_audio == "dip") else 0.8
    default_fade_out = 0.65 if (resolved_video_loop != "off" and resolved_loop_audio == "dip") else 2.0

    post_img_sfx = "none" if not sfx_enabled else str(cfg.get("post_image_sfx") or "none").strip()

    return RenderConfig(
        bg_category=str(cfg.get("bg_category") or getattr(fallback_args, "bg_category", "random") or "random"),
        bg_file=bg_file,
        bg_fit_mode="cover_9_16",
        bg_zoom=_clamp_float(cfg.get("bg_zoom"), 1.0, 1.6, 1.0),
        bg_speed=_clamp_float(cfg.get("bg_speed"), 0.8, 2.0, 1.0),
        bg_dim=_clamp_float(cfg.get("bg_dim"), 0.0, 0.85, 0.24),
        transition=transition,  # type: ignore[arg-type]
        transition_duration=_clamp_float(cfg.get("transition_duration"), 0.18, 0.90, 0.42),
        card_mode=resolved_card_mode,  # type: ignore[arg-type]
        video_loop=resolved_video_loop,  # type: ignore[arg-type]
        video_loop_audio=resolved_loop_audio,  # type: ignore[arg-type]
        skip_author_chain=skip_author_chain,
        voice_mode=resolved_mode,  # type: ignore[arg-type]
        allowed_voices=allowed_voices,
        op_voice=resolved_op_voice,
        speech_sps=resolved_sps,
        show_post_images=_opt_bool(cfg.get("show_post_images"), True),
        post_image_duration=_clamp_float(cfg.get("post_image_duration"), 0.5, 15.0, 2.0),
        post_image_long_duration=_clamp_float(cfg.get("post_image_long_duration"), 1.0, 20.0, 4.0),
        post_image_sfx=post_img_sfx,
        card_y_offset=_clamp_int(cfg.get("card_y_offset"), 160, 780, 460),
        use_bg_audio=_opt_bool(cfg.get("use_bg_audio"), False),
        sfx_volume=0.0 if not sfx_enabled else _clamp_float(cfg.get("sfx_volume"), 0.0, 1.5, 1.0),
        tts_volume=_clamp_float(cfg.get("tts_volume"), 0.0, 1.5, 1.0),
        bgm_enabled=bgm_enabled,
        bgm_file=bgm_file,
        bgm_volume=_clamp_float(
            cfg.get("bgm_volume") if cfg.get("bgm_volume") is not None else getattr(fallback_args, "bgm_volume", 0.11),
            0.0,
            0.45,
            0.11,
        ),
        bgm_start_sec=_clamp_float(cfg.get("bgm_start_sec"), 0.0, 300.0, 0.0),
        bgm_fade_in_sec=_clamp_float(bgm_fade_in_raw, 0.0, 10.0, default_fade_in),
        bgm_fade_out_sec=_clamp_float(bgm_fade_out_raw, 0.0, 10.0, default_fade_out),
        subtitle_enabled=_opt_bool(
            cfg.get("subtitle_enabled") if cfg.get("subtitle_enabled") is not None else cfg.get("subtitles"),
            True,
        ),
        subtitle_palette=str(cfg.get("subtitle_palette") or "auto").strip().lower() or "auto",
        subtitle_base_color=str(cfg.get("subtitle_base_color") or "").strip() or None,
        subtitle_active_color=str(cfg.get("subtitle_active_color") or "").strip() or None,
        subtitle_stroke_color=str(cfg.get("subtitle_stroke_color") or "").strip() or None,
        subtitle_font_size=_clamp_int(cfg.get("subtitle_font_size"), 46, 104, 74),
        subtitle_y=_clamp_int(cfg.get("subtitle_y"), 1220, 1720, 1520),
        subtitle_max_words=_clamp_int(cfg.get("subtitle_max_words"), 2, 6, 4),
        subtitle_bounce_scale=_clamp_float(cfg.get("subtitle_bounce_scale"), 1.05, 1.35, 1.22),
    )


async def _ordered_media(specs, snapshot, folder, card_index):
    """Explicit media replaces the automatic image list. Index is per type and per card."""
    media = []
    seen = set()
    for j, spec in enumerate(specs):
        if spec.play_mode == "skip":
            continue
        urls = snapshot.get(f"scraped_{spec.type}_urls") or []
        src = spec.url or (urls[spec.index] if spec.index < len(urls) else None)
        if not src:
            raise ValueError(f"cards[{card_index}].media[{j}]: không thấy {spec.type} ở index {spec.index}.")
        key = f"media_{card_index}_{j}"
        voice = normalize_voice_token(spec.voice) if spec.voice else None
        speed = (resolve_speech_sps(spec.voice_speed, None, default_sps=DEFAULT_SPS)
                 if spec.voice_speed is not None else None)
        if spec.type == "video":
            if src in seen:
                raise ValueError(f"cards[{card_index}]: chỉ chọn một khoảng cho mỗi video.")
            seen.add(src)
            media.append(await video_attachment(spec, src, folder, key, voice, speed))
        else:
            dest = folder / f"{key}.png"
            size = await download_and_polish_image_url(src, dest)
            if not size:
                raise ValueError(f"Không tải được ảnh cards[{card_index}].media[{j}].")
            media.append(AttachedImage(image_id=key, image_url=to_media_url(dest),
                image_path=to_rel_path(dest), width=size[0], height=size[1],
                duration=spec.duration, sfx=spec.sfx, tts_text=spec.tts_text, subtitle_text=spec.subtitle_text,
                voice_id=voice, voice_speed_sps=speed, bgm_volume=spec.bgm_volume))
    return media


async def _build_storyboard_cards_from_payload(
    source_url: str,
    raw_cards_spec: list[dict[str, Any]],
    job_dir: Path,
    skip_author_chain: bool = False,
    scroll_rounds: int = 28,
    exclude_sfx: Optional[set[str]] = None,
    reddit_config: Optional[RenderConfig] = None,
    render_config: Optional[RenderConfig] = None,
) -> tuple[str, list[StoryCard], dict[str, str], list[str]]:
    """Shared Muse overrides and attachments for Threads captures and Reddit cards."""
    if reddit_config is None and (not source_url or not source_url.startswith("http")):
        raise ValueError(
            "mode='storyboard' (Flow A) bắt buộc phải có 'threads_url' hợp lệ để chụp màn hình DOM thật từ Threads."
        )

    job_dir.mkdir(parents=True, exist_ok=True)
    cleaned_specs: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_cards_spec):
        if not isinstance(item, dict):
            continue
        raw_type = str(item.get("type") or item.get("role") or ("op" if idx == 0 else "comment")).strip().lower()
        if raw_type in {"op", "main_post", "main", "post"}:
            role = "main_post"
        elif raw_type in {"author_chain", "chain", "op_chain"}:
            if skip_author_chain:
                continue
            role = "author_chain"
        else:
            role = "comment"

        username = str(item.get("username") or item.get("user") or "").strip().lstrip("@")
        display_name = str(item.get("display_name") or item.get("name") or username).strip()
        permalink = str(item.get("permalink") or "").strip()
        tts_text = str(item.get("tts_text") or item.get("clean_tts_text") or "").strip()
        subtitle_text = str(
            item.get("subtitle_text") if item.get("subtitle_text") is not None else (item.get("subtitle") or "")
        ).strip() or None
        show_subtitle = _opt_bool(item.get("show_subtitle"), True)
        subtitle_active_color = str(item.get("subtitle_active_color") or "").strip() or None
        match_text = str(item.get("match_text") or item.get("text") or item.get("raw_text") or item.get("display_text") or "").strip()

        if reddit_config:
            match_text = str(item.get("match_text") or item.get("text") or "").strip()

        emo_raw = str(item.get("emotion") or "laugh").strip().lower()
        emo = emo_raw if emo_raw in EMOTIONS else "laugh"

        sfx_val = str(item.get("sfx") or "").strip()
        screentime_raw = str(item.get("image_screentime") or "normal").strip().lower()
        screentime = "long" if screentime_raw == "long" else "normal"

        img_dur_single = _opt_float(
            next(
                (item.get(k) for k in ("image_duration", "image_sec", "image_seconds") if item.get(k) not in (None, "")),
                None,
            ),
            0.4,
            20.0,
        )
        img_durations_list: list[Optional[float]] = []
        if isinstance(item.get("image_durations"), list):
            for v in item["image_durations"]:
                img_durations_list.append(_opt_float(v, 0.4, 20.0))

        img_urls: list[str] = []
        if item.get("image_url") and str(item["image_url"]).strip():
            img_urls.append(str(item["image_url"]).strip())
        if isinstance(item.get("image_urls"), list):
            for u in item["image_urls"]:
                if u and str(u).strip() and str(u).strip() not in img_urls:
                    img_urls.append(str(u).strip())

        show_images = _opt_bool(item.get("show_images"), True)
        include_scraped_images = _opt_bool(item.get("include_scraped_images"), False)
        card_mode_item = _normalize_card_mode(
            next(
                (item.get(k) for k in ("card_mode", "card_capture_mode", "card_crop_mode", "capture_mode", "crop_mode") if item.get(k) not in (None, "")),
                None,
            )
        )
        image_sfx = str(item.get("image_sfx") or "").strip() or None
        image_bgm_volume = _opt_float(
            next(
                (item.get(k) for k in ("image_bgm_volume", "preview_bgm_volume") if item.get(k) not in (None, "")),
                None,
            ),
            0.0,
            0.45,
        )

        image_tts_single = next(
            (
                str(item.get(k)).strip()
                for k in ("image_tts_text", "image_dub", "image_dub_text", "preview_tts_text", "preview_dub")
                if item.get(k) not in (None, "")
            ),
            None,
        )
        image_tts_list: list[Optional[str]] = []
        raw_img_tts_list = next(
            (item.get(k) for k in ("image_tts_texts", "image_dubs", "preview_dubs") if isinstance(item.get(k), list)),
            None,
        )
        if raw_img_tts_list is not None:
            for v in raw_img_tts_list:
                image_tts_list.append(str(v).strip() if v not in (None, "") else None)

        raw_img_voice = item.get("image_voice") if item.get("image_voice") is not None else item.get("preview_voice")
        image_voice_norm = (
            normalize_voice_token(str(raw_img_voice))
            if (raw_img_voice and str(raw_img_voice).strip())
            else None
        )
        if image_voice_norm == "mix_rule":
            image_voice_norm = None

        raw_img_spd = (
            item.get("image_voice_speed")
            if item.get("image_voice_speed") is not None
            else item.get("preview_voice_speed")
        )
        image_voice_sps = (
            resolve_speech_sps(raw_img_spd, None, default_sps=DEFAULT_SPS)
            if raw_img_spd not in (None, "")
            else None
        )

        image_sub_single = next(
            (
                str(item.get(k)).strip()
                for k in ("image_subtitle_text", "image_subtitle", "preview_subtitle")
                if item.get(k) not in (None, "")
            ),
            None,
        )
        image_sub_list: list[Optional[str]] = []
        if isinstance(item.get("image_subtitle_texts"), list):
            for v in item["image_subtitle_texts"]:
                image_sub_list.append(str(v).strip() if v not in (None, "") else None)

        card_voice_sps = (
            resolve_speech_sps(item.get("voice_speed"), None, default_sps=DEFAULT_SPS)
            if item.get("voice_speed") not in (None, "")
            else None
        )

        media = item.get("media")
        if media is not None:
            if not isinstance(media, list):
                raise ValueError(f"cards[{idx}].media phải là mảng.")
            media = [MediaSpec.model_validate(m) for m in media]
        cleaned_specs.append(
            {
                "card_id": f"sb_{len(cleaned_specs):02d}_{uuid.uuid4().hex[:4]}",
                "role": role,
                "username": username,
                "display_name": display_name,
                "permalink": permalink,
                "match_text": match_text,
                "reddit": item if reddit_config else {},
                "media": media,
                "tts_text": tts_text,
                "subtitle_text": subtitle_text,
                "show_subtitle": show_subtitle,
                "subtitle_active_color": subtitle_active_color,
                "voice": str(item.get("voice") or item.get("voice_id") or "").strip(),
                "voice_speed_sps": card_voice_sps,
                "emotion": emo,
                "sfx": sfx_val,
                "sfx_volume": _opt_float(item.get("sfx_volume"), 0.0, 1.5),
                "pause_after": _opt_float(
                    item.get("pause_after") if item.get("pause_after") is not None else item.get("tail_pad"),
                    0.05,
                    5.0,
                ),
                "min_duration": _opt_float(
                    item.get("min_duration") if item.get("min_duration") is not None else item.get("duration"),
                    0.5,
                    25.0,
                ),
                "show_images": show_images,
                "include_scraped_images": include_scraped_images,
                "card_mode": card_mode_item,
                "image_urls": img_urls,
                "image_screentime": screentime,
                "image_duration": img_dur_single,
                "image_durations": img_durations_list,
                "image_bgm_volume": image_bgm_volume,
                "image_sfx": image_sfx,
                "image_tts_text": image_tts_single,
                "image_tts_texts": image_tts_list,
                "image_voice": image_voice_norm,
                "image_voice_speed_sps": image_voice_sps,
                "image_subtitle_text": image_sub_single,
                "image_subtitle_texts": image_sub_list,
            }
        )

    if not cleaned_specs:
        raise ValueError("Danh sách 'cards' trong storyboard bị trống hoặc không hợp lệ.")

    if reddit_config:
        max_height = min(1000, reddit_config.subtitle_y - 515) if reddit_config.subtitle_enabled else 1000
        dom_captured = await render_reddit_cards(cleaned_specs, job_dir, max_height, source_url, scroll_rounds)
    else:
        eff_cfg = render_config
        dom_captured = await capture_threads_storyboard_screenshots(
            source_url,
            targets=cleaned_specs,
            job_dir=job_dir,
            scroll_rounds=scroll_rounds,
            default_card_mode=eff_cfg.card_mode if eff_cfg else "auto",
            show_post_images=eff_cfg.show_post_images if eff_cfg else True,
            max_full_card_height=_compute_max_full_card_height(eff_cfg),
        )

    cards: list[StoryCard] = []
    pinned_voices: dict[str, str] = {}
    missing_dom_cards: list[str] = []

    for idx, sp in enumerate(cleaned_specs):
        snap = dom_captured.get(idx)
        if not snap:
            missing_dom_cards.append(f"@{sp['username'] or sp['role']}")
            continue

        # Nguồn ảnh đính kèm: ưu tiên image_url Muse chỉ định; nếu bật include_scraped_images thì lấy thêm từ DOM thật
        final_img_urls = list(sp["image_urls"])
        if not final_img_urls and sp["include_scraped_images"]:
            final_img_urls = list(snap.get("scraped_image_urls") or [])

        att_models: list[AttachedImage] = []
        media = None
        if sp["media"] is not None:
            media = await _ordered_media(sp["media"], snap, job_dir, idx)
        elif sp["show_images"] and final_img_urls:
            for j, img_u in enumerate(final_img_urls):
                att_png = job_dir / f"sb_{idx:02d}_att_{j:02d}_{uuid.uuid4().hex[:4]}.png"
                att_dim = await download_and_polish_image_url(img_u, att_png)
                if att_dim:
                    per_img_dur = (
                        sp["image_durations"][j]
                        if (j < len(sp["image_durations"]) and sp["image_durations"][j] is not None)
                        else sp["image_duration"]
                    )
                    per_img_tts = (
                        sp["image_tts_texts"][j]
                        if j < len(sp["image_tts_texts"])
                        else sp["image_tts_text"]
                    )
                    per_img_sub = (
                        sp["image_subtitle_texts"][j]
                        if j < len(sp["image_subtitle_texts"])
                        else sp["image_subtitle_text"]
                    )
                    att_models.append(
                        AttachedImage(
                            image_id=f"att_{idx:02d}_{j:02d}",
                            image_path=to_rel_path(att_png),
                            image_url=to_media_url(att_png),
                            width=att_dim[0],
                            height=att_dim[1],
                            enabled=True,
                            duration=per_img_dur,
                            screentime=sp["image_screentime"],
                            sfx=sp["image_sfx"],
                            tts_text=per_img_tts,
                            voice_id=sp["image_voice"],
                            voice_speed_sps=sp["image_voice_speed_sps"],
                            subtitle_text=per_img_sub,
                            bgm_volume=sp["image_bgm_volume"],
                        )
                    )

        norm_v = normalize_voice_token(sp["voice"]) if sp["voice"] else None
        if norm_v and norm_v != "mix_rule":
            pinned_voices[sp["card_id"]] = norm_v

        raw_dom_text = snap["raw_text"] if reddit_config else snap.get("raw_text") or sp["match_text"] or sp["tts_text"]
        final_tts = sp["tts_text"] or clean_vietnamese_tts(raw_dom_text)

        card = StoryCard(
            card_id=sp["card_id"],
            role=sp["role"],
            username=sp["username"] or snap.get("display_name") or f"user_{idx + 1}",
            display_name=sp["display_name"] or snap.get("display_name") or sp["username"],
            raw_text=raw_dom_text,
            clean_tts_text=final_tts,
            subtitle_text=sp["subtitle_text"],
            show_subtitle=sp["show_subtitle"],
            subtitle_active_color=sp["subtitle_active_color"],
            likes_str=snap.get("likes_str") or "",
            likes_count=int(snap.get("likes_count") or 0),
            permalink=snap.get("permalink") or sp["permalink"],
            image_path=to_rel_path(snap["image_path"]),
            image_url=to_media_url(snap["image_path"]),
            image_width=snap["image_width"],
            image_height=snap["image_height"],
            card_mode=snap.get("card_mode") or sp["card_mode"],
            screenshot_source=(
                "reddit_screenshot" if sp["reddit"].get("screenshot")
                else "reddit_dom" if reddit_config else "threads_dom"
            ),
            display_text=sp["reddit"].get("display_text", ""),
            text_mode=sp["reddit"].get("text_mode", ""),
            subreddit=sp["reddit"].get("subreddit", ""),
            attached_images=att_models,
            media=media,
            show_images=sp["show_images"],
            image_screentime=sp["image_screentime"],
            image_duration=sp["image_duration"],
            image_bgm_volume=sp["image_bgm_volume"],
            voice_id=norm_v or "nam_hong_bien",
            voice_label=_voice_label(norm_v or "nam_hong_bien"),
            voice_speed_sps=sp["voice_speed_sps"],
            emotion=sp["emotion"],
            sfx=sp["sfx"],
            sfx_volume=sp["sfx_volume"],
            pause_after=sp["pause_after"],
            min_duration=sp["min_duration"],
            transition_sfx=sp["sfx"],
            meme=MemeChoice(enabled=bool(sp["sfx"]), emotion=sp["emotion"], confidence=1.0),
        )
        if sp["sfx"]:
            _apply_sfx_setting(card, sp["sfx"], exclude_sfx=exclude_sfx)
        cards.append(card)

    if not cards:
        raise RuntimeError(
            f"Không chụp được thẻ DOM thật nào từ {source_url} cho danh sách cards (thiếu: {missing_dom_cards})."
        )

    op_username = next((c.username for c in cards if c.role == "main_post"), cards[0].username)
    return op_username, cards, pinned_voices, missing_dom_cards


def _resolve_execution_mode(args: argparse.Namespace, payload_cfg: dict[str, Any]) -> str:
    raw_mode = str(payload_cfg.get("mode") or getattr(args, "mode", "") or "").strip().lower()
    raw_action = str(payload_cfg.get("action") or "").strip().lower()
    if raw_mode == "trivia":
        return "quiz"
    if raw_mode in {"data_fetch", "macro_fetch", "market_fetch"}:
        return "data_fetch"
    if raw_mode in {"chess_analyze", "chess_review"} or (raw_mode == "chess_replay" and raw_action in {"analyze", "chess_analyze", "review"}):
        return "chess_analyze"
    if raw_mode in {"data_story", "login", "chess_replay", "quiz"}:
        return raw_mode
    if raw_mode in {"scrape", "scrape_preview", "pool"}:
        return "scrape"
    if raw_mode in {"storyboard", "render", "cards"}:
        return "storyboard"
    if isinstance(payload_cfg.get("cards"), list) and len(payload_cfg["cards"]) > 0:
        return "storyboard"
    if args.action == "scrape_preview":
        return "scrape"
    return "auto_produce"


def _print_progress(pct, msg):
    print(f"[{pct}%] {msg}", flush=True)


async def _run_produce(args: argparse.Namespace, progress_cb=None) -> int:
    if progress_cb is None:
        progress_cb = _print_progress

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

    exec_mode = _resolve_execution_mode(args, payload_cfg)
    if exec_mode == "login":
        if payload_cfg.get("source") != "reddit":
            raise ValueError("mode login yêu cầu source reddit.")
        manifest = await muse_login(_str2bool(payload_cfg.get("renew", False)))
        (out_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        print("REDDIT_LOGIN=ok")
        return 0

    skip_author_chain = _opt_bool(
        payload_cfg.get("skip_author_chain"),
        bool(getattr(args, "skip_author_chain", False)),
    )
    exclude_sfx_set = normalize_ban_tokens(
        payload_cfg.get("exclude_sfx") if payload_cfg.get("exclude_sfx") is not None else payload_cfg.get("banned_sfx")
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
        default_sps=DEFAULT_SPS,
    )
    speed_label = format_speed_label(resolved_sps)

    render_cfg = build_render_config_from_payload(
        cfg=payload_cfg,
        resolved_mode=resolved_mode,
        allowed_voices=allowed_voices,
        resolved_op_voice=resolved_op_voice,
        resolved_sps=resolved_sps,
        fallback_args=args,
    )

    if exec_mode == "data_fetch":
        from .macro_fetch import fetch_macro_data
        manifest = await fetch_macro_data(payload_cfg, job_id, progress_cb)
        manifest["release_url"] = args.release_url or ""
        manifest_path = out_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"DATA_FETCH_PROVIDER={manifest.get('actual_provider', manifest.get('provider'))}")
        print(f"PREVIEW_MANIFEST={manifest_path}")
        return 0

    if exec_mode == "chess_analyze":
        from .shorts import analyze_chess
        manifest = await analyze_chess(payload_cfg, job_id, progress_cb)
        manifest["release_url"] = args.release_url or ""
        manifest_path = out_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"CHESS_ANALYZE_MOVES={manifest['total_plies']}")
        print(f"PREVIEW_MANIFEST={manifest_path}")
        return 0

    if exec_mode in {"chess_replay", "quiz"}:
        from .shorts import render_short
        video, manifest = await render_short(exec_mode, payload_cfg, render_cfg, job_id, progress_cb)
        return _finish_render(args, out_dir, video, manifest)

    if exec_mode == "data_story":
        from .data_story import render_data_story
        video, manifest = await render_data_story(payload_cfg, render_cfg, job_id, progress_cb)
        return _finish_render(args, out_dir, video, manifest)

    source = str(payload_cfg.get("source") or ("reddit" if payload_cfg.get("reddit_url") else "threads")).lower()
    if source not in {"threads", "reddit"}:
        raise ValueError("source phải là threads hoặc reddit.")
    reddit = source == "reddit"
    source_url = (args.threads_url or str(payload_cfg.get("threads_url") or "")).strip()
    if reddit:
        source_url = str(payload_cfg.get("reddit_url") or payload_cfg.get("source_url") or "").strip()
    if reddit and exec_mode not in {"scrape", "storyboard"}:
        raise ValueError("Reddit cần mode scrape hoặc storyboard với cards do Muse chọn.")

    # ---------------- NHÁNH 1: MODE SCRAPE (FLOW A — CÀO CHỮ & METADATA SÂU, KHÔNG CHỤP THỪA) ----------------
    if exec_mode == "scrape":
        if not source_url:
            raise ValueError(f"mode='scrape' yêu cầu truyền '{source}_url'.")
        max_c = _clamp_int(
            payload_cfg.get("max_comments") if payload_cfg.get("max_comments") not in (None, "") else args.max_comments,
            0,
            150,
            40,
        )
        scroll_rounds = _clamp_int(payload_cfg.get("scroll_rounds"), 6, 40, 24)

        if reddit:
            subreddit, raw_cards = await scrape_reddit(source_url, max_c, scroll_rounds)
            op_username = raw_cards[0].username
        else:
            op_username, raw_cards = await scrape_threads_post(
                source_url,
                job_dir=job_dir,
                max_comments=max_c,
                reserve_extra=0,
                scroll_rounds=scroll_rounds,
                skip_author_chain=skip_author_chain,
                capture_screenshots=False,
            )

        op_post_raw = next((rc for rc in raw_cards if rc.role == "main_post"), None)
        author_chain_raw = [rc for rc in raw_cards if rc.role == "author_chain"]
        comments_raw = [rc for rc in raw_cards if rc.role == "comment"]

        await inspect_videos(raw_cards, job_dir, out_dir, _opt_bool(payload_cfg.get("video_previews"), True))

        def _raw_item_dict(rc, idx: int) -> dict[str, Any]:
            return {
                "index": idx,
                "type": "op" if rc.role == "main_post" else rc.role,
                "username": rc.username,
                "display_name": rc.display_name,
                "text": rc.text,
                "likes_str": rc.likes_str,
                "likes_count": rc.likes_count,
                "image_urls": list(rc.image_urls or []),
                "videos": rc.videos,
                **({"headline": rc.headline, "body": rc.body} if reddit and rc.role == "main_post" else {}),
                "permalink": rc.permalink,
            }

        comments_pool = [_raw_item_dict(rc, i + 1) for i, rc in enumerate(comments_raw)]
        manifest = {
            "job_id": job_id,
            "mode": "scrape",
            "action": "scrape_preview",
            "source": source,
            **({"subreddit": subreddit} if reddit else {}),
            "source_url": source_url,
            "op_username": op_username,
            "skip_author_chain": skip_author_chain,
            "total_comments_scraped": len(comments_pool),
            "op_post": _raw_item_dict(op_post_raw, 0) if op_post_raw else None,
            "author_chain": [_raw_item_dict(rc, i + 1) for i, rc in enumerate(author_chain_raw)],
            "comments_pool": comments_pool,
            "all_scraped_comments": comments_pool,
            "catalog": {
                "voices": [{"id": vid, "label": info["label"]} for vid, info in VOICE_PERSONAS.items()],
                "sfx": list_available_sfx_names(),
                "bgm_tracks": _list_available_bgm_names(),
                "bg_categories": list(BACKGROUND_CATEGORIES.keys()) + ["random"],
                "emotions": EMOTIONS,
                "transitions": ["card_stack", "cut"],
                "subtitle_palettes": ["auto"] + list(SUBTITLE_PALETTES.keys()),
            },
            "release_url": args.release_url or "",
        }
        manifest_path = out_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"SCRAPE_POOL_COUNT={len(comments_pool)}")
        print(f"PREVIEW_MANIFEST={manifest_path}")
        return 0

    # ---------------- NHÁNH 2: MODE STORYBOARD (FLOW A — CHỤP ĐÚNG THẺ DOM THẬT TỪ THREADS) ----------------
    pinned_card_voices: dict[str, str] = {}
    missing_usernames: list[str] = []
    raw_comment_pool_count = 0

    if exec_mode == "storyboard":
        cards_payload = payload_cfg.get("cards")
        if not isinstance(cards_payload, list) or not cards_payload:
            raise ValueError("mode='storyboard' yêu cầu truyền mảng 'cards' (thẻ OP + các thẻ comment).")
        scroll_rounds = _clamp_int(payload_cfg.get("scroll_rounds"), 8, 45, 28)
        op_username, active_cards, pinned_card_voices, missing_usernames = await _build_storyboard_cards_from_payload(
            source_url=source_url,
            raw_cards_spec=prepare_reddit_cards(payload_cfg, cards_payload) if reddit else cards_payload,
            reddit_config=render_cfg if reddit else None,
            render_config=render_cfg,
            job_dir=job_dir,
            skip_author_chain=skip_author_chain,
            scroll_rounds=scroll_rounds,
            exclude_sfx=exclude_sfx_set,
        )
    else:
        # ---------------- NHÁNH 3: AUTO_PRODUCE (CÀO & CHỤP DOM THẬT TRỰC TIẾP) ----------------
        if not source_url:
            raise ValueError("Yêu cầu truyền 'threads_url' hợp lệ để chụp DOM thật từ Threads.")

        comment_usernames_raw = (
            payload_cfg.get("comment_usernames")
            or payload_cfg.get("usernames")
            or payload_cfg.get("selected_usernames")
            or getattr(args, "comment_usernames", "")
        )
        include_usernames_raw = (
            payload_cfg.get("include_usernames")
            or payload_cfg.get("pin_usernames")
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

        max_c = _clamp_int(
            payload_cfg.get("max_comments") if payload_cfg.get("max_comments") not in (None, "") else args.max_comments,
            1,
            30,
            6,
        )
        scrape_limit = max(max_c, len(requested_targets), len(include_targets))
        scroll_rounds = _clamp_int(payload_cfg.get("scroll_rounds"), 8, 35, 22)

        op_username, raw_cards = await scrape_threads_post(
            source_url,
            job_dir=job_dir,
            max_comments=scrape_limit,
            reserve_extra=6,
            scroll_rounds=scroll_rounds,
            target_usernames=combined_target_raw,
            skip_author_chain=skip_author_chain,
            capture_screenshots=True,
            card_mode=render_cfg.card_mode,
            show_post_images=render_cfg.show_post_images,
            max_full_card_height=_compute_max_full_card_height(render_cfg),
        )

        all_models = [_raw_to_story_card(rc) for rc in raw_cards]
        op_cards = [c for c in all_models if c.role in {"main_post", "author_chain"}]
        raw_comment_cards = [c for c in all_models if c.role == "comment"]
        raw_comment_pool_count = len(raw_comment_cards)
        comment_cards = _filter_excluded_comments(raw_comment_cards, exclude_usernames_raw)

        if requested_targets:
            kept_comments, missing_usernames = select_comments_by_usernames(comment_cards, comment_usernames_raw)
            if not kept_comments and comment_cards and not _str2bool(payload_cfg.get("fallback_to_auto_comments", False)):
                avail = ", ".join(f"@{c.username}" for c in comment_cards[:20])
                raise ValueError(
                    f"Không tìm thấy comment nào khớp comment_usernames={missing_usernames}. "
                    f"Các comment cấp 1 cào được: [{avail}]"
                )
        elif include_targets:
            pinned_cmts, missing_usernames = select_comments_by_usernames(comment_cards, include_usernames_raw)
            seen_ids = {c.card_id for c in pinned_cmts}
            rest = [c for c in comment_cards if c.card_id not in seen_ids]
            kept_comments = pinned_cmts + rest[: max(0, max_c - len(pinned_cmts))]
        else:
            kept_comments = comment_cards[:max_c]

        active_cards = op_cards + kept_comments
        default_auto_sfx = str(payload_cfg.get("transition_sfx") or payload_cfg.get("sfx") or "boom_slap_bonk").strip()
        prepare_cards_local(active_cards, default_sfx=default_auto_sfx, exclude_sfx=exclude_sfx_set)

    overridden_cards, extra_pinned = apply_card_overrides(
        active_cards,
        payload_cfg,
        exclude_sfx=exclude_sfx_set,
    )
    pinned_card_voices.update(extra_pinned)

    op_gender = str(payload_cfg.get("op_gender") or "neutral").strip().lower()
    if op_gender not in {"male", "female", "neutral"}:
        op_gender = "neutral"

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
        op_gender_guess=op_gender,  # type: ignore[arg-type]
        cards=voiced_cards,
        render_config=render_cfg,
        created_at=datetime.datetime.now().isoformat(timespec="seconds"),
    )

    out_mp4 = await render_storyboard_video(
        project,
        progress_cb=progress_cb,
        exclude_sfx=exclude_sfx_set,
    )
    custom_cap = str(payload_cfg.get("custom_caption") or "").strip()
    caption_final = custom_cap or (
        f"{project.cards[0].display_text[:180]} #reddit" if reddit else build_default_caption(project)
    )

    manifest = {
        "job_id": job_id,
        "mode": exec_mode,
        "action": args.action,
        "source": source,
        "screenshot_source": project.cards[0].screenshot_source,
        "source_url": source_url,
        "op_username": op_username,
        "skip_author_chain": skip_author_chain,
        "transition": render_cfg.transition,
        "voice_config": {
            "voice_mode": resolved_mode,
            "allowed_voices": allowed_voices,
            "op_voice": resolved_op_voice,
            "speech_sps": resolved_sps,
            "voice_speed_label": speed_label,
        },
        "applied_config": render_cfg.model_dump(),
        "subtitle_palette_report": project.subtitle_palette_report,
        "skipped_short_bgm_ducks": project.skipped_short_bgm_ducks,
        "exclude_sfx": sorted(exclude_sfx_set),
        "missing_cards": missing_usernames,
        "raw_comment_pool_count": raw_comment_pool_count,
        "caption": caption_final,
        "op_cards": _serialize_cards_for_manifest(project.cards, {"main_post", "author_chain"}, post_render=True),
        "kept_comments": _serialize_cards_for_manifest(project.cards, {"comment"}, post_render=True),
    }
    return _finish_render(args, out_dir, out_mp4, manifest)


def _finish_render(args, out_dir: Path, out_mp4: Path, manifest: dict) -> int:
    info = probe_media_info(out_mp4)
    duration_sec = round(float(info.get("duration") or 0.0), 1)
    size_mb = round(out_mp4.stat().st_size / (1024 * 1024), 2)

    final_mp4 = out_dir / "su_studio_output.mp4"
    shutil.copy2(str(out_mp4), str(final_mp4))

    manifest.update({
        "video_file": str(final_mp4),
        "output_name": out_mp4.name,
        "duration": duration_sec,
        "size_mb": size_mb,
        "release_url": args.release_url or "",
    })

    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"RENDER_DONE={final_mp4} ({duration_sec}s, {size_mb}MB)")

    if _str2bool(args.send_telegram):
        try:
            cap_html = video_caption(
                manifest,
                release_url=args.release_url or "",
                publish_note=args.publish_note or "",
            )
            send_telegram_video_report(final_mp4, cap_html)
            print("TELEGRAM_SENT=ok")
        except Exception as exc:
            print(f"TELEGRAM_WARN={exc}", file=sys.stderr)

    return 0


def _run_send_telegram_from_manifest(args: argparse.Namespace) -> int:
    out_dir = Path(args.out_dir).resolve()
    manifest_path = out_dir / "manifest.json"
    video_path = out_dir / "su_studio_output.mp4"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Không tìm thấy {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if args.release_url:
        manifest["release_url"] = args.release_url

    cap_html = video_caption(
        manifest,
        release_url=args.release_url or manifest.get("release_url", ""),
        publish_note=args.publish_note or "",
    )
    if video_path.exists():
        send_telegram_video_report(video_path, cap_html)
    else:
        send_telegram_message(cap_html, disable_preview=True)
    print("TELEGRAM_DISPATCH_OK=true")
    return 0


def _run_notify_published(args: argparse.Namespace) -> int:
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
    args.payload_cfg = payload
    if not payload:
        return args

    def has_flag(*names: str) -> bool:
        return any(tok.split("=", 1)[0] in names for tok in raw_argv)

    if not has_flag("--mode") and payload.get("mode"):
        args.mode = str(payload["mode"]).strip().lower()
    if not has_flag("--action") and payload.get("action"):
        cand = str(payload["action"]).strip()
        if cand in {"auto_produce", "scrape_preview", "notify_published", "send_telegram_manifest"}:
            args.action = cand
    if not has_flag("--threads-url") and payload.get("threads_url") is not None:
        args.threads_url = str(payload["threads_url"]).strip()
    if not has_flag("--max-comments") and payload.get("max_comments") not in (None, ""):
        args.max_comments = _clamp_int(payload["max_comments"], 0, 150, args.max_comments)
    if not has_flag("--skip-author-chain") and payload.get("skip_author_chain") is not None:
        args.skip_author_chain = _str2bool(payload["skip_author_chain"])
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Su Studio Headless Render CLI cho GitHub Actions & Muse AI")
    parser.add_argument(
        "--action",
        default="auto_produce",
        choices=["auto_produce", "scrape_preview", "notify_published", "send_telegram_manifest"],
    )
    parser.add_argument("--mode", default="", choices=["", "scrape", "storyboard", "data_story", "data_fetch", "macro_fetch", "market_fetch", "login", "chess_replay", "chess_analyze", "chess_review", "quiz", "trivia"])
    parser.add_argument("--config-file", default="")
    parser.add_argument("--config-json", default="")
    parser.add_argument("--threads-url", default="")
    parser.add_argument("--max-comments", type=int, default=40)
    parser.add_argument("--skip-author-chain", action="store_true")
    parser.add_argument("--comment-usernames", default="")
    parser.add_argument("--include-usernames", default="")
    parser.add_argument("--bg-category", default="random")
    parser.add_argument("--voice-mode", default="mix_rule")
    parser.add_argument("--voices", default="")
    parser.add_argument("--op-voice", default="")
    parser.add_argument("--voice-speed", default="1.2x")
    parser.add_argument("--speech-sps", default="")
    parser.add_argument("--bgm-volume", type=float, default=0.11)
    parser.add_argument("--out-dir", default="ci_output")
    parser.add_argument("--send-telegram", default="true")
    parser.add_argument("--release-url", default="")
    parser.add_argument("--platform", default="TikTok / Reels")
    parser.add_argument("--published-url", default="")
    parser.add_argument("--publish-note", default="")
    parser.add_argument("--video-title", default="")

    return parser


def main() -> int:
    parser = build_parser()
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
