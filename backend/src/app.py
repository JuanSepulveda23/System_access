import os, time, logging
from dotenv import load_dotenv
from sympy import false
load_dotenv()
from fastapi import FastAPI, APIRouter, Request, UploadFile, File, Form
from fastapi.responses import JSONResponse
from routes import users, enroll, events, gallery, verify
from routes.users import router as users_router
from fastapi.middleware.cors import CORSMiddleware
# Cambiado a import relativo para que funcione al ejecutar `uvicorn src.app:app` desde /backend
from routes.admin_users import router as admin_router

logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger("users") 
logger.setLevel(logging.DEBUG)

app = FastAPI(title="Access Control Backend (Beta)")

app.include_router(users.router, prefix="/api")

router = APIRouter()

origins = [
    "http://localhost:4200",
]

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

@app.get("/health")
def health_check():
    return {"ok": True}

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.exception(f"Unhandled exception: {str(exc)}")  # <-- Logs full stack trace
    return JSONResponse({"ok": false, "error": "internal_server_error", "detail": str(exc)}, status_code=500)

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

@app.get("/log")
async def log_example():
    logger.info("Este es un mensaje de log de nivel INFO")
    logger.warning("Este es un mensaje de log de nivel WARNING")
    logger.error("Este es un mensaje de log de nivel ERROR")
    logger.debug("Este es un mensaje de log de nivel DEBUG")
    
    return {"message": "Los logs han sido impresos en la consola."}
