"""Module gửi thông báo, báo cáo kiểm duyệt và file video MP4 trực tiếp qua Telegram Bot."""

from __future__ import annotations

import html
import os
from pathlib import Path
import subprocess
from typing import Optional

import httpx

from . import config

TELEGRAM_API_BASE = "https://api.telegram.org"


def _resolve_creds(
    bot_token: Optional[str] = None,
    chat_id: Optional[str] = None,
) -> tuple[str, str]:
    """Lấy Bot Token & Chat ID từ tham số, config runtime hoặc biến môi trường."""
    tok = (
        bot_token
        or config.TELEGRAM_BOT_TOKEN
        or os.getenv("TELEGRAM_BOT_TOKEN", "")
    ).strip()
    cid = (
        chat_id
        or config.TELEGRAM_CHAT_ID
        or os.getenv("TELEGRAM_CHAT_ID", "")
    ).strip()
    return tok, cid


def update_env_file(updates: dict[str, str]) -> None:
    """Lưu hoặc cập nhật an toàn các khóa cấu hình vào file .env ở thư mục gốc."""
    env_path = config.BASE_DIR / ".env"
    existing_lines: list[str] = []
    if env_path.exists():
        existing_lines = env_path.read_text(encoding="utf-8").splitlines()

    remaining = {k: str(v).strip() for k, v in updates.items() if v is not None}
    new_lines: list[str] = []
    for line in existing_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in line:
            new_lines.append(line)
            continue
        key = line.split("=", 1)[0].strip()
        if key in remaining:
            new_lines.append(f"{key}={remaining.pop(key)}")
        else:
            new_lines.append(line)

    for key, val in remaining.items():
        new_lines.append(f"{key}={val}")

    env_path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

    # Cập nhật tức thì trên tiến trình hiện tại
    for k, v in updates.items():
        val = str(v).strip()
        os.environ[k] = val
        if k == "TELEGRAM_BOT_TOKEN":
            config.TELEGRAM_BOT_TOKEN = val
        elif k == "TELEGRAM_CHAT_ID":
            config.TELEGRAM_CHAT_ID = val


def detect_telegram_chat_id(bot_token: Optional[str] = None) -> dict[str, str]:
    """Đọc tin nhắn /start gần nhất gửi cho Bot để tự động điền Chat ID."""
    tok, _ = _resolve_creds(bot_token, None)
    if not tok:
        raise ValueError("Vui lòng nhập TELEGRAM_BOT_TOKEN trước khi dò Chat ID.")

    with httpx.Client(timeout=20.0) as client:
        resp = client.get(f"{TELEGRAM_API_BASE}/bot{tok}/getUpdates", params={"limit": 25})
        data = resp.json()

    if not data.get("ok"):
        raise RuntimeError(f"Lỗi Telegram API: {data.get('description', resp.text)}")

    updates = data.get("result") or []
    for item in reversed(updates):
        msg = item.get("message") or item.get("channel_post") or item.get("edited_message") or {}
        chat = msg.get("chat") or {}
        if chat.get("id") is not None:
            cid = str(chat["id"])
            title = chat.get("title") or chat.get("username") or chat.get("first_name") or cid
            return {
                "status": "ok",
                "chat_id": cid,
                "chat_name": str(title),
                "message": f"Đã tìm thấy Chat ID: {cid} ({title})",
            }

    raise RuntimeError(
        "Chưa thấy tin nhắn nào gửi tới Bot. Hãy mở Telegram, bấm /start hoặc nhắn 'hi' vào Bot rồi bấm dò lại!"
    )


def send_telegram_message(
    text_html: str,
    bot_token: Optional[str] = None,
    chat_id: Optional[str] = None,
    disable_preview: bool = False,
) -> dict:
    """Gửi tin nhắn HTML lên Telegram."""
    tok, cid = _resolve_creds(bot_token, chat_id)
    if not tok or not cid:
        raise ValueError("Chưa cấu hình đầy đủ TELEGRAM_BOT_TOKEN và TELEGRAM_CHAT_ID.")

    with httpx.Client(timeout=25.0) as client:
        resp = client.post(
            f"{TELEGRAM_API_BASE}/bot{tok}/sendMessage",
            json={
                "chat_id": cid,
                "text": text_html[:4090],
                "parse_mode": "HTML",
                "disable_web_page_preview": disable_preview,
            },
        )
        data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(f"Gửi tin nhắn Telegram thất bại: {data.get('description', resp.text)}")
    return data


def check_telegram_bot(
    bot_token: Optional[str] = None,
    chat_id: Optional[str] = None,
) -> dict[str, str]:
    """Kiểm tra token Bot hợp lệ và gửi tin nhắn test nếu đã có Chat ID."""
    tok, cid = _resolve_creds(bot_token, chat_id)
    if not tok:
        return {"status": "error", "message": "Chưa nhập TELEGRAM_BOT_TOKEN."}

    with httpx.Client(timeout=20.0) as client:
        me_resp = client.get(f"{TELEGRAM_API_BASE}/bot{tok}/getMe")
        me = me_resp.json()
    if not me.get("ok"):
        return {"status": "error", "message": f"Token không hợp lệ: {me.get('description', '')}"}

    bot_user = me.get("result", {}).get("username", "SuStudioBot")
    if not cid:
        return {
            "status": "ok",
            "bot_username": bot_user,
            "message": f"Bot @{bot_user} hoạt động tốt! Hãy nhập hoặc tự dò Chat ID để nhận video.",
        }

    send_telegram_message(
        f"✅ <b>Su Studio</b> đã kết nối thành công với Bot <code>@{html.escape(bot_user)}</code>!\n"
        "Từ giờ mọi video xuất từ GitHub Actions & thông báo đăng bài từ <b>Muse AI</b> sẽ được gửi về đây.",
        bot_token=tok,
        chat_id=cid,
    )
    return {
        "status": "ok",
        "bot_username": bot_user,
        "message": f"Đã gửi tin nhắn thử tới Chat ID {cid} qua @{bot_user}!",
    }


def _compress_video_for_telegram(src_mp4: Path, dst_mp4: Path, target_mb: float = 42.0) -> bool:
    """Nén nhẹ video MP4 xuống dưới ngưỡng 47MB để gửi thẳng qua Telegram Bot API."""
    cmd_probe = [
        config.FFPROBE_BIN,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(src_mp4),
    ]
    pr = subprocess.run(cmd_probe, capture_output=True, text=True, timeout=15)
    try:
        dur = max(10.0, float((pr.stdout or "30").strip()))
    except Exception:
        dur = 45.0

    # Tính bitrate tổng để dung lượng nằm gọn ~42MB
    total_kbps = int((target_mb * 8192) / dur)
    video_kbps = max(850, min(5000, total_kbps - 128))
    cmd = [
        config.FFMPEG_BIN,
        "-y",
        "-i",
        str(src_mp4),
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-b:v",
        f"{video_kbps}k",
        "-maxrate",
        f"{int(video_kbps * 1.25)}k",
        "-bufsize",
        f"{video_kbps * 2}k",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-movflags",
        "+faststart",
        str(dst_mp4),
    ]
    res = subprocess.run(cmd, capture_output=True, timeout=240)
    return res.returncode == 0 and dst_mp4.exists() and dst_mp4.stat().st_size <= 48 * 1024 * 1024


def send_telegram_video_report(
    video_path: Path,
    caption_html: str,
    detail_message_html: Optional[str] = None,
    bot_token: Optional[str] = None,
    chat_id: Optional[str] = None,
) -> dict:
    """
    Gửi trực tiếp file video MP4 (tối đa 47MB, tự nén nếu vượt quá) + caption lên Telegram,
    sau đó gửi thêm tin nhắn chi tiết (báo cáo kiểm duyệt + link tải Release) nếu có.
    """
    tok, cid = _resolve_creds(bot_token, chat_id)
    if not tok or not cid:
        raise ValueError("Chưa cấu hình TELEGRAM_BOT_TOKEN và TELEGRAM_CHAT_ID.")
    if not video_path.exists():
        raise FileNotFoundError(f"Không tìm thấy file video: {video_path}")

    upload_file = video_path
    compressed_tmp: Optional[Path] = None
    limit_bytes = 47 * 1024 * 1024
    if video_path.stat().st_size > limit_bytes:
        cand = video_path.with_name(f"{video_path.stem}_tg.mp4")
        if _compress_video_for_telegram(video_path, cand):
            upload_file = cand
            compressed_tmp = cand

    try:
        size_bytes = upload_file.stat().st_size
        # Caption Telegram giới hạn 1024 ký tự cho sendVideo
        short_cap = caption_html[:1000]
        if size_bytes <= 49 * 1024 * 1024:
            with upload_file.open("rb") as fh, httpx.Client(timeout=180.0) as client:
                resp = client.post(
                    f"{TELEGRAM_API_BASE}/bot{tok}/sendVideo",
                    data={
                        "chat_id": cid,
                        "caption": short_cap,
                        "parse_mode": "HTML",
                        "supports_streaming": "true",
                        "width": "1080",
                        "height": "1920",
                    },
                    files={"video": (upload_file.name, fh, "video/mp4")},
                )
                data = resp.json()
            if not data.get("ok"):
                raise RuntimeError(f"Telegram sendVideo lỗi: {data.get('description', resp.text)}")
        else:
            data = send_telegram_message(
                caption_html
                + "\n\n⚠️ File video vượt quá 50MB giới hạn Telegram Bot, vui lòng tải trực tiếp từ link đính kèm bên dưới.",
                bot_token=tok,
                chat_id=cid,
            )

        if detail_message_html:
            send_telegram_message(detail_message_html, bot_token=tok, chat_id=cid, disable_preview=True)
        return data
    finally:
        if compressed_tmp and compressed_tmp.exists():
            compressed_tmp.unlink(missing_ok=True)


def send_publish_notification(
    platform: str,
    published_url: str = "",
    source_url: str = "",
    note: str = "",
    video_title: str = "",
    bot_token: Optional[str] = None,
    chat_id: Optional[str] = None,
) -> dict:
    """Bắn thông báo lên Telegram xác nhận Muse AI đã đăng (hoặc lên lịch) video thành công."""
    lines = [
        "🚀 <b>MUSE AI ĐÃ ĐĂNG VIDEO THÀNH CÔNG!</b>",
        f"• <b>Nền tảng:</b> {html.escape(platform or 'TikTok / Reels')}",
    ]
    if video_title:
        lines.append(f"• <b>Tiêu đề:</b> {html.escape(video_title)}")
    if published_url:
        lines.append(f"• <b>Link bài vừa đăng:</b> {html.escape(published_url)}")
    if source_url:
        lines.append(f"• <b>Bài Threads gốc:</b> {html.escape(source_url)}")
    if note:
        lines.append(f"• <b>Ghi chú Muse AI:</b> {html.escape(note)}")

    return send_telegram_message("\n".join(lines), bot_token=bot_token, chat_id=chat_id)
