from collections import deque
from datetime import datetime, timezone
import json
import logging
import shutil
from time import monotonic
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.permissions import Member, roles
from app.core.security import correlation, require
from app.db.models import DocumentProcessingJob, ScheduleRecoveryCase
from app.db.session import DB, engine
from app.modules import (
    accounting,
    analytics,
    auth,
    availability,
    branches,
    compensation,
    courses,
    crm,
    documents,
    enrollments,
    extensions,
    finance,
    fleet,
    onboarding,
    garage,
    interest_forms,
    learning,
    licences,
    lifecycle,
    notifications,
    payroll,
    recovery,
    referrals,
    reports_bi,
    routing,
    scheduling,
    scheduling_prep,
    schools,
    search,
    simulators,
    transport,
    workspace,
)

app = FastAPI(title=settings.app_name)
for router in [
    auth.router,
    schools.router,
    branches.router,
    lifecycle.router,
    workspace.router,
    search.router,
    notifications.router,
    extensions.router,
    referrals.router,
    crm.router,
    interest_forms.router,
    courses.router,
    enrollments.router,
    documents.router,
    transport.router,
    availability.router,
    fleet.router,
    garage.router,
    routing.router,
    scheduling.router,
    recovery.router,
    scheduling_prep.router,
    simulators.router,
    payroll.router,
    accounting.router,
    finance.router,
    compensation.router,
    learning.router,
    licences.router,
    analytics.router,
    reports_bi.router,
    onboarding.router,
]:
    app.include_router(router, prefix="/api/v1")

logger = logging.getLogger("firstgear.api")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


@app.get("/health")
def health(response: Response):
    if settings.app_env == "development" and settings.email_provider == "development":
        response.headers["X-Local-Outbox"] = "enabled"
    db_status = "ok"
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        db_status = "error"
    return {
        "status": "ok" if db_status == "ok" else "degraded",
        "database": db_status,
        "worker_mode": "native",
    }


@app.get("/api/v1/schools/{school_id}/system/status")
def system_status(db: DB, m: Member):
    require(roles(db, m) & {"owner", "admin"}, 403, "System status restricted to owner or admin")
    pending_jobs = db.scalar(
        select(func.count(DocumentProcessingJob.id)).filter(
            DocumentProcessingJob.school_id == m.school_id,
            DocumentProcessingJob.status.in_(["PENDING", "FAILED"]),
        )
    ) or 0
    pending_recovery = db.scalar(
        select(func.count(ScheduleRecoveryCase.id)).filter(
            ScheduleRecoveryCase.school_id == m.school_id,
            ScheduleRecoveryCase.status == "OPEN",
        )
    ) or 0
    return {
        "database": "ok",
        "email_provider": settings.email_provider,
        "payment_provider": settings.payment_provider,
        "razorpay_mode": settings.razorpay_mode,
        "ocr_pdftotext_available": shutil.which("pdftotext") is not None,
        "ocr_tesseract_available": shutil.which("tesseract") is not None,
        "osrm_configured": bool(settings.osrm_base_url),
        "pending_or_failed_doc_jobs": pending_jobs,
        "open_recovery_cases": pending_recovery,
    }


@app.exception_handler(RequestValidationError)
async def validation(request, exc):
    return JSONResponse(
        {
            "detail": "Invalid input",
            "fields": [str(e["loc"][-1]) for e in exc.errors() if e["loc"]],
        },
        422,
    )


@app.exception_handler(IntegrityError)
async def conflict(request, exc):
    return JSONResponse({"detail": "Conflicting update"}, 409)


attempts = deque()


def _extract_request_origin(request: Request) -> str | None:
    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    if origin and origin != "null":
        return origin
    referer = (request.headers.get("referer") or "").strip()
    if referer:
        u = urlsplit(referer)
        if u.scheme in ("http", "https") and u.netloc:
            return f"{u.scheme}://{u.netloc}"
    return None


@app.middleware("http")
async def protect(request: Request, call_next):
    rid = uuid4()
    correlation.set(rid)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        is_public = request.url.path.startswith("/api/v1/public/")
        req_origin = _extract_request_origin(request)
        trusted = set(settings.trusted_origins)
        if is_public:
            # Public unauthenticated endpoints do not rely on session cookies/CSRF,
            # but still reject untrusted browser origins when Origin/Referer is present.
            if req_origin is not None and req_origin not in trusted:
                logger.warning(
                    json.dumps(
                        {
                            "event": "origin.rejected",
                            "scope": "public",
                            "request_id": str(rid),
                            "path": request.url.path,
                            "origin": request.headers.get("origin"),
                            "referer": request.headers.get("referer"),
                            "host": request.headers.get("host"),
                        }
                    )
                )
                return JSONResponse({"detail": "Invalid request origin"}, 403)
        else:
            if req_origin not in trusted or request.headers.get("x-csrf") != "1":
                logger.warning(
                    json.dumps(
                        {
                            "event": "origin.rejected",
                            "scope": "protected",
                            "request_id": str(rid),
                            "path": request.url.path,
                            "origin": request.headers.get("origin"),
                            "has_csrf": request.headers.get("x-csrf") == "1",
                            "host": request.headers.get("host"),
                        }
                    )
                )
                return JSONResponse({"detail": "Invalid request origin"}, 403)
        ip = request.client.host if request.client else "unknown"
        now = monotonic()
        while attempts and attempts[0][0] < now - 60:
            attempts.popleft()
        if sum(host == ip for _, host in attempts) >= 40:
            return JSONResponse(
                {"detail": "Too many requests. Wait a minute and try again."},
                429,
                headers={"Retry-After": "60"},
            )
        attempts.append((now, ip))
    started = monotonic()
    response = await call_next(request)
    duration_ms = round((monotonic() - started) * 1000.0, 2)
    response.headers["X-Request-ID"] = str(rid)
    response.headers["Cache-Control"] = "no-store"
    logger.info(
        json.dumps(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "severity": "INFO" if response.status_code < 500 else "ERROR",
                "request_id": str(rid),
                "service": "firstgear-api",
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            }
        )
    )
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.trusted_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT"],
    allow_headers=["content-type", "x-csrf"],
)
if settings.app_env in ("production", "staging") or settings.trusted_hosts_csv.strip():
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=settings.trusted_hosts,
    )
