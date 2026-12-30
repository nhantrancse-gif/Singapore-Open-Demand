
import logging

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
