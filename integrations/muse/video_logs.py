"""Nhật ký đăng TikTok của một Muse. Chạy từ thư mục gốc với --help."""

import argparse
from datetime import datetime
import json
import os
import sys
from uuid import UUID

import httpx

VIDEO_STATUSES = ("active", "private", "restricted", "deleted", "removed")
VIDEO_FIELDS = {
    "tiktok_account", "video_id", "topic", "caption", "content_type", "source_url",
    "music_title", "duration_seconds", "posted_at", "status", "status_reason",
}


def video_id(value: str) -> str:
    if not isinstance(value, str) or not value.isascii() or not value.isdecimal() or value.startswith("0"):
        raise ValueError("video_id phải là chuỗi chữ số TikTok, giữ nguyên độ chính xác.")
    return value


def read_fields(*, partial: bool) -> dict:
    payload = json.load(sys.stdin)
    if not isinstance(payload, dict) or not payload or payload.keys() - VIDEO_FIELDS:
        raise ValueError("Cần một object JSON chứa các trường được phép ghi của video_logs.")
    if not partial or "video_id" in payload:
        video_id(payload.get("video_id"))
    if not partial or "posted_at" in payload:
        posted = datetime.fromisoformat(str(payload.get("posted_at", "")).replace("Z", "+00:00"))
        if posted.tzinfo is None:
            raise ValueError("posted_at cần múi giờ, ví dụ +07:00.")
    if payload.get("status") == "active":
        payload.setdefault("status_reason", None)
    return payload


def execute(client: httpx.Client, uid: str, args: argparse.Namespace):
    if args.operation == "agents":
        return client.get("/rest/v1/agents", params={"order": "code.asc"}).raise_for_status().json()

    path = "/rest/v1/video_logs"
    if args.operation in ("add", "edit", "status"):
        if args.operation == "status":
            reason = None if args.status == "active" else (args.reason or "").strip()
            if reason == "":
                raise ValueError("Cần --reason khi video không còn active.")
            payload = {"status": args.status, "status_reason": reason}
        else:
            payload = read_fields(partial=args.operation == "edit")
        if args.operation == "add":
            response = client.post(path, json=payload)
        else:
            params = {"agent_id": f"eq.{uid}", "video_id": f"eq.{args.id}"}
            if args.expected:
                params["status"] = f"eq.{args.expected}"
            response = client.patch(path, params=params, json=payload)
        if response.status_code == 409:
            raise ValueError("Trùng video_id. Kiểm tra list --id trước khi thử lại. Không đăng lại video.")
        rows = response.raise_for_status().json()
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


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Nhật ký đăng TikTok của Muse hiện tại")
    operations = parser.add_subparsers(dest="operation", required=True)
    operations.add_parser("agents", help="Tra UUID, mã Muse và kênh đăng")
    operations.add_parser("add", help="Ghi một video đã đăng từ JSON qua stdin")
    edit = operations.add_parser("edit", help="Sửa log của mình bằng các trường JSON qua stdin")
    edit.add_argument("id", type=video_id, help="ID TikTok hiện có trong log")
    edit.add_argument("--expected", choices=VIDEO_STATUSES)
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
    return parser.parse_args(argv)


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
        sys.exit("Lỗi kết nối Supabase. Kiểm tra video_id trước khi thử lại.")
    except (ValueError, httpx.InvalidURL) as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
