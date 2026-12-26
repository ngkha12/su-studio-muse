import asyncio
import base64
import hashlib
import json
import logging
import os
import re
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Literal

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from . import chat, douyin, github, store, tiktok

FIREBASE_API_KEY = os.getenv("FIREBASE_API_KEY", "").strip()
FIREBASE_ALLOWED_EMAIL = os.getenv("FIREBASE_ALLOWED_EMAIL", "").strip()
_TOKEN_CACHE: dict[str, tuple[str, float]] = {}
_OVERVIEW_CACHE: tuple[str, dict] | None = None


def _jwt_exp(token: str) -> float:
    try:
        part = token.split(".")[1]
        part += "=" * (-len(part) % 4)
        payload = json.loads(base64.urlsafe_b64decode(part))
        return float(payload.get("exp") or 0)
    except Exception:
        return 0.0


async def _verify_firebase(request: Request):
    # Xác thực ID token với Firebase Auth và cache kết quả hợp lệ trong RAM tối đa 5 phút (không vượt exp của JWT).
    api_key = FIREBASE_API_KEY or os.getenv("FIREBASE_API_KEY", "").strip()
    if not api_key or not (FIREBASE_ALLOWED_EMAIL or os.getenv("FIREBASE_ALLOWED_EMAIL", "").strip()):
        raise HTTPException(503, "Thiếu cấu hình xác thực dashboard.")
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(401, "Vui lòng đăng nhập.")
    token = auth[7:].strip()
    if not token:
        raise HTTPException(401, "Vui lòng đăng nhập.")
    now = time.time()
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    cached = _TOKEN_CACHE.get(token_hash)
    if cached and cached[1] > now:
        email = cached[0]
    else:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                res = await client.post(
                    f"https://identitytoolkit.googleapis.com/v1/accounts:lookup?key={api_key}",
                    json={"idToken": token},
                )
                if res.status_code != 200:
                    raise HTTPException(401, "Phiên đăng nhập không hợp lệ hoặc đã hết hạn.")
                users = res.json().get("users") or []
                if not users:
                    raise HTTPException(401, "Phiên đăng nhập không hợp lệ.")
                email = (users[0].get("email") or "").strip().lower()
        except HTTPException:
            raise
        except httpx.HTTPError:
            raise HTTPException(503, "Không kiểm tra được phiên đăng nhập Firebase.") from None
        exp = _jwt_exp(token)
        ttl_until = min(now + 300.0, exp - 15.0) if exp > now + 20.0 else now + 60.0
        if len(_TOKEN_CACHE) > 64:
            _TOKEN_CACHE.clear()
        _TOKEN_CACHE[token_hash] = (email, ttl_until)
    allowed_raw = FIREBASE_ALLOWED_EMAIL or os.getenv("FIREBASE_ALLOWED_EMAIL", "").strip()
    if allowed_raw:
        allowed = {e.strip().lower() for e in allowed_raw.split(",") if e.strip()}
        if email not in allowed:
            raise HTTPException(403, "Tài khoản này không được phép truy cập.")


async def local_only(request: Request, response: Response):
    # Chặn cross-origin từ trang khác; cho phép chạy cục bộ hoặc trên bản deploy (Vercel / DASHBOARD_PUBLIC).
    origin = request.headers.get("origin")
    host = request.headers.get("host", "")
    is_local = request.url.hostname in ("127.0.0.1", "localhost", "::1")
    is_public = bool(os.getenv("VERCEL") or os.getenv("DASHBOARD_PUBLIC") == "1")
    expected_proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    if ((not is_local and not is_public)
            or request.headers.get("x-su-dashboard") != "1"
            or (origin and origin != f"{expected_proto}://{host}")):
        raise HTTPException(403, "Yêu cầu không hợp lệ cho dashboard.")
    if is_public:
        await _verify_firebase(request)
    response.headers["Cache-Control"] = "no-store"


async def poll(action, interval):
    while True:
        try:
            await action()
        except Exception:
            logging.getLogger(__name__).error("Dashboard sync failed: %s", action.__module__)
        await asyncio.sleep(interval)


@asynccontextmanager
async def lifespan(app):
    store.init()
    if os.getenv("VERCEL"):
        yield
        return
    tasks = [asyncio.create_task(poll(github.pull, 300)), asyncio.create_task(poll(tiktok.sync, 3600))]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


router = APIRouter(prefix="/api/dashboard", dependencies=[Depends(local_only)], lifespan=lifespan)
router.include_router(chat.router)
router.include_router(douyin.router)


async def overview(meta=None):
    backend = store.backend()
    if meta is not None and hasattr(backend, "revision_meta"):
        data = await asyncio.to_thread(backend.view, github.REPO, meta)
    else:
        data = await asyncio.to_thread(backend.view, github.REPO)
    data.setdefault("github", github.status.copy())
    return {**data, "configured": tiktok.configured(), "managed": bool(os.getenv("VERCEL"))}


@router.get("")
async def dashboard(request: Request, response: Response, tasks: BackgroundTasks):
    global _OVERVIEW_CACHE
    if os.getenv("VERCEL"):
        backend = store.backend()
        if hasattr(backend, "revision_meta"):
            version, due, meta = await asyncio.to_thread(backend.revision_meta, tiktok.configured())
        else:
            version, due = await asyncio.to_thread(backend.revision, tiktok.configured())
            meta = None
        if due:
            tasks.add_task(tiktok.sync)
        etag = f'"{version}-{store.today()}-{github.REPO}-{tiktok.configured()}"'
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers={"Cache-Control": "no-store", "ETag": etag})
        response.headers["ETag"] = etag
        if _OVERVIEW_CACHE and _OVERVIEW_CACHE[0] == etag:
            return _OVERVIEW_CACHE[1]
        payload = await overview(meta=meta)
        _OVERVIEW_CACHE = (etag, payload)
        return payload
    return await overview()


@router.post("/sync/{source}")
async def sync(source: Literal["github", "tiktok"]):
    if source == "tiktok":
        await tiktok.sync()
    elif not os.getenv("VERCEL"):
        await github.pull()
    return await overview()


class ReportRef(BaseModel):
    path: str
    sha: str


class ReportBatchRef(BaseModel):
    items: list[ReportRef] = Field(default_factory=list, max_length=500)


def _quick_etag():
    if not os.getenv("VERCEL"):
        return None
    version, _ = store.backend().revision(False)
    return f'"{version}-{store.today()}-{github.REPO}-{tiktok.configured()}"'


@router.post("/reports/read")
async def mark_read(ref: ReportRef, response: Response):
    global _OVERVIEW_CACHE
    await asyncio.to_thread(store.backend().mark_read, github.REPO, ref.path, ref.sha)
    _OVERVIEW_CACHE = None
    etag = await asyncio.to_thread(_quick_etag)
    if etag:
        response.headers["ETag"] = etag
    return {"ok": True}


@router.post("/reports/read-batch")
async def mark_read_batch(body: ReportBatchRef, response: Response):
    global _OVERVIEW_CACHE
    refs = [(item.path, item.sha) for item in body.items] or None
    await asyncio.to_thread(store.backend().mark_read_batch, github.REPO, refs)
    _OVERVIEW_CACHE = None
    etag = await asyncio.to_thread(_quick_etag)
    if etag:
        response.headers["ETag"] = etag
    return {"ok": True}


class Profile(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=32)
    role: str = Field(min_length=1, max_length=120)
    color: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")
    code: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,32}$")


@router.put("/staff/{agent}")
async def edit(agent: str, profile: Profile):
    if agent not in store.STAFF:
        raise HTTPException(404, "Không tìm thấy Muse.")
    if not await asyncio.to_thread(store.backend().save_profile, agent, profile):
        raise HTTPException(409, "Mã nhân sự này đã được dùng cho Muse khác.")
    return await overview()


