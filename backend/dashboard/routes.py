import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from . import github, store, tiktok


async def local_only(request: Request, response: Response):
    # Studio's other APIs allow cross-origin calls. Keep reports and OAuth local.
    origin = request.headers.get("origin")
    if (request.url.hostname not in ("127.0.0.1", "localhost", "::1")
            or request.headers.get("x-su-dashboard") != "1"
            or (origin and origin != f"{request.url.scheme}://{request.headers['host']}")):
        raise HTTPException(403, "Hãy mở dashboard trên máy chạy Su Studio.")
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
def overview():
    return {**store.view(github.REPO), "github": github.status, "configured": tiktok.configured()}


@router.post("/sync/{source}")
async def sync(source: Literal["github", "tiktok"]):
    await (github.pull() if source == "github" else tiktok.sync())
    return overview()


class ReportRef(BaseModel):
    path: str
    sha: str


@router.post("/reports/read")
def mark_read(ref: ReportRef):
    with store.db() as con:
        con.execute("""INSERT OR REPLACE INTO report_reads(repo,path,sha)
                       SELECT repo,path,sha FROM reports WHERE repo=? AND path=? AND sha=?""",
                    (github.REPO, ref.path, ref.sha))
    return overview()


class Profile(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=32)
    role: str = Field(min_length=1, max_length=120)
    color: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")


@router.put("/staff/{agent}")
def edit(agent: str, profile: Profile):
    if agent not in store.STAFF:
        raise HTTPException(404, "Không tìm thấy Muse.")
    with store.db() as con:
        con.execute("UPDATE staff SET name=?, role=?, color=? WHERE id=?",
                    (profile.name, profile.role, profile.color, agent))
    return overview()


class Credentials(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    key: str = Field(pattern=r"^[A-Za-z0-9._~-]{1,256}$")
    secret: str = Field(pattern=r"^[A-Za-z0-9._~+/=-]{1,512}$")


@router.put("/tiktok/app")
async def set_credentials(body: Credentials):
    await tiktok.configure(body.key, body.secret)
    return overview()


# Top-level browser redirects cannot send the dashboard header. The one-time
# state and HttpOnly session cookie bind this route to a local login attempt.
login = APIRouter()


@login.get(tiktok.CALLBACK, include_in_schema=False)
async def callback(request: Request, state: str = "", code: str = ""):
    request.scope["query_string"] = b""  # Keep authorization codes out of access logs.
    result = "denied"
    if code and state and request.url.hostname == "127.0.0.1":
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
