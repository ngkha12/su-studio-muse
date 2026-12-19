"""Entrypoint nhẹ cho Vercel Serverless (chỉ nạp Dashboard API + TikTok OAuth)."""
import logging

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from google.api_core.exceptions import GoogleAPICallError
from google.auth.exceptions import GoogleAuthError

from backend.dashboard import cloud
from backend.dashboard.routes import login, router as dashboard_router

app = FastAPI(title="Su Studio Dashboard API")
app.add_middleware(GZipMiddleware, minimum_size=500)
app.include_router(dashboard_router)
app.include_router(login)


@app.middleware("http")
async def workload_identity(request, call_next):
    # Pass the request identity into asyncio.to_thread, never into the browser.
    token = cloud.oidc.set(request.headers.get("x-vercel-oidc-token", ""))
    try:
        return await call_next(request)
    except (GoogleAuthError, GoogleAPICallError, RuntimeError) as exc:
        logging.error("Dashboard storage unavailable (%s)", type(exc).__name__)
        return JSONResponse({"detail": "Không truy cập được Firestore. Hãy thử lại sau."},
                            status_code=503, headers={"Cache-Control": "no-store"})
    finally:
        cloud.oidc.reset(token)
