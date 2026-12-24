from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from config import get_settings
from routers import analysis, analytics, auth, decisions, health, responses, surveys, users

settings = get_settings()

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
