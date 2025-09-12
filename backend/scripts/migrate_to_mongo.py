"""
Migración de Postgres (SQLAlchemy) -> MongoDB (pymongo).
Ejecutar desde la raíz del repo con las variables de entorno adecuadas.
"""
import os
import sys
import argparse
import traceback
from datetime import datetime 
import numpy as np

# Ajusta path si ejecutas desde otro working dir
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.src.db import SessionLocal  # SQLAlchemy session factory
from backend.src.models import User as SQUser, Embedding as SQEmbedding, AccessEvent as SQAccessEvent

from pymongo import MongoClient, ASCENDING
from bson.binary import Binary
import uuid

DEFAULT_MONGO = os.environ.get("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB_NAME = os.environ.get("MONGO_DB_NAME", "access_mongo")

def pg_to_mongo():
    client = MongoClient(DEFAULT_MONGO)
    db = client[MONGO_DB_NAME]

    # Collections
    users_col = db["users"]
    embs_col = db["embeddings"]
    events_col = db["access_events"]

    # Crear índices
    users_col.create_index([("employee_id", ASCENDING)], unique=True, background=True)
    embs_col.create_index([("user_id", ASCENDING)], background=True)
    events_col.create_index([("timestamp", ASCENDING)], background=True)

    session = SessionLocal()
    try:
        # --- Users ---
        print("Leyendo usuarios desde Postgres...")
        q = session.query(SQUser).all()
        print(f"Usuarios encontrados: {len(q)}")
        for u in q:
            udoc = {
                "_id": str(u.id),
                "name": u.name,
                "employee_id": u.employee_id,
                "status": u.status,
                "consent_signed": bool(u.consent_signed),
                "created_at": (u.created_at.isoformat() if getattr(u, "created_at", None) else None),
                "updated_at": (u.updated_at.isoformat() if getattr(u, "updated_at", None) else None),
                "age": int(u.age) if u.age is not None else None,
            }
            # Upsert by _id or employee_id
            users_col.replace_one({"_id": udoc["_id"]}, udoc, upsert=True)

        # --- Embeddings ---
        print("Leyendo embeddings desde Postgres...")
        all_embs = session.query(SQEmbedding).all()
        print(f"Embeddings encontrados: {len(all_embs)}")
        for e in all_embs:
            try:
                vec_bytes = e.vector  # bytes
                # Convert bytes -> float32 list
                arr = np.frombuffer(vec_bytes, dtype=np.float32)
                vec_list = arr.tolist()
            except Exception:
                print("Warning: fallo convirtiendo embedding id", e.id)
                vec_list = None

            edoc = {
                "_id": str(e.id),
                "user_id": str(e.user_id),
                "vector": vec_list,
                "vector_bytes": Binary(e.vector) if e.vector is not None else None,
                "dim": float(e.dim) if getattr(e, "dim", None) is not None else None,
                "version": float(e.version) if getattr(e, "version", None) is not None else None,
                "created_at": (e.created_at.isoformat() if getattr(e, "created_at", None) else None)
            }
            embs_col.replace_one({"_id": edoc["_id"]}, edoc, upsert=True)

        # --- Access Events ---
        print("Leyendo access_events desde Postgres...")
        events = session.query(SQAccessEvent).all()
        print(f"Eventos encontrados: {len(events)}")
        for ev in events:
            evdoc = {
                "_id": str(ev.id),
                "user_id": str(ev.user_id) if ev.user_id else None,
                "timestamp": (ev.timestamp.isoformat() if getattr(ev, "timestamp", None) else None),
                "result": ev.result,
                "score": float(ev.score) if ev.score is not None else None,
                "device_id": ev.device_id
            }
            events_col.replace_one({"_id": evdoc["_id"]}, evdoc, upsert=True)

        print("Migración completada.")
    except Exception as exc:
        print("Error durante migración:", exc)
        traceback.print_exc()
    finally:
        session.close()
        client.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Migrate Postgres to MongoDB")
    parser.add_argument("--mongo", default=DEFAULT_MONGO, help="MongoDB URI")
    args = parser.parse_args()
    DEFAULT_MONGO = args.mongo
    pg_to_mongo()
