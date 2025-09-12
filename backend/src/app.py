import os, time
from dotenv import load_dotenv
load_dotenv()
from fastapi import FastAPI
from sqlalchemy.exc import OperationalError
from .routes import users, enroll, events, gallery, verify
from .db import engine, Base
from fastapi.middleware.cors import CORSMiddleware
# Cambiado a import relativo para que funcione al ejecutar `uvicorn src.app:app` desde /backend
from .routes.admin_users import router as admin_router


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
    # Reintentos por si Postgres aún está levantando (si sigues usando SQLAlchemy)
    retries = 10
    delay = 1.5
    for i in range(retries):
        try:
            Base.metadata.create_all(bind=engine)
            break
        except OperationalError as e:
            if i == retries - 1:
                raise
            time.sleep(delay)


@app.get("/health")
def health():
    return {"ok": True}