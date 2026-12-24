"""Cầu nối Telegram: gửi list duyệt nhanh sau Tầng 3, nhận lệnh duyệt (/ok, /skip), báo Cookie hết hạn và gửi preview."""

from __future__ import annotations

import html
import json
from pathlib import Path
import re
import subprocess
from typing import Any, Optional

import httpx

from .config import DouyinSettings
from .supabase_store import BaseDouyinStore

TELEGRAM_API_BASE = "https://api.telegram.org"


def _short(text: Any, limit: int) -> str:
    clean = " ".join(str(text or "").split())
    return clean if len(clean) <= limit else clean[: limit - 1].rstrip() + "…"


def _require_tg(settings: DouyinSettings) -> tuple[str, str]:
    tok = settings.telegram_bot_token
    cid = settings.telegram_chat_id
    if not tok or not cid:
        raise ValueError("Thiếu TELEGRAM_BOT_TOKEN hoặc TELEGRAM_CHAT_ID trong .env.")
    return tok, cid


def send_message(
    text_html: str,
    settings: DouyinSettings,
    *,
    disable_preview: bool = True,
) -> dict[str, Any]:
    tok, cid = _require_tg(settings)
    with httpx.Client(timeout=25.0) as client:
        resp = client.post(
            f"{TELEGRAM_API_BASE}/bot{tok}/sendMessage",
            json={
                "chat_id": cid,
                "text": text_html,
                "parse_mode": "HTML",
                "disable_web_page_preview": disable_preview,
            },
        )
        data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram sendMessage lỗi: {data.get('description', resp.text)}")
    return data


def format_quick_review_message(videos: list[dict[str, Any]], *, window: str = "hourly") -> str:
    """Tạo tin nhắn duyệt nhanh cực gọn trên Telegram để chủ kênh duyệt 1 dòng lệnh."""
    label = {"hourly": "1 GIỜ QUA", "daily": "24 GIỜ QUA", "weekly": "TUẦN QUA"}.get(
        window, window.upper()
    )
    lines = [
        f"🔥 <b>DOUYIN HOT LIST · {html.escape(label)}</b> ({len(videos)} kèo đã sẵn sàng)",
        "<i>Reply lệnh để Muse AI tự chạy tiếp Tầng 4 (Pre-Dub) → Tầng 5 (Dubbing):</i>",
        "",
    ]
    for idx, v in enumerate(videos, start=1):
        code = str(v.get("short_code") or v.get("aweme_id"))
        title = _short(v.get("summary_vi") or v.get("title") or "Không có tiêu đề", 85)
        author = _short(v.get("author_name") or "creator", 24)
        followers = int(v.get("author_followers") or 0)
        digg = int(v.get("latest_digg_count") or 0)
        share = int(v.get("latest_share_count") or 0)
        lfr = float(v.get("low_fan_ratio") or 0.0)
        v1h = float(v.get("velocity_1h") or 0.0)
        dur = v.get("duration_seconds") or "?"
        url = str(v.get("share_url") or "")
        downloaded = "📥 Đã tải MP4" if v.get("local_dir") else "🔗 Chờ tải"
        badges = []
        if lfr >= 0.5:
            badges.append("🔥Low-Fan")
        if float(v.get("deep_engage_ratio") or 0) >= 0.12:
            badges.append("💎Share cao")
        if v1h >= 500:
            badges.append("⚡Vọt 1h")
        badge_str = f" {' '.join(badges)}" if badges else ""

        lines.append(
            f"<b>{idx}. <code>{html.escape(code)}</code></b> · {dur}s · Điểm <b>{float(v.get('viral_score') or 0):.0f}</b>{badge_str}"
        )
        lines.append(f"   {html.escape(title)}")
        lines.append(
            f"   👤 {html.escape(author)} ({followers:,} flw) · ❤️ {digg:,} · 🔁 {share:,} · LFR {lfr:.2f} · {downloaded}"
        )
        if url:
            lines.append(f'   <a href="{html.escape(url)}">Xem gốc Douyin</a>')
        lines.append("")

    codes_sample = " ".join(str(v.get("short_code")) for v in videos[:2])
    lines.append(f"✅ Duyệt: <code>/ok {html.escape(codes_sample)}</code> hoặc <code>/ok all</code>")
    lines.append(f"⏭️ Bỏ qua: <code>/skip {html.escape(str(videos[0].get('short_code')))}</code>")
    return "\n".join(lines).strip()


