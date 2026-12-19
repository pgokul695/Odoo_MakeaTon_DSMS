from fastapi import FastAPI

from app.config import settings
from app.modules import echallan, sarathi, simulation, vahan

app = FastAPI(
    title=settings.app_name,
    description=(
        "Unified synthetic MoRTH demonstration service (VAHAN, SARATHI, eChallan). "
        "Unofficial local simulation contract only; does not connect to live government APIs."
    ),
)

# Unified versioned routes
for router in (vahan.router, sarathi.router, echallan.router, simulation.router):
    app.include_router(router, prefix="/api/v1")

# Backwards-compatible Phase 0 probe route
app.include_router(vahan.router)


@app.get("/health")
def health():
    return {"status": "ok"}
