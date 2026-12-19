"""Server-side Discord adapter for the authenticated Studio dashboard."""

import asyncio
import json
import os
import re
from typing import Annotated
from urllib.parse import quote

import httpx
from fastapi import APIRouter, File, Form, HTTPException, Path, Query, UploadFile
from pydantic import BaseModel, Field

router = APIRouter(prefix="/chat")
API = "https://discord.com/api/v10"
ID = r"^[0-9]{1,20}$"
Snowflake = Annotated[str, Path(pattern=ID)]
MAX_FILE = 4 * 1024 * 1024
TEXT = {0, 5}
THREAD = {10, 11, 12}


def config():
    token = os.getenv("DISCORD_BOT_TOKEN", "").strip()
    guild = os.getenv("DISCORD_GUILD_ID", "").strip()
    allowed = {v.strip() for v in os.getenv("DISCORD_CHANNEL_IDS", "").split(",") if v.strip()}
    if not token or not re.fullmatch(ID, guild) or any(not re.fullmatch(ID, v) for v in allowed):
        raise HTTPException(503, "Kiểm tra DISCORD_BOT_TOKEN, DISCORD_GUILD_ID và DISCORD_CHANNEL_IDS.")
    return token, guild, allowed


async def discord(method, path, **kwargs):
    token, _, _ = config()
    try:
        async with httpx.AsyncClient(timeout=18, headers={"Authorization": f"Bot {token}"}) as client:
            response = await client.request(method, API + path, **kwargs)
    except httpx.HTTPError:
        raise HTTPException(502, "Không kết nối được Discord. Thử lại sau.") from None
    if response.status_code == 429:
        wait = response.headers.get("Retry-After", "5")
        raise HTTPException(
            429, "Discord đang giới hạn yêu cầu. Vui lòng chờ.", headers={"Retry-After": wait}
        )
    if not response.is_success:
        detail = {
            400: "Discord từ chối dữ liệu. Kiểm tra nội dung, tệp hoặc thread đã tồn tại.",
            401: "Bot token không hợp lệ. Kiểm tra cấu hình máy chủ.",
            403: "Bot thiếu quyền trên Discord. Kiểm tra quyền của kênh và vai trò bot.",
            404: "Không tìm thấy server, kênh hoặc tin nhắn. Hãy làm mới.",
            413: "Tệp quá lớn.",
        }.get(response.status_code, "Discord chưa phản hồi. Thử lại sau.")
        status = response.status_code if response.status_code in (400, 403, 404, 413) else 502
        raise HTTPException(status, detail)
    return response.json() if response.content else None


def person(user, nick=None):
    avatar = user.get("avatar")
    return {
        "id": user["id"],
        "name": nick or user.get("global_name") or user["username"],
        "bot": bool(user.get("bot")),
        "avatar": (
            f"https://cdn.discordapp.com/avatars/{user['id']}/{avatar}.png?size=80" if avatar else None
        ),
    }


def channel_info(row):
    return {key: row.get(key) for key in ("id", "parent_id", "type", "name", "position", "topic")}


async def check_channel(channel_id, *, parent=False):
    # Never forward a user-supplied ID to a read/write endpoint outside this guild.
    _, guild, allowed = config()
    channel = await discord("GET", f"/channels/{channel_id}")
    root = channel.get("parent_id") if channel["type"] in THREAD else channel_id
    if (
        channel.get("guild_id") != guild
        or channel["type"] not in (TEXT if parent else TEXT | THREAD)
        or (allowed and root not in allowed)
    ):
        raise HTTPException(403, "Kênh nằm ngoài phạm vi của Chat.")


