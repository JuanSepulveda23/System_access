import os, io, numpy as np
from datetime import datetime
from fastapi import HTTPException
from ..utils.base64u import b64u_encode
from .signing import sign_bytes, get_public_key_b64u
from ..services.mongo import get_db

SIGNING_DIR = os.getenv("SIGNING_DIR", "./signing")
BUNDLE_NAME = os.getenv("BUNDLE_NAME", "gallery_bundle.npz")

def _vec_from_emb_doc(e):
    if "vector" in e and e["vector"] is not None:
        return np.asarray(e["vector"], dtype=np.float32)
    vb = e.get("vector_bytes")
    if vb:
        try:
            return np.frombuffer(vb, dtype=np.float32)
        except Exception:
            return None
    return None

def build_gallery_bundle(db=None):
    if db is None:
        db = get_db()

    q = db["embeddings"].find({})
    user_ids, vectors = [], []
    for e in q:
        vec = _vec_from_emb_doc(e)
        if vec is None:
            continue
        uid = e.get("user_id")
        # ensure user is active and consented
        user = db["users"].find_one({"_id": uid})
        if not user or not user.get("status") == "active" or not user.get("consent_signed"):
            continue
        user_ids.append(str(uid))
        vectors.append(vec)

    if len(vectors) == 0:
        arr = np.zeros((0, 0), dtype=np.float32)
        dim = 0
    else:
        arr = np.vstack(vectors).astype(np.float32)
        dim = arr.shape[1]

    bio = io.BytesIO()
    np.savez_compressed(bio, embeddings=arr, user_ids=np.array(user_ids))
    bundle_bytes = bio.getvalue()

    signature = sign_bytes(bundle_bytes)
    public_key_b64u = get_public_key_b64u()

    meta = {
        "bundle_name": BUNDLE_NAME,
        "created_at": datetime.utcnow().isoformat() + "Z",
        "signature_b64u": b64u_encode(signature),
        "public_key_b64u": public_key_b64u,
        "count_embeddings": int(arr.shape[0]),
        "dim": int(dim),
        "version": 1.0,
    }
    return bundle_bytes, meta