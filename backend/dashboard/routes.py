import asyncio
import logging
import os
from contextlib import asynccontextmanager
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from . import github, store, tiktok

FIREBASE_API_KEY = os.getenv("FIREBASE_API_KEY", "").strip()
FIREBASE_ALLOWED_EMAIL = os.getenv("FIREBASE_ALLOWED_EMAIL", "").strip()


async def _verify_firebase(request: Request):
    # Khi chạy production có cấu hình FIREBASE_API_KEY, xác thực ID token trực tiếp với Firebase Auth.
    api_key = FIREBASE_API_KEY or os.getenv("FIREBASE_API_KEY", "").strip()
    if not api_key:
        return
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(401, "Vui lòng đăng nhập.")
    token = auth[7:].strip()
    if not token:
        raise HTTPException(401, "Vui lòng đăng nhập.")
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
    tasks = [asyncio.create_task(poll(github.pull, 300)), asyncio.create_task(poll(tiktok.sync, 3600))]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


router = APIRouter(prefix="/api/dashboard", dependencies=[Depends(local_only)], lifespan=lifespan)


@router.get("")
async def overview():
    if os.getenv("VERCEL") and github.REPO and github.status["updated"] is None:
        await github.pull()
    return {**store.view(github.REPO), "github": github.status, "configured": tiktok.configured()}


@router.post("/sync/{source}")
async def sync(source: Literal["github", "tiktok"]):
    await (github.pull() if source == "github" else tiktok.sync())
    return await overview()


class ReportRef(BaseModel):
    path: str
    sha: str


@router.post("/reports/read")
async def mark_read(ref: ReportRef):
    with store.db() as con:
        con.execute("""INSERT OR REPLACE INTO report_reads(repo,path,sha)
                       SELECT repo,path,sha FROM reports WHERE repo=? AND path=? AND sha=?""",
                    (github.REPO, ref.path, ref.sha))
    return await overview()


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
    with store.db() as con:
        code = profile.code
        if code:
            conflict = con.execute("SELECT 1 FROM staff WHERE code=? AND id!=?", (code, agent)).fetchone()
            if conflict:
                raise HTTPException(409, "Mã nhân sự này đã được dùng cho Muse khác.")
            con.execute("UPDATE staff SET name=?, role=?, color=?, code=? WHERE id=?",
                        (profile.name, profile.role, profile.color, code, agent))
        else:
            con.execute("UPDATE staff SET name=?, role=?, color=? WHERE id=?",
                        (profile.name, profile.role, profile.color, agent))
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