@router.get("")
async def workspace():
    if not os.getenv("DISCORD_BOT_TOKEN") or not os.getenv("DISCORD_GUILD_ID"):
        return {"configured": False}
    _, guild, allowed = config()
    base = f"/guilds/{guild}"
    # A missing installation gives 404 on the guild but 403 on its channels.
    # Check membership first so a racing channel request cannot mask the cause.
    try:
        info = await discord("GET", base)
    except HTTPException as exc:
        if exc.status_code not in (403, 404):
            raise
        bot = await discord("GET", "/users/@me")
        return {"configured": True, "needsInvite": True, "guildId": guild, "me": person(bot)}
    channels, threads, members, me = await asyncio.gather(
        discord("GET", base + "/channels"),
        discord("GET", base + "/threads/active"),
        discord("GET", base + "/members", params={"limit": 1000}),
        discord("GET", "/users/@me"),
    )
    categories = {c["id"]: c for c in channels if c["type"] == 4}
    rooms = [c for c in channels if c["type"] in TEXT and (not allowed or c["id"] in allowed)]
    rooms.sort(key=lambda c: (categories.get(c.get("parent_id"), {}).get("position", -1), c["position"]))
    ids = {c["id"] for c in rooms}
    return {
        "configured": True,
        "guild": {"id": guild, "name": info["name"]},
        "me": person(me),
        "channels": [
            {**channel_info(c), "group": categories.get(c.get("parent_id"), {}).get("name")} for c in rooms
        ],
        "threads": [channel_info(t) for t in threads["threads"] if t.get("parent_id") in ids],
        "members": [person(m["user"], m.get("nick")) for m in members],
    }


def message(row, with_reference=True):
    ref = row.get("referenced_message")
    # Do not expand forwarded or cross-channel content into a scoped channel.
    reply = (
        message(ref, False) if with_reference and ref and ref.get("channel_id") == row["channel_id"] else None
    )
    return {
        "id": row["id"],
        "content": row.get("content", ""),
        "timestamp": row["timestamp"],
        "edited": bool(row.get("edited_timestamp")),
        "author": person(row["author"]),
        "reply": reply,
        "attachments": [
            {k: f.get(k) for k in ("url", "filename", "content_type", "size")}
            for f in row.get("attachments", [])
        ],
        "reactions": [
            {"emoji": r["emoji"]["name"], "count": r["count"], "me": r["me"]}
            for r in row.get("reactions", [])
            if not r["emoji"].get("id")
        ],
    }


@router.get("/{channel_id}/messages")
async def history(channel_id: Snowflake, before: Annotated[str | None, Query(pattern=ID)] = None):
    await check_channel(channel_id)
    params = {"limit": 50}
    if before:
        params["before"] = before
    rows = await discord("GET", f"/channels/{channel_id}/messages", params=params)
    return {"messages": [message(row) for row in reversed(rows)], "more": len(rows) == 50}


@router.post("/{channel_id}/messages")
async def send(
    channel_id: Snowflake,
    content: str = Form("", max_length=2000),
    reply_to: str | None = Form(None, pattern=ID),
    file: Annotated[UploadFile | None, File()] = None,
):
    if not content.strip() and not file:
        raise HTTPException(422, "Nhập tin nhắn hoặc chọn tệp.")
    await check_channel(channel_id)
    payload = {"content": content, "allowed_mentions": {"parse": ["users"], "replied_user": False}}
    if reply_to:
        payload["message_reference"] = {"message_id": reply_to, "channel_id": channel_id}
    endpoint = f"/channels/{channel_id}/messages"
    if file:
        data = await file.read(MAX_FILE + 1)
        if not data or len(data) > MAX_FILE:
            raise HTTPException(413, "Chọn tệp có nội dung, tối đa 4 MB.")
        name = re.split(r"[/\\]", file.filename or "file")[-1]
        row = await discord(
            "POST",
            endpoint,
            data={"payload_json": json.dumps(payload)},
            files={"files[0]": (name, data, "application/octet-stream")},
        )
    else:
        row = await discord("POST", endpoint, json=payload)
    return {"message": message(row)}


class Reaction(BaseModel):
    emoji: str = Field(min_length=1, max_length=16)
    active: bool


@router.put("/{channel_id}/messages/{message_id}/reaction")
async def react(channel_id: Snowflake, message_id: Snowflake, data: Reaction):
    if not re.fullmatch(r"[^\x00-\x7f]+", data.emoji):
        raise HTTPException(422, "Chọn emoji Unicode.")
    await check_channel(channel_id)
    await discord(
        "PUT" if data.active else "DELETE",
        f"/channels/{channel_id}/messages/{message_id}/reactions/{quote(data.emoji, safe='')}/@me",
    )
    return {"ok": True}


class Thread(BaseModel):
    name: str = Field(min_length=1, max_length=100)


@router.post("/{channel_id}/messages/{message_id}/thread")
async def start_thread(channel_id: Snowflake, message_id: Snowflake, data: Thread):
    await check_channel(channel_id, parent=True)
    row = await discord(
        "POST", f"/channels/{channel_id}/messages/{message_id}/threads", json={"name": data.name.strip()}
    )
    return {"thread": channel_info(row)}
