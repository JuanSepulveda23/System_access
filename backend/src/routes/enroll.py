from fastapi import APIRouter, HTTPException
from typing import Any
import numpy as np
from ..services.mongo import get_db
from ..schemas import EnrollEmbeddingIn
from ..utils.base64u import b64u_decode
import __main__

router = APIRouter(prefix="/enroll", tags=["enroll"])

@router.post("")
def enroll_embedding(payload: EnrollEmbeddingIn):
    db = get_db()
    
    user = db["users"].find_one({"_id": payload.user_id})
    if not user:
        raise HTTPException(status_code=404, detail="user not found")
    if not user.get("consent_signed") or user.get("status") != "active":
        raise HTTPException(status_code=400, detail="user not active or no consent")

    vec_bytes = b64u_decode(payload.embedding_b64u)
    n = len(vec_bytes) // 4
    if n != payload.dim:
        raise HTTPException(status_code=400, detail=f"embedding dim mismatch: got {n} expected {payload.dim}")

    emb_doc = {
        "_id": str(__import__("uuid").uuid4()),
        "user_id": payload.user_id,
        "vector_bytes": vec_bytes,
        "vector": np.frombuffer(vec_bytes, dtype=np.float32).tolist(),
        "dim": float(payload.dim),
        "version": float(payload.version),
        "created_at": __import__("datetime").datetime.utcnow().isoformat()
    }
    db["embeddings"].insert_one(emb_doc)
    return {"ok": True, "user_id": payload.user_id, "dim": payload.dim, "version": payload.version}