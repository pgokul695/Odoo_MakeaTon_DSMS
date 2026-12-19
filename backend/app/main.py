from collections import deque
from time import monotonic
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.security import correlation
from app.modules import (
    auth,
    availability,
    compensation,
    courses,
    crm,
    documents,
    enrollments,
    extensions,
    finance,
    fleet,
    garage,
    learning,
    licences,
    notifications,
    recovery,
    referrals,
    routing,
    scheduling,
    scheduling_prep,
    schools,
    search,
    transport,
    workspace,
)

app = FastAPI(title=settings.app_name)
for router in [
    auth.router,
    schools.router,
    workspace.router,
    search.router,
    notifications.router,
    extensions.router,
    referrals.router,
    crm.router,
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
    finance.router,
    compensation.router,
    learning.router,
    licences.router,
]:
    app.include_router(router, prefix="/api/v1")


@app.get("/health")
def health(response: Response):
    if settings.app_env == "development" and settings.email_provider == "development":
        response.headers["X-Local-Outbox"] = "enabled"
    return {"status": "ok"}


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


@app.middleware("http")
async def protect(request: Request, call_next):
    rid = uuid4()
    correlation.set(rid)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        if (
            request.headers.get("origin") != settings.frontend_url
            or request.headers.get("x-csrf") != "1"
        ):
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
    response = await call_next(request)
    response.headers["X-Request-ID"] = str(rid)
    response.headers["Cache-Control"] = "no-store"
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT"],
    allow_headers=["content-type", "x-csrf"],
)
