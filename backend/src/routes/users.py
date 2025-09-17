from fastapi import APIRouter, HTTPException, Form, File, UploadFile, Request
from fastapi.responses import JSONResponse
from uuid import uuid4
from typing import Optional, List
from .verify import liveness_antispoof, face_app
from ..services.mongo import get_db
from ..utils.base64u import b64u_decode
import cv2
import numpy as np
import os
import base64
import traceback
import logging

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

def _vec_from_emb_doc(e):
    # supports "vector" (list) or "vector_bytes" (Binary)
    if not e:
        return None
    if "vector" in e and e["vector"] is not None:
        arr = np.asarray(e["vector"], dtype=np.float32)
        return arr
    vb = e.get("vector_bytes")
    if vb:
        try:
            arr = np.frombuffer(vb, dtype=np.float32)
            return arr
        except Exception:
            return None
    return None

router = APIRouter(prefix="/users", tags=["users"])

def _normalize(v: np.ndarray) -> np.ndarray:
    v = v.astype(np.float32)
    return v / (np.linalg.norm(v) + 1e-9)

@router.post("/register")
async def register_user(request: Request):
    try:
        form = await request.form()
        name = (form.get("name") or "").strip()
        age_raw = form.get("age")
        try:
            age = int(age_raw) if age_raw is not None else None
        except Exception:
            return JSONResponse({"ok": False, "error": "bad_age"}, status_code=400)
        if not name or age is None:
            return JSONResponse({"ok": False, "error": "name_and_age_required"}, status_code=400)

        # recolectar imágenes del form (photo0..photoN)
        imgs = []
        for v in form.values():
            if hasattr(v, "filename") and v.filename:
                contents = await v.read()
                img = cv2.imdecode(np.frombuffer(contents, np.uint8), cv2.IMREAD_COLOR)
                if img is not None:
                    imgs.append(img)

        if not imgs:
            return JSONResponse({"ok": False, "error": "no_photos"}, status_code=400)

        # Config: permitir fallback cuando no hay parpadeo (por defecto no)
        ALLOW_REGISTER_NO_BLINK = os.getenv("ALLOW_REGISTER_NO_BLINK", "0") == "1"
        # Umbral PAD específico para registro/fallback (más estricto por seguridad)
        PAD_REGISTER_THRESHOLD = float(os.getenv("PAD_REGISTER_THRESHOLD", str(os.getenv('PAD_THRESHOLD', '0.35'))))
        # Si quieres mayor strictness por defecto, puedes poner PAD_REGISTER_THRESHOLD=0.6
        try:
            PAD_REGISTER_THRESHOLD = float(os.getenv("PAD_REGISTER_THRESHOLD", str(0.6)))
        except Exception:
            PAD_REGISTER_THRESHOLD = 0.6

        # Liveness / antispoof -> obtiene embedding probe (normalizado) o retorna spoof reason
        ok_liv, reason, probe_vec = liveness_antispoof(imgs)
        logger.info("register: liveness result ok=%s reason=%s probe_vec_present=%s", ok_liv, reason, probe_vec is not None)

        # Si liveness falla o no devuelve embedding, manejamos fallback/rechazo
        if not ok_liv or probe_vec is None:
            # Si la razón es no_blink, podemos intentar fallback (dependiendo de ALLOW_REGISTER_NO_BLINK)
            if reason == "no_blink":
                if not ALLOW_REGISTER_NO_BLINK:
                    logger.info("register: no_blink and ALLOW_REGISTER_NO_BLINK disabled -> rejecting")
                    return JSONResponse({"ok": False, "error": f"spoof:{reason}"}, status_code=400)

                # Fallback: extraer embedding de un frame y validar PAD estrictamente sobre el crop
                logger.info("register: reason is no_blink — attempting fallback embedding extraction (ALLOWED)")
                try:
                    faces = face_app.get(imgs[0])
                    logger.info("register fallback: face_app.get returned %d faces", len(faces) if faces is not None else 0)
                    if not faces:
                        logger.warning("register fallback: no faces detected on first frame")
                        return JSONResponse({"ok": False, "error": f"spoof:{reason}"}, status_code=400)
                    faces.sort(key=lambda x: (x.bbox[2]-x.bbox[0])*(x.bbox[3]-x.bbox[1]), reverse=True)
                    last = faces[0]
                    # obtener crop seguro usando crop_face (importado desde verify)
                    from .verify import crop_face, predict_pad
                    crop = crop_face(imgs[0], last.bbox)
                    if crop is None:
                        logger.warning("register fallback: unable to build crop for PAD -> rejecting")
                        return JSONResponse({"ok": False, "error": "spoof:bad_crop"}, status_code=400)

                    pad_res = predict_pad(crop)
                    pad_score = float(pad_res.get("score", 0.0))
                    logger.info("register fallback: pad_res=%s pad_score=%.3f required=%.3f", pad_res, pad_score, PAD_REGISTER_THRESHOLD)
                    if pad_score < PAD_REGISTER_THRESHOLD:
                        logger.info("register fallback: PAD too low -> rejecting (score=%.3f < %.3f)", pad_score, PAD_REGISTER_THRESHOLD)
                        return JSONResponse({"ok": False, "error": "spoof:pad_low_fallback", "pad_score": pad_score}, status_code=400)

                    # Si PAD aceptó el crop, extraemos embedding y seguimos
                    vec = last.normed_embedding.astype(np.float32)
                    norm = np.linalg.norm(vec)
                    logger.info("register fallback: embedding norm=%.6f", float(norm))
                    if norm < 1e-6:
                        logger.warning("register fallback: extracted embedding has near-zero norm")
                        return JSONResponse({"ok": False, "error": f"spoof:{reason}"}, status_code=400)
                    probe_vec = vec / (norm + 1e-9)
                    logger.info("register fallback: embedding extraction succeeded and PAD passed, continuing registration")
                except Exception as ex_fallback:
                    logger.exception("register fallback: embedding extraction exception")
                    return JSONResponse({"ok": False, "error": "fallback_failed"}, status_code=500)
            else:
                # Para otros motivos, devolvemos rechazo (mantener estrictos)
                logger.info("register: liveness failed with reason=%s (not no_blink) -> rejecting", reason)
                return JSONResponse({"ok": False, "error": f"spoof:{reason}"}, status_code=400)

        # Normalizar probe (ya sea de liveness o de fallback)
        probe = _normalize(probe_vec.astype(np.float32))

        threshold = float(os.getenv("VERIFY_THRESHOLD", 0.35))

        db = get_db()

        # Buscar mejor coincidencia en la DB
        best_score = -1.0
        best_user = None

        for emb_doc in db["embeddings"].find({}):
            user_id = emb_doc.get("user_id")
            if not user_id:
                continue
            user_doc = db["users"].find_one({"_id": user_id})
            if not user_doc or not user_doc.get("status") == "active" or not user_doc.get("consent_signed"):
                continue
            ref = _vec_from_emb_doc(emb_doc)
            if ref is None:
                continue
            ref = _normalize(ref)
            s = float(np.dot(probe, ref))
            if s > best_score:
                best_score = s
                best_user = user_doc

        if best_score >= threshold and best_user is not None:
            return JSONResponse({
                "ok": False,
                "error": "already_exists",
                "message": "El rostro ya está registrado",
                "name": best_user.get("name"),
                "age": best_user.get("age"),
                "user_id": best_user.get("_id"),
                "score": float(best_score),
                "threshold": threshold
            }, status_code=409)

        # No existe: crear usuario y guardar embedding
        user_id = f"EMP-{uuid4().hex[:8].upper()}"
        # ensure unique employee_id
        while db["users"].find_one({"employee_id": user_id}) is not None:
            user_id = f"EMP-{uuid4().hex[:8].upper()}"

        now = __import__("datetime").datetime.utcnow().isoformat()
        user_doc = {
            "_id": user_id,
            "name": name,
            "employee_id": user_id,
            "age": int(age) if age is not None else None,
            "consent_signed": True,
            "status": "active",
            "created_at": now,
            "updated_at": now
        }
        db["users"].insert_one(user_doc)

        vec_bytes = probe.tobytes()
        emb_doc = {
            "_id": str(uuid4()),
            "user_id": user_id,
            "vector_bytes": vec_bytes,
            "vector": probe.tolist(),
            "dim": float(len(probe)),
            "version": 1.0,
            "created_at": now
        }
        db["embeddings"].insert_one(emb_doc)

        return JSONResponse({"ok": True, "name": name, "age": age, "user_id": user_id})

    except Exception as e:
        logger.exception("register_user failed")
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)


@router.post("/identify")
async def identify_user(request: Request):
    try:
        form = await request.form()
        imgs = []
        for v in form.values():
            if hasattr(v, "filename") and v.filename:
                contents = await v.read()
                img = cv2.imdecode(np.frombuffer(contents, np.uint8), cv2.IMREAD_COLOR)
                if img is None:
                    return JSONResponse({"ok": False, "error": "invalid_image"}, status_code=400)
                imgs.append(img)

        if not imgs:
            return JSONResponse({"ok": False, "error": "no_photos"}, status_code=400)

        ok_liv, reason, probe_vec = liveness_antispoof(imgs)
        probe = None
        db = get_db()
        if ok_liv and probe_vec is not None:
            probe = _normalize(probe_vec.astype(np.float32))
        else:
            # fallback: try single-frame embedding extraction
            try:
                faces = face_app.get(imgs[0])
                if not faces:
                    return JSONResponse({"ok": False, "error": f"spoof:{reason}"}, status_code=400)
                faces.sort(key=lambda x: (x.bbox[2]-x.bbox[0])*(x.bbox[3]-x.bbox[1]), reverse=True)
                last = faces[0]
                vec = last.normed_embedding.astype(np.float32)
                probe = _normalize(vec)
            except Exception:
                logger.exception("fallback embedding extraction failed")
                tb = traceback.format_exc()
                return JSONResponse({"ok": False, "error": "fallback_failed", "trace": tb}, status_code=500)

        threshold = float(os.getenv("VERIFY_THRESHOLD", 0.35))

        best_score = -1.0
        best_user = None

        for emb_doc in db["embeddings"].find({}):
            user_id = emb_doc.get("user_id")
            if not user_id:
                continue
            user_doc = db["users"].find_one({"_id": user_id})
            if not user_doc or not user_doc.get("status") == "active" or not user_doc.get("consent_signed"):
                continue
            ref = _vec_from_emb_doc(emb_doc)
            if ref is None:
                continue
            ref = _normalize(ref)
            s = float(np.dot(probe, ref))
            if s > best_score:
                best_score = s
                best_user = user_doc

        if best_score < 0:
            best_score = 0.0

        matched = bool(best_score >= threshold)
        resp = {
            "ok": True,
            "match": matched,
            "score": float(best_score),
            "threshold": threshold,
            "name": (best_user.get("name") if matched and best_user else None),
            "age": (best_user.get("age") if matched and best_user else None),
            "user_id": (best_user.get("_id") if matched and best_user else None)
        }
        return JSONResponse(resp)

    except Exception as e:
        logger.exception("identify_user failed")
        tb = traceback.format_exc()
        return JSONResponse({"ok": False, "error": str(e), "trace": tb}, status_code=500)


