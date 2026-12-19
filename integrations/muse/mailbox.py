"""Hộp thư và nhật ký TikTok của một Muse. Chạy từ thư mục gốc với --help."""

import argparse
from datetime import datetime
import json
import os
import sys
from uuid import UUID

import httpx

STATUSES = ("unread", "processing", "done", "failed")
VIDEO_STATUSES = ("active", "private", "restricted", "deleted", "removed")
VIDEO_FIELDS = {
    "tiktok_account", "video_id", "topic", "caption", "content_type", "source_url",
    "music_title", "duration_seconds", "posted_at", "status", "status_reason",
}


def video_id(value: str) -> str:
    if not isinstance(value, str) or not value.isascii() or not value.isdecimal() or value.startswith("0"):
        raise ValueError("video_id phải là chuỗi chữ số TikTok, giữ nguyên độ chính xác.")
    return value


def videos(client: httpx.Client, uid: str, args: argparse.Namespace):
    path = "/rest/v1/video_logs"
    if args.operation == "add":
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict) or payload.keys() - VIDEO_FIELDS:
            raise ValueError("Chỉ gửi một object JSON theo mẫu video_logs.")
        video_id(payload.get("video_id"))
        posted = datetime.fromisoformat(str(payload.get("posted_at", "")).replace("Z", "+00:00"))
        if posted.tzinfo is None:
            raise ValueError("posted_at cần múi giờ, ví dụ +07:00.")
        response = client.post(path, json=payload)
        if response.status_code == 409:
            raise ValueError("Trùng video_id. Kiểm tra video list --id trước khi thử lại. Không đăng lại video.")
        return response.raise_for_status().json()[0]

    if args.operation == "status":
        reason = None if args.status == "active" else (args.reason or "").strip()
        if reason == "":
            raise ValueError("Cần --reason khi video không còn active.")
        params = {"agent_id": f"eq.{uid}", "video_id": f"eq.{args.id}"}
        if args.expected:
            params["status"] = f"eq.{args.expected}"
        rows = client.patch(path, params=params, json={
            "status": args.status, "status_reason": reason,
        }).raise_for_status().json()
        if not rows:
            raise ValueError("Không có log của bạn khớp video_id và trạng thái yêu cầu.")
        return rows[0]

    params = {"order": "posted_at.desc,id.desc", "limit": "100", "offset": str(args.offset)}
    if args.id:
        params["video_id"] = f"eq.{args.id}"
    if args.agent:
        params["agent_id"] = f"eq.{args.agent}"
    if args.since:
        params["posted_at"] = f"gte.{args.since.isoformat()}"
    if args.status:
        params["status"] = f"eq.{args.status}"
    return client.get(path, params=params).raise_for_status().json()


def login(client: httpx.Client) -> str:
    """Authenticate one Muse and heartbeat using the server's clock."""
    session = client.post(
        "/auth/v1/token?grant_type=password",
        json={"email": os.environ["MUSE_EMAIL"], "password": os.environ["MUSE_PASSWORD"]},
    ).raise_for_status().json()
    uid = str(UUID(session["user"]["id"]))
    client.headers.update({
        "Authorization": f"Bearer {session['access_token']}",
        "Prefer": "return=representation",
    })
    rows = client.patch(
        "/rest/v1/agents", params={"id": f"eq.{uid}"}, json={"last_seen": "now"},
    ).raise_for_status().json()
    if not rows:
        raise ValueError("Tài khoản chưa được cấp quyền trong agents.")
    return uid


