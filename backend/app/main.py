"""REST API for the KYC pre-filling MVP.

Run: uvicorn app.main:app --reload  (from backend/)
Docs: http://localhost:8000/docs (demo mode only)
"""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import review, settings
from .crypto import Tampered
from .limits import BodyLimit
from .routes import cases, exports, session
from .state import store
from .uploads import UploadRejected

log = logging.getLogger(__name__)
SAMPLE_CASE = Path(__file__).resolve().parent.parent / "samples" / "kyc-0142"
DEMO = settings.MODE == "demo"

app = FastAPI(
    title="KYC Pre-fill API", version="0.4.0",
    docs_url="/docs" if DEMO else None, redoc_url=None, openapi_url="/openapi.json" if DEMO else None,
)
app.add_middleware(BodyLimit)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "X-KYC"],
)
for routes in (session, cases, exports):
    app.include_router(routes.router)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.url.path.startswith("/api/"):
        # Customer data must not be cached by browsers or proxies, and API answers are never pages.
        response.headers["Cache-Control"] = "no-store"
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
    return response


@app.exception_handler(UploadRejected)
async def upload_rejected(_: Request, exc: UploadRejected) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"detail": {"message": str(exc), "file": exc.filename}})


@app.exception_handler(Tampered)
async def tampered(_: Request, exc: Tampered) -> JSONResponse:
    log.critical("Integrity check failed: %s", exc)
    return JSONResponse(status_code=500, content={"detail": "This record failed its integrity check and was not opened."})


def add_sample_case() -> None:
    case, images = review.prefill(settings.CUSTOMER_TYPES[0], sorted(SAMPLE_CASE.glob("*.txt")))
    store.add(case, images)


if DEMO:
    add_sample_case()
