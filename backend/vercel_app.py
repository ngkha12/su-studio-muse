"""Entrypoint nhẹ cho Vercel Serverless (chỉ nạp Dashboard API + TikTok OAuth)."""
from fastapi import FastAPI

from backend.dashboard import store
from backend.dashboard.routes import login, router as dashboard_router

store.init()
app = FastAPI(title="Su Studio Dashboard API")
app.include_router(dashboard_router)
app.include_router(login)