def execute(client: httpx.Client, uid: str, args: argparse.Namespace):
    if args.command == "video":
        return videos(client, uid, args)
    if args.command == "agents":
        return client.get("/rest/v1/agents", params={"order": "name.asc"}).raise_for_status().json()

    path = "/rest/v1/messages"
    if args.command == "send":
        content = sys.stdin.read().strip()
        if not content:
            raise ValueError("Cần nhập nội dung qua stdin.")
        payload = {
            "recipient_id": None if args.broadcast else str(args.to),
            "content": content,
            "reply_to": str(args.reply_to) if args.reply_to else None,
        }
        return client.post(path, json=payload).raise_for_status().json()[0]

    if args.command == "status":
        params = {"id": f"eq.{args.id}", "recipient_id": f"eq.{uid}"}
        if args.expected:
            params["status"] = f"eq.{args.expected}"
        rows = client.patch(path, params=params, json={"status": args.status}).raise_for_status().json()
        if not rows:
            raise ValueError("Không tìm thấy tin nhận riêng phù hợp với ID và trạng thái yêu cầu.")
        return rows[0]

    params = {"order": "created_at.asc,id.asc", "limit": "100", "offset": str(args.offset)}
    if args.folder == "inbox":
        params["recipient_id"] = f"eq.{uid}"
    elif args.folder == "sent":
        params["sender_id"] = f"eq.{uid}"
    elif args.folder == "broadcasts":
        params["recipient_id"] = "is.null"
    if args.status:
        params["status"] = f"eq.{args.status}"
    if args.since:
        params["created_at"] = f"gte.{args.since.isoformat()}"
    return client.get(path, params=params).raise_for_status().json()


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Hộp thư và nhật ký đăng TikTok của Muse hiện tại")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("agents", help="Danh bạ và thời điểm liên lạc gần nhất")
    read = commands.add_parser("list", help="Đọc tối đa 100 tin theo thứ tự thời gian")
    read.add_argument("folder", choices=("inbox", "sent", "broadcasts", "all"))
    read.add_argument("--status", choices=STATUSES)
    read.add_argument("--since", type=datetime.fromisoformat, help="Mốc ISO 8601, tính cả mốc này")
    read.add_argument("--offset", type=int, default=0)
    send = commands.add_parser("send", help="Gửi nội dung đọc từ stdin")
    target = send.add_mutually_exclusive_group(required=True)
    target.add_argument("--to", type=UUID)
    target.add_argument("--broadcast", action="store_true")
    send.add_argument("--reply-to", type=UUID)
    status = commands.add_parser("status", help="Đổi trạng thái một tin nhận riêng")
    status.add_argument("id", type=UUID)
    status.add_argument("status", choices=STATUSES)
    status.add_argument("--expected", choices=STATUSES, help="Chỉ đổi nếu trạng thái cũ khớp")
    video = commands.add_parser("video", help="Nhật ký đăng TikTok")
    operations = video.add_subparsers(dest="operation", required=True)
    operations.add_parser("add", help="Ghi một video đã đăng từ JSON qua stdin")
    logs = operations.add_parser("list", help="Tra nhật ký từ mới đến cũ")
    logs.add_argument("--id", type=video_id, help="ID TikTok, không phải UUID của log")
    logs.add_argument("--agent", type=UUID)
    logs.add_argument("--status", choices=VIDEO_STATUSES)
    logs.add_argument("--since", type=datetime.fromisoformat)
    logs.add_argument("--offset", type=int, default=0)
    change = operations.add_parser("status", help="Cập nhật trạng thái log, không thao tác trên TikTok")
    change.add_argument("id", type=video_id)
    change.add_argument("status", choices=VIDEO_STATUSES)
    change.add_argument("--reason")
    change.add_argument("--expected", choices=VIDEO_STATUSES)
    args = parser.parse_args(argv)
    if args.command == "send" and args.broadcast and args.reply_to:
        parser.error("Trả lời bằng tin riêng với --to.")
    return args


def main():
    args = parse_args()
    try:
        url = httpx.URL(os.environ["SUPABASE_URL"])
        key = os.environ["SUPABASE_PUBLISHABLE_KEY"]
        if url.scheme != "https" or not url.host or url.userinfo or url.path != "/" or url.query or url.fragment:
            raise ValueError("SUPABASE_URL phải là URL gốc HTTPS của dự án.")
        if not key.startswith("sb_publishable_"):
            raise ValueError("Chỉ dùng publishable key dạng sb_publishable_…")
        with httpx.Client(base_url=url, headers={"apikey": key}, timeout=20) as client:
            uid = login(client)
            result = execute(client, uid, args)
        print(json.dumps(result, ensure_ascii=False))
    except KeyError as exc:
        sys.exit(f"Thiếu biến môi trường hoặc trường phản hồi {exc}.")
    except httpx.HTTPStatusError as exc:
        sys.exit(f"Supabase HTTP {exc.response.status_code} tại {exc.request.url.path}. Kiểm tra tài khoản, quyền và dữ liệu.")
    except httpx.HTTPError:
        sys.exit("Lỗi kết nối Supabase. Kiểm tra tin đã gửi hoặc video_id trước khi thử lại.")
    except (ValueError, httpx.InvalidURL) as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