class Credentials(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    key: str = Field(pattern=r"^[A-Za-z0-9._~-]{1,256}$")
    secret: str = Field(pattern=r"^[A-Za-z0-9._~+/=-]{1,512}$")


@router.put("/tiktok/app")
async def set_credentials(body: Credentials):
    await tiktok.configure(body.key, body.secret)
    return await overview()


# Top-level browser redirects cannot send the dashboard header. The one-time
# state and HttpOnly session cookie bind this route to a local login attempt.
login = APIRouter()


@login.get(tiktok.CALLBACK, include_in_schema=False)
async def callback(request: Request, state: str = "", code: str = ""):
    request.scope["query_string"] = b""  # Keep authorization codes out of access logs.
    result = "denied"
    allowed = request.url.hostname == "127.0.0.1" or bool(os.getenv("VERCEL") or os.getenv("DASHBOARD_PUBLIC") == "1")
    if code and state and allowed:
        try:
            await tiktok.finish(request, state, code)
            result = "connected"
        except HTTPException:
            result = "failed"
    redirect = RedirectResponse("/dashboard#tiktok-" + result, status_code=303,
                                headers={"Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})
    redirect.delete_cookie("su_oauth", path=tiktok.CALLBACK)
    return redirect


router.add_api_route("/tiktok/start", tiktok.authorize, methods=["POST"])
router.add_api_route("/tiktok/{account}", tiktok.disconnect, methods=["DELETE"])

# A separate write-only API for the private archive workflow. Never accepts
# this credential for human dashboard requests or returns report contents.
@login.post("/api/dashboard/archive", include_in_schema=False)
async def archive(request: Request):
    key = os.getenv("MUSE_ARCHIVE_KEY", "").strip()
    auth = request.headers.get("authorization", "")
    if (not os.getenv("VERCEL") or not key or not github.REPO
            or not secrets.compare_digest(auth.encode(), ("Bearer " + key).encode())):
        raise HTTPException(403, "Không có quyền gửi báo cáo.")
    path = request.headers.get("x-report-path", "")
    if not re.fullmatch(r"reports/[0-9]{4}/[0-9]{2}/[A-Za-z0-9_-]{1,128}\.json", path):
        raise HTTPException(422, "Đường dẫn không hợp lệ.")
    raw = await request.body()
    if len(raw) > 524288:
        raise HTTPException(413, "Báo cáo vượt quá 512 KiB.")
    try:
        report = json.loads(raw)
        stamp = datetime.fromisoformat(report["received_at"]).timestamp()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", report["agent"]):
            raise ValueError()
        if not any(isinstance(report.get(k), str) and report[k].strip() for k in ("summary", "content")):
            raise ValueError()
        payload = json.dumps(report, allow_nan=False, ensure_ascii=False)
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
        raise HTTPException(422, "Báo cáo không hợp lệ.") from None
    # Git blob identifier is identical to the original SQLite cache key.
    sha = hashlib.sha1(b"blob %d\0" % len(raw) + raw, usedforsecurity=False).hexdigest()
    await asyncio.to_thread(store.backend().save_report, github.REPO, path, sha, stamp, payload)
    return {"sha": sha}


# Cron job định kỳ (Vercel Cron & GitHub Actions) tự động kéo snapshot TikTok cuối ngày.
@login.api_route("/api/dashboard/cron/sync", methods=["GET", "POST"], include_in_schema=False)
async def cron_sync(request: Request):
    global _OVERVIEW_CACHE
    secret = os.getenv("CRON_SECRET", "").strip()
    auth = request.headers.get("authorization", "")
    if not secret or not secrets.compare_digest(auth.encode(), ("Bearer " + secret).encode()):
        raise HTTPException(401, "Không có quyền chạy tác vụ đồng bộ.")
    await tiktok.sync()
    backend = store.backend()
    if hasattr(backend, "mark_synced"):
        await asyncio.to_thread(backend.mark_synced)
    _OVERVIEW_CACHE = None
    return {"ok": True, "day": store.today().isoformat(), "synced_at": time.time()}
