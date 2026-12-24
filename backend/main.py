import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool

from config import get_settings
from database import SessionLocal
from routers import analysis, analytics, auth, decisions, health, responses, surveys, users

settings = get_settings()
# Show the app's own INFO logs (e.g. the daily demo cleanup) next to uvicorn's.
_log = logging.getLogger("civicpulse")
_log.setLevel(logging.INFO)
if not _log.handlers:
    _log.addHandler(logging.StreamHandler())
    _log.propagate = False  # printed once, not again by a root handler

app = FastAPI(
    title="CivicPulse AI",
    description="AI-powered civic intelligence platform",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,  # auth uses Bearer tokens, not cookies
    allow_methods=["*"],
    allow_headers=["*"],
    # Browsers hide non-standard response headers from JavaScript unless listed here.
    expose_headers=["X-Analysis-Report-Id", "X-Analysis-Current", "Retry-After"],
)

if settings.demo_daily_reset:
    from services.demo_cleanup import DailyDemoReset

    _daily_demo_reset = DailyDemoReset(SessionLocal)

    @app.middleware("http")
    async def reset_demo_daily(request: Request, call_next):
        # The free server has no scheduler, so the first request of each UTC day
        # resets the demo; later requests return straight away.
        await run_in_threadpool(_daily_demo_reset)
        return await call_next(request)


app.include_router(health.router)
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(surveys.router)
app.include_router(responses.router)
app.include_router(analysis.router)
app.include_router(analysis.quota_router)
app.include_router(analytics.router)
app.include_router(decisions.router)


@app.get("/")
def root():
    return {
        "name": "CivicPulse AI",
        "status": "running",
        "version": "2.0.0",
    }
