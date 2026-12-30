
import logging
from time import perf_counter
from fastapi.middleware.gzip import GZipMiddleware

from fastapi import FastAPI, HTTPException

from backend.database import get_connection
from backend.routers import (
    auth,
    master_data,
    coverage,
    master_management
)
logger = logging.getLogger(__name__)


# =====================================
# APPLICATION
# =====================================

app = FastAPI(
    title="ADM Coverage Portal API",
    description="Backend API for Open Demand Management",
    version="1.0.0"
)


# =====================================
# REGISTER ROUTERS
# =====================================

# Compress large JSON/HTML payloads; avoid unnecessary high compression CPU.
app.add_middleware(GZipMiddleware, minimum_size=2048, compresslevel=3)

@app.middleware("http")
async def measure_request(request, call_next):
    start = perf_counter()
    response = await call_next(request)
    elapsed = (perf_counter() - start) * 1000
    response.headers["Server-Timing"] = f"app;dur={elapsed:.0f}"
    if request.url.path.startswith("/api/"):
        logging.getLogger("uvicorn.error").info(
            "%s %s %s %.0f ms", request.method, request.url.path,
            response.status_code, elapsed
        )
        response.headers["Cache-Control"] = "no-store"
    return response


app.include_router(auth.router)
app.include_router(master_data.router)
app.include_router(coverage.router)
app.include_router(master_management.router)

# =====================================
# ROOT
# =====================================

@app.get("/", tags=["System"])
def root():

    return {
        "application": "ADM Coverage Portal",
        "version": "1.0.0",
        "status": "running"
    }


# =====================================
# HEALTH CHECK
# =====================================

@app.get("/api/health", tags=["System"])
def health_check():

    return {
        "status": "healthy",
        "backend": "FastAPI"
    }


# =====================================
# DATABASE HEALTH CHECK
# =====================================

@app.get(
    "/api/health/database",
    tags=["System"]
)
def database_health_check():

    conn = None

    try:

        conn = get_connection()

        cursor = conn.cursor()

        cursor.execute("SELECT 1")

        cursor.fetchone()

        return {
            "status": "healthy",
            "database": "connected"
        }

    except Exception:

        logger.exception(
            "Database health check failed"
        )

        raise HTTPException(
            status_code=503,
            detail="Database connection unavailable"
        )

    finally:

        if conn is not None:

            conn.close()


from pathlib import Path
from fastapi.responses import FileResponse

@app.get("/portal", include_in_schema=False)
def portal():
    return FileResponse(
        Path(__file__).resolve().parent.parent
        / "frontend"
        / "ADM_Coverage_Portal_V17.html"
    )