def send_quick_review_list(
    store: BaseDouyinStore,
    settings: DouyinSettings,
    *,
    videos: list[dict[str, Any]],
    window: str = "hourly",
) -> Optional[dict[str, Any]]:
    """Gửi list nội dung nhanh lên Telegram và chuyển trạng thái sang awaiting_review."""
    if not videos:
        return None
    text = format_quick_review_message(videos, window=window)
    resp = send_message(text, settings, disable_preview=True)
    msg_id = (resp.get("result") or {}).get("message_id")
    for v in videos:
        patch: dict[str, Any] = {"status": "awaiting_review"}
        if msg_id is not None:
            patch["telegram_message_id"] = int(msg_id)
        store.update_video_fields(str(v["aweme_id"]), patch)
    return resp


def send_cookie_expired_alert(
    settings: DouyinSettings,
    detail: str,
    *,
    screenshot_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Bắn cảnh báo Cookie Douyin hết hạn kèm ảnh chụp GUI QR (nếu có) để chủ kênh quét trong 10s."""
    caption = (
        "⚠️ <b>DOUYIN COOKIE HẾT HẠN / CẦN XÁC MINH</b>\n"
        f"{html.escape(_short(detail, 350))}\n"
        "👉 Mở GUI VM (hoặc quét mã QR trên ảnh) để đăng nhập lại — pipeline sẽ tự chạy tiếp."
    )
    tok, cid = _require_tg(settings)
    if screenshot_path and screenshot_path.exists():
        with screenshot_path.open("rb") as fh, httpx.Client(timeout=45.0) as client:
            resp = client.post(
                f"{TELEGRAM_API_BASE}/bot{tok}/sendPhoto",
                data={"chat_id": cid, "caption": caption, "parse_mode": "HTML"},
                files={"photo": (screenshot_path.name, fh, "image/png")},
            )
            data = resp.json()
        if data.get("ok"):
            return data
    return send_message(caption, settings, disable_preview=True)


def parse_approval_text(text: str) -> tuple[Optional[str], list[str]]:
    """Phân tích lệnh duyệt từ tin nhắn Telegram (/ok DY-AB12CD, /ok all, /skip DY-AB12CD)."""
    raw = (text or "").strip()
    if not raw:
        return None, []
    m = re.match(r"^/(ok|approve|duyet|skip|reject|bo)\b(.*)$", raw, flags=re.IGNORECASE)
    if not m:
        return None, []
    cmd = m.group(1).lower()
    action = "approve" if cmd in {"ok", "approve", "duyet"} else "reject"
    rest = m.group(2).strip()
    if not rest:
        return action, []
    if rest.lower() in {"all", "tatca", "*"}:
        return action, ["ALL"]
    tokens = [tok.strip().strip(",") for tok in re.split(r"[\s,;]+", rest) if tok.strip()]
    return action, tokens


def _load_offset(offset_path: Path) -> int:
    if not offset_path.exists():
        return 0
    try:
        return int(json.loads(offset_path.read_text(encoding="utf-8")).get("offset", 0))
    except Exception:
        return 0


def _save_offset(offset_path: Path, offset: int) -> None:
    offset_path.parent.mkdir(parents=True, exist_ok=True)
    offset_path.write_text(json.dumps({"offset": offset}), encoding="utf-8")


def poll_approval_commands(
    store: BaseDouyinStore,
    settings: DouyinSettings,
    *,
    notify: bool = True,
) -> dict[str, list[str]]:
    """Đọc tin nhắn duyệt từ Telegram (getUpdates) và cập nhật trạng thái approved/rejected trên Supabase."""
    tok, cid = _require_tg(settings)
    offset_path = settings.state_dir / "telegram_offset.json"
    offset = _load_offset(offset_path)

    with httpx.Client(timeout=20.0) as client:
        resp = client.get(
            f"{TELEGRAM_API_BASE}/bot{tok}/getUpdates",
            params={"offset": offset, "limit": 50, "timeout": 0},
        )
        data = resp.json()

    if not data.get("ok"):
        raise RuntimeError(f"Telegram getUpdates lỗi: {data.get('description', resp.text)}")

    approved_codes: list[str] = []
    rejected_codes: list[str] = []
    max_update_id = offset - 1

    for upd in data.get("result") or []:
        uid = int(upd.get("update_id", 0))
        if uid > max_update_id:
            max_update_id = uid
        msg = upd.get("message") or upd.get("channel_post") or {}
        chat_id = str((msg.get("chat") or {}).get("id", ""))
        if chat_id != str(cid):
            continue
        action, tokens = parse_approval_text(str(msg.get("text") or ""))
        if not action or not tokens:
            continue

        targets: list[dict[str, Any]] = []
        if tokens == ["ALL"]:
            targets = store.list_videos(statuses=["awaiting_review", "shortlisted"], limit=20)
        else:
            for tok_item in tokens:
                rec = None
                if tok_item.isdigit():
                    rec = store.get_video(tok_item)
                if rec is None:
                    rec = store.get_video_by_short_code(tok_item)
                if rec:
                    targets.append(rec)

        new_status = "approved" if action == "approve" else "rejected"
        for rec in targets:
            store.update_video_fields(str(rec["aweme_id"]), {"status": new_status})
            code = str(rec.get("short_code") or rec["aweme_id"])
            if action == "approve" and code not in approved_codes:
                approved_codes.append(code)
            elif action == "reject" and code not in rejected_codes:
                rejected_codes.append(code)

    if max_update_id >= offset:
        _save_offset(offset_path, max_update_id + 1)

    if notify and (approved_codes or rejected_codes):
        parts = []
        if approved_codes:
            parts.append(
                f"✅ Đã duyệt: <code>{html.escape(', '.join(approved_codes))}</code> — Muse AI tự chạy Tầng 4 & 5."
            )
        if rejected_codes:
            parts.append(f"⏭️ Đã bỏ qua: <code>{html.escape(', '.join(rejected_codes))}</code>")
        send_message("\n".join(parts), settings, disable_preview=True)

    return {"approved": approved_codes, "rejected": rejected_codes}


def send_preview_video(
    video_path: Path,
    video_record: dict[str, Any],
    settings: DouyinSettings,
    *,
    note: str = "",
) -> dict[str, Any]:
    """Gửi video MP4 preview (tự nén nếu > 47MB) lên Telegram cho chủ kênh duyệt."""
    tok, cid = _require_tg(settings)
    if not video_path.exists():
        raise FileNotFoundError(f"Không tìm thấy video: {video_path}")

    code = str(video_record.get("short_code") or video_record.get("aweme_id") or "")
    title = _short(video_record.get("hook_vi") or video_record.get("summary_vi") or video_record.get("title"), 90)
    caption = "\n".join(
        filter(
            None,
            [
                f"🎬 <b>Preview · <code>{html.escape(code)}</code></b>",
                html.escape(title) if title else "",
                html.escape(_short(note, 180)) if note else "",
            ],
        )
    )

    upload_path = video_path
    tmp_compressed: Optional[Path] = None
    if video_path.stat().st_size > 47 * 1024 * 1024:
        cand = video_path.with_name(f"{video_path.stem}_tg.mp4")
        cmd = [
            "ffmpeg", "-y", "-i", str(video_path),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
            "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
            str(cand),
        ]
        res = subprocess.run(cmd, capture_output=True, timeout=240)
        if res.returncode == 0 and cand.exists() and cand.stat().st_size <= 49 * 1024 * 1024:
            upload_path = cand
            tmp_compressed = cand

    try:
        with upload_path.open("rb") as fh, httpx.Client(timeout=180.0) as client:
            resp = client.post(
                f"{TELEGRAM_API_BASE}/bot{tok}/sendVideo",
                data={
                    "chat_id": cid,
                    "caption": caption,
                    "parse_mode": "HTML",
                    "supports_streaming": "true",
                },
                files={"video": (upload_path.name, fh, "video/mp4")},
            )
            data = resp.json()
        if not data.get("ok"):
            raise RuntimeError(f"Telegram sendVideo lỗi: {data.get('description', resp.text)}")
        return data
    finally:
        if tmp_compressed and tmp_compressed.exists():
            tmp_compressed.unlink(missing_ok=True)