@router.get("/")
def list_users():
    db = get_db()
    docs = list(db["users"].find().limit(200))
    # return raw docs; caller (frontend) expects JSON-friendly types
    return docs

@router.get("/by-employee/{employee_id}")
def get_by_employee(employee_id: str):
    db = get_db()
    u = db["users"].find_one({"employee_id": employee_id})
    if not u:
        raise HTTPException(status_code=404, detail="user not found")
    return u

@router.patch("/{user_id}")
def update_user(user_id: str, payload: dict):
    db = get_db()
    u = db["users"].find_one({"_id": user_id})
    if not u:
        raise HTTPException(status_code=404, detail="user not found")
    update = {}
    if "name" in payload:
        update["name"] = payload["name"].strip()
    if "employee_id" in payload:
        # check uniqueness
        if db["users"].find_one({"employee_id": payload["employee_id"], "_id": {"$ne": user_id}}):
            raise HTTPException(status_code=409, detail="employee_id already exists")
        update["employee_id"] = payload["employee_id"].strip()
    if "age" in payload:
        try:
            update["age"] = int(payload["age"])
        except Exception:
            raise HTTPException(status_code=400, detail="age must be integer")
    if update:
        update["updated_at"] = __import__("datetime").datetime.utcnow().isoformat()
        db["users"].update_one({"_id": user_id}, {"$set": update})
    return db["users"].find_one({"_id": user_id})

@router.delete("/{user_id}")
def delete_user(user_id: str):
    db = get_db()
    res = db["users"].delete_one({"_id": user_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=404, detail="user not found")
    db["embeddings"].delete_many({"user_id": user_id})
    return {"deleted": True}

