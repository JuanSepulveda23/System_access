import os, time, logging
from dotenv import load_dotenv
load_dotenv()
from fastapi import FastAPI
from .routes import users, enroll, events, gallery, verify
from fastapi.middleware.cors import CORSMiddleware
# Cambiado a import relativo para que funcione al ejecutar `uvicorn src.app:app` desde /backend
from .routes.admin_users import router as admin_router

logger = logging.getLogger(__name__)

app = FastAPI(title="Access Control Backend (Beta)")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(users.router)
app.include_router(enroll.router)
app.include_router(events.router)
app.include_router(gallery.router)
app.include_router(verify.router)
app.include_router(admin_router)

@app.on_event("startup")
def startup_create_tables():
    """
    Startup guard for DB initialization.
    - Default mode is Mongo-only (DB_TYPE defaults to 'mongo').
    - If DB_TYPE is 'postgres' but SQL files were removed, we log a warning.
    """
    db_type = os.getenv("DB_TYPE", "mongo").lower()
    logger.info("Starting app with DB_TYPE=%s", db_type)
    if db_type in ("mongo", "mongodb", "none"):
        logger.info("Mongo-only mode: skipping SQLAlchemy startup tasks")
        return
    # If someone explicitly set DB_TYPE=postgres, warn that SQL support
    # is not enabled in this branch; keep startup non-fatal to avoid blocking
    # development deployments. If you need strict fail-fast behavior, set
    # DB_FAIL_FAST=1 and restore SQL files.
    if os.getenv("DB_FAIL_FAST", "") == "1":
        logger.error("DB_TYPE=postgres requested but SQLAlchemy support is not configured. Exiting due to DB_FAIL_FAST=1.")
        raise RuntimeError("SQLAlchemy not configured in this build")
    logger.warning("DB_TYPE=%s requested but SQLAlchemy create_all is disabled. Continuing in Mongo-only mode.", db_type)
    return


@app.get("/health")
def health():
    return {"ok": True}