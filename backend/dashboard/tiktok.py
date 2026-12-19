"""TikTok Login Kit and Display API. One current snapshot per Vietnam calendar day."""
import asyncio
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from urllib.parse import urlencode

import httpx
from fastapi import HTTPException, Request, Response

from ..telegram_notifier import update_env_file
from .store import db, today

API = "https://open.tiktokapis.com/v2/"
KEY = os.getenv("TIKTOK_CLIENT_KEY", "").strip()
SECRET = os.getenv("TIKTOK_CLIENT_SECRET", "").strip()
CALLBACK = "/dashboard/tiktok/callback/"
REDIRECT = "http://127.0.0.1:8000" + CALLBACK
SCOPES = "user.info.basic,user.info.stats,video.list"
FIELDS = "id,title,video_description,create_time,cover_image_url,share_url,like_count,view_count,comment_count,share_count"
lock = asyncio.Lock()
sessions = {}


def configured():
    return bool(KEY and SECRET)


def redirect_uri(request: Request):
    explicit = os.getenv("TIKTOK_REDIRECT_URI", "").strip()
    if explicit:
        return explicit
    if request.url.hostname == "127.0.0.1" and not os.getenv("VERCEL"):
        return REDIRECT
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}{CALLBACK}"


def _sign_cookie(state: str, exp: int, verifier: str) -> str:
    payload = f"{state}.{exp}.{verifier}"
    sig = hmac.new(SECRET.encode(), payload.encode(), hashlib.sha256).hexdigest()
    return base64.urlsafe_b64encode(f"{payload}.{sig}".encode()).decode()


def _verify_cookie(raw: str | None):
    if not raw or not SECRET:
        return None
    try:
        decoded = base64.urlsafe_b64decode(raw.encode()).decode()
        state, exp_s, verifier, sig = decoded.rsplit(".", 3)
        expected = hmac.new(SECRET.encode(), f"{state}.{exp_s}.{verifier}".encode(), hashlib.sha256).hexdigest()
        if not secrets.compare_digest(sig, expected) or int(exp_s) <= time.time():
            return None
        return (state, int(exp_s), verifier)
    except Exception:
        return None


async def configure(key, secret):
    global KEY, SECRET
    async with lock:
        with db() as con:
            if key != KEY and con.execute("SELECT 1 FROM accounts LIMIT 1").fetchone():
                raise HTTPException(409, "Hãy ngắt kết nối các kênh trước khi thay đổi ứng dụng.")
        if not os.getenv("VERCEL"):
            update_env_file({"TIKTOK_CLIENT_KEY": key, "TIKTOK_CLIENT_SECRET": secret})
        KEY, SECRET = key, secret
        sessions.clear()


async def authorize(request: Request, response: Response):
    if not configured():
        raise HTTPException(409, "Thiếu cấu hình TikTok (TIKTOK_CLIENT_KEY / TIKTOK_CLIENT_SECRET).")
    is_public = bool(os.getenv("VERCEL") or os.getenv("DASHBOARD_PUBLIC") == "1")
    if not is_public and request.url.hostname != "127.0.0.1":
        raise HTTPException(409, "Hãy mở http://127.0.0.1:8000/dashboard để kết nối TikTok.")
    now = time.time()
    for sid in list(sessions):
        if sessions[sid][1] <= now:
            del sessions[sid]
    redir = redirect_uri(request)
    is_web = redir.startswith("https://")
    sid, state = secrets.token_urlsafe(32), secrets.token_hex(32)
    verifier = "" if is_web else secrets.token_urlsafe(64)
    exp = int(now + 600)
    if is_public:
        cookie_val = _sign_cookie(state, exp, verifier)
    else:
        sessions[sid] = (state, exp, verifier)
        cookie_val = sid
    response.set_cookie("su_oauth", cookie_val, max_age=600, httponly=True, samesite="lax",
                        secure=is_web, path=CALLBACK)
    params = dict(client_key=KEY, response_type="code", scope=SCOPES, redirect_uri=redir, state=state)
    if verifier:
        # TikTok Desktop specifies hex, unlike the usual base64url PKCE encoding.
        params.update(code_challenge=hashlib.sha256(verifier.encode()).hexdigest(), code_challenge_method="S256")
    return {"url": "https://www.tiktok.com/v2/auth/authorize/?" + urlencode(params)}


async def token(client, **grant):
    response = await client.post(API + "oauth/token/",
                                 data=dict(client_key=KEY, client_secret=SECRET, **grant))
    response.raise_for_status()
    raw = response.json()
    if not set(SCOPES.split(",")).issubset(raw["scope"].split(",")):
        raise ValueError("Missing scope")
    return dict(open_id=raw["open_id"], scope=raw["scope"],
                access_token=raw["access_token"], refresh_token=raw["refresh_token"],
                expires=time.time() + int(raw["expires_in"]),
                refresh_expires=time.time() + int(raw["refresh_expires_in"]))


async def finish(request: Request, state: str, code: str):
    raw_cookie = request.cookies.get("su_oauth")
    is_public = bool(os.getenv("VERCEL") or os.getenv("DASHBOARD_PUBLIC") == "1")
    session = _verify_cookie(raw_cookie) if is_public else sessions.pop(raw_cookie, None)
    if not session or session[1] <= time.time() or not secrets.compare_digest(state.encode(), session[0].encode()):
        raise HTTPException(400, "Phiên không hợp lệ hoặc đã hết hạn. Hãy kết nối lại.")
    redir = redirect_uri(request)
    grant_kwargs = dict(grant_type="authorization_code", code=code, redirect_uri=redir)
    if session[2]:
        grant_kwargs["code_verifier"] = session[2]
    async with lock, httpx.AsyncClient(timeout=25) as client:
        try:
            auth = await token(client, **grant_kwargs)
        except (httpx.HTTPError, KeyError, ValueError, TypeError):
            raise HTTPException(400, "Không lấy được quyền TikTok. Kiểm tra ba quyền và Redirect URI.") from None
        with db() as con:
            con.execute("""INSERT INTO accounts(id, credentials) VALUES(?,?)
                           ON CONFLICT(id) DO UPDATE SET credentials=excluded.credentials""",
                        (auth["open_id"], json.dumps(auth)))
        await collect(client, auth)


async def fresh_token(client, auth):
    if auth["expires"] > time.time() + 300:
        return auth["access_token"]
    if auth["refresh_expires"] <= time.time():
        raise ValueError("Expired")
    new = await token(client, grant_type="refresh_token", refresh_token=auth["refresh_token"])
    if new["open_id"] != auth["open_id"]:
        raise ValueError("Account changed")
    # Commit rotating credentials even if the subsequent video fetch fails.
    with db() as con:
        con.execute("UPDATE accounts SET credentials=? WHERE id=?", (json.dumps(new), auth["open_id"]))
    return new["access_token"]


def data(response):
    response.raise_for_status()
    body = response.json()
    if body.get("error", {}).get("code") not in (None, "ok"):
        raise ValueError("TikTok API error")
    return body["data"]


async def videos(client, headers):
    page, result, seen = {"max_count": 20}, {}, set()
    while True:
        batch = data(await client.post(API + "video/list/", headers=headers,
                                       params={"fields": FIELDS}, json=page))
        for video in batch["videos"]:
            result[video["id"]] = video
        if not batch["has_more"]:
            return list(result.values())
        cursor = batch["cursor"]
        if cursor in seen:
            raise ValueError("Repeated cursor")
        page["cursor"] = cursor
        seen.add(cursor)


async def collect(client, auth):
    account = auth["open_id"]
    error = "Chưa cập nhật được kênh. Thử đồng bộ lại hoặc cấp lại quyền TikTok."
    try:
        headers = {"Authorization": "Bearer " + await fresh_token(client, auth)}
        fields = "open_id,display_name,avatar_url,follower_count,likes_count,video_count"
        user = data(await client.get(API + "user/info/", headers=headers,
                                     params={"fields": fields}))["user"]
        if user["open_id"] != account:
            raise ValueError("Account changed")
        with db() as con:
            con.execute("INSERT OR REPLACE INTO history VALUES(?,?,?,?,?)",
                        (account, today().isoformat(), user["follower_count"],
                         user["likes_count"], user["video_count"]))
            con.execute("UPDATE accounts SET name=?,avatar=?,updated=? WHERE id=?",
                        (user["display_name"], user.get("avatar_url"), time.time(), account))
        error = "Đã lấy số liệu kênh, chưa cập nhật được danh sách video."
        items = await videos(client, headers)
        with db() as con:
            con.execute("UPDATE accounts SET videos=?,error=NULL WHERE id=?", (json.dumps(items), account))
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        with db() as con:
            con.execute("UPDATE accounts SET error=? WHERE id=?", (error, account))


async def sync():
    if not configured():
        return
    async with lock, httpx.AsyncClient(timeout=25) as client:
        with db() as con:
            accounts = [json.loads(row[0]) for row in con.execute("SELECT credentials FROM accounts")]
        for auth in accounts:
            await collect(client, auth)


async def disconnect(account: str):
    async with lock, httpx.AsyncClient(timeout=25) as client:
        with db() as con:
            row = con.execute("SELECT credentials FROM accounts WHERE id=?", (account,)).fetchone()
        if not row:
            raise HTTPException(404, "Không tìm thấy kênh.")
        try:
            access = await fresh_token(client, json.loads(row[0]))
            response = await client.post(API + "oauth/revoke/",
                                         data=dict(client_key=KEY, client_secret=SECRET, token=access))
            response.raise_for_status()
        except (httpx.HTTPError, KeyError, ValueError, TypeError):
            raise HTTPException(409, "Không thu hồi được quyền. Kết nối lại rồi thử lại.") from None
        with db() as con:
            con.execute("DELETE FROM accounts WHERE id=?", (account,))
            con.execute("DELETE FROM history WHERE account=?", (account,))
