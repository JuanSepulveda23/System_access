from bson import Binary
from . import users
from pydantic import BaseModel
import logging
from datetime import datetime
from fastapi import FastAPI, APIRouter, HTTPException, Form, File, UploadFile, Request, Body
from fastapi.responses import JSONResponse
from uuid import uuid4
from typing import Optional, List
from requests import request
from .verify import liveness_antispoof, face_app, crop_face, predict_pad
from services.mongo import get_db
from utils.base64u import b64u_decode
import cv2
import numpy as np
import os
import base64
import traceback
import logging
import requests

app = FastAPI()
router = APIRouter()


logger = logging.getLogger("users")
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

def _normalize(v: np.ndarray) -> np.ndarray:
    v = v.astype(np.float32)
    return v / (np.linalg.norm(v) + 1e-9)

@router.post("/register")
async def register_user(request: Request):  # Add request: Request here
    try:
        logger.info("Solicitud recibida para /register")
        form = await request.form()  # Now this works
        
        name = form.get("name", "").strip()
        age_str = form.get("age", "")

        logger.info(f"Form Data: {form}")

        if not name:
            logger.warning("El nombre no fue proporcionado o está vacío.")
            raise HTTPException(status_code=400, detail="missing name")

        try:
            age = int(age_str) if age_str else None
        except ValueError:
            logger.error(f"Invalid age value: {age_str}")
            raise HTTPException(status_code=400, detail="Invalid age format")

        photos = form.getlist("photos")
        MIN_FRAMES = 20  # Mínimo de fotos requeridas
        logger.info(f"Fotos recibidas: {len(photos)}") 

        if len(photos) < MIN_FRAMES:
            logger.warning(f"Too few frames provided: {len(photos)} frames received, {MIN_FRAMES} required.")
            raise HTTPException(status_code=400, detail="Too few frames")
        
        if not photos or len(photos) == 0:
            logger.warning("No se proporcionaron fotos para el registro.")
            raise HTTPException(status_code=400, detail="Photos are required")
        
        imgs = []
        for photo in photos:
            contents = await photo.read()  # Reading file as binary data
            logger.info(f"Contenido de la foto: {contents[:20]}...")  # Solo loguea los primeros 20 bytes
            np_img = np.frombuffer(contents, dtype=np.uint8)
            img = cv2.imdecode(np_img, cv2.IMREAD_COLOR)
            
            if img is None:
                logger.error(f"Invalid image format for photo: {photo.filename}")
                raise HTTPException(status_code=400, detail="Invalid image format")
            imgs.append(img)
        
        while len(imgs) < MIN_FRAMES:
            imgs.append(imgs[-1])  # Repeat last frame if not enough
        
        logger.info(f"Datos recibidos: name={name}, age={age}, fotos={len(photos)}")
    
    except Exception as e:
        logger.exception(f"Error during registration: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal Server Error")
    
    try:
        # Config: permitir fallback cuando no hay parpadeo (por defecto no)
        ALLOW_REGISTER_NO_BLINK = os.getenv("ALLOW_REGISTER_NO_BLINK", "0") == "1"
        # Umbral PAD específico para registro/fallback (más estricto por seguridad)
        PAD_REGISTER_THRESHOLD = float(os.getenv("PAD_REGISTER_THRESHOLD", str(os.getenv('PAD_THRESHOLD', '0.35'))))
        # Si quieres mayor strictness por defecto, puedes poner PAD_REGISTER_THRESHOLD=0.6
        try:
            PAD_REGISTER_THRESHOLD = float(os.getenv("PAD_REGISTER_THRESHOLD", str(0.6)))
        except Exception:
            PAD_REGISTER_THRESHOLD = 0.6
        
        logger.info("Procesando validación de spoofing con PAD.")  # <-- Log: Validando con PAD
        
        ok_liv, reason, probe_vec, planar_alert = liveness_antispoof(imgs)
        logger.info(f"Liveness result: ok={ok_liv}, reason={reason}")
        
        if planar_alert:
            logger.warning("Registro detectó posible imagen plana (spoof). Intentando override con PAD en crop central...")
            try:
                # intentamos obtener un crop del primer frame y evaluar PAD
                faces = face_app.get(imgs[0])
                if faces:
                    faces.sort(key=lambda x: (x.bbox[2]-x.bbox[0])*(x.bbox[3]-x.bbox[1]), reverse=True)
                    largest = faces[0]
                    crop = crop_face(imgs[0], largest.bbox)
                    if crop is not None:
                        pad_res = predict_pad(crop)
                        pad_score = float(pad_res.get("score", 0.0))
                        logger.info("planar_override: PAD result=%s score=%.4f threshold=%s", pad_res, pad_score, PAD_REGISTER_THRESHOLD)
                        # Si PAD considera vivo, procedemos (anulamos planar_alert)
                        if pad_score >= PAD_REGISTER_THRESHOLD:
                            logger.info("planar_override: pad accepted the crop (%.4f >= %.4f), continuing registration", pad_score, PAD_REGISTER_THRESHOLD)
                            planar_alert = False
                        else:
                            logger.info("planar_override: pad rejected (%.4f < %.4f) -> rejecting", pad_score, PAD_REGISTER_THRESHOLD)
                            return JSONResponse({
                                "ok": False,
                                "user_id": None,
                                "error": "planar_alert",
                                "message": "Riesgo de imagen plana detectado, por favor use un rostro vivo",
                                "planar_alert": True,
                                "pad_score": pad_score
                            }, status_code=400)
                    else:
                        logger.info("planar_override: no se pudo construir crop desde bbox -> rejecting")
                        return JSONResponse({
                            "ok": False,
                            "user_id": None,
                            "error": "planar_alert",
                            "message": "Riesgo de imagen plana detectado, por favor use un rostro vivo",
                            "planar_alert": True
                        }, status_code=400)
                else:
                    logger.info("planar_override: no faces detected on first frame -> rejecting")
                    return JSONResponse({
                        "ok": False,
                        "user_id": None,
                        "error": "planar_alert",
                        "message": "Riesgo de imagen plana detectado, por favor use un rostro vivo",
                        "planar_alert": True
                    }, status_code=400)
            except Exception as e:
                # Capture stack for debugging
                import traceback as _tb
                tb = _tb.format_exc()
                logger.exception("planar_override: exception while trying PAD override: %s", e)

                # Si quieres permitir temporalmente continuar cuando la validación falla,
                # activa la variable de entorno ALLOW_PLANAR_OVERRIDE_ON_ERROR=1 (solo dev/test).
                if os.getenv("ALLOW_PLANAR_OVERRIDE_ON_ERROR", "0") == "1":
                    logger.warning("ALLOW_PLANAR_OVERRIDE_ON_ERROR=1 -> Ignorando error de planar_override y continuando registro.")
                    planar_alert = False
                else:
                    # Devuelve trazas para que puedas depurar desde frontend/devtools
                    return JSONResponse({
                        "ok": False,
                        "user_id": None,
                        "error": "pad_error",
                        "message": "Riesgo de imagen plana detectado (error de validación)",
                        "planar_alert": True,
                        "trace": tb
                    }, status_code=500)
        
        # Si liveness falla o no devuelve embedding, manejamos fallback/rechazo
        if not ok_liv or probe_vec is None:
            # Si la razón es no_blink, podemos intentar fallback (dependiendo de ALLOW_REGISTER_NO_BLINK)
            if reason == "no_blink":
                if not ALLOW_REGISTER_NO_BLINK:
                    logger.info("register: no_blink and ALLOW_REGISTER_NO_BLINK disabled -> rejecting")
                    return JSONResponse({"ok": False, "error": f"spoof:{reason}"}, status_code=400)
                logger.info("Intentando extracción de embedding sin parpadeo.")  # <-- Log: Intentando fallback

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
                    logger.info(f"Resultado del PAD: {pad_res}, score={pad_score}, umbral={PAD_REGISTER_THRESHOLD}")  # <-- Log: Resultado del PAD
                    
                    if pad_score < PAD_REGISTER_THRESHOLD:
                        logger.info(f"El score de PAD es bajo ({pad_score} < {PAD_REGISTER_THRESHOLD}). Rechazando.")  # <-- Log: Score PAD bajo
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
                logger.info(f"Fallo la validación de liveness con razón: {reason}. Rechazando.")  # <-- Log: Razón de rechazo
                return JSONResponse({"ok": False, "error": f"spoof:{reason}"}, status_code=400)

        # Normalizar probe (ya sea de liveness o de fallback)
        probe = _normalize(probe_vec.astype(np.float32))
        logger.info(f"Normalización del probe exitosa con tamaño de vector {len(probe)}.")
        
        threshold = float(os.getenv("VERIFY_THRESHOLD", 0.35))

        try:
            db = get_db()
            logger.info("Conexion a la base de datos establecida.")  # <-- Log: Conexión a DB establecida

            # Buscar mejor coincidencia en la DB
            best_score = -1.0
            best_user = None
        except Exception as e:
            logger.exception("Error al conectar con la base de datos")
            return HTTPException(status_code=500, detail="db_connection_failed")

        logger.info("Buscando coincidencia en la base de datos.")  # <-- Log: Buscando coincidencia en DB
    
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
            logger.info(f"Rostro ya registrado con score={best_score}")  # <-- Log: Rostro ya registrado
            return JSONResponse(
            {
                "ok": True,
                "message": f"Rostro ya registrado, usted es {best_user.get('name')} y tiene {best_user.get('age')} años",
                "name": best_user.get("name"),
                "age": best_user.get("age"),
                "user_id": best_user.get("_id"),
                "score": float(best_score),
                "threshold": threshold,
                "alredy_registered": True

            }, status_code=200)

        # No existe: crear usuario y guardar embedding
        user_id = f"EMP-{uuid4().hex[:8].upper()}"
        # ensure unique employee_id
        while db["users"].find_one({"employee_id": user_id}) is not None:
            user_id = f"EMP-{uuid4().hex[:8].upper()}"

        now = __import__("datetime").datetime.utcnow().isoformat()
        user_id = str(uuid4())  # Use str for simplicity, or Binary as before
        doc = {
            "_id": user_id,
            "name": name,
            "age": age,
            "employee_id": str(uuid4()),  # str for now
            "status": "active",
            "consent_signed": True,
            "created_at": datetime.utcnow().isoformat(),
            "updated_at": datetime.utcnow().isoformat()
        }
        db["users"].insert_one(doc)
        logger.info(f"User registered: {user_id}")
        

        vec_bytes = probe.tobytes()
        emb_doc = {
            "_id": str(uuid4()),
            "user_id": user_id,
            "vector_bytes": probe.tobytes(),
            "vector": probe.tolist(),
            "dim": len(probe),
            "version": 1.0,
            "created_at": datetime.utcnow().isoformat(),
        }
        db["embeddings"].insert_one(emb_doc)


        return {
                    "ok": True,
                    "message": "User registered successfully",
                    "user_id": user_id,
                    "name": name,
                    "age": age
                }
    
    except Exception as e:
        logger.exception("register_user failed")
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)

@router.post("/auto")
async def auto_user(request: Request):
    try:

        # Detectar Content-Type
        if request.headers.get("content-type", "").startswith("application/json"):
            # Si es JSON
            data = await request.json()
            name = (data.get("name") or "").strip()
            age = data.get("age")
        else:
            # Si es form-data (curl -F)
            form = await request.form()
            name = (form.get("name") or "").strip()
            age = form.get("age")

        if not name or age is None:
            return JSONResponse({"ok": False, "error": "missing_fields"}, status_code=400)

        # Convertir age a int
        try:
            age = int(age)
        except Exception:
            return JSONResponse({"ok": False, "error": "invalid_age"}, status_code=400)

        user_id = uuid4()
        employee_id = uuid4()

        user_id_bin = Binary.from_uuid(user_id)
        employee_id_bin = Binary.from_uuid(employee_id)

        # Construir documento
        doc = {
            "_id": user_id_bin,
            "name": name.strip(),
            "age": age,
            "employee_id": employee_id_bin,
            "status": "active",
            "consent_signed": True,
            "created_at": datetime.utcnow().isoformat(),
            "updated_at": datetime.utcnow().isoformat()
        }

        # Guardar en DB
        db = get_db()

        logger.info(f"Intentando insertar usuario en la base de datos: {doc}")
        res = db["users"].insert_one(doc)
        return {"ok": True, "registered": True, "_id": str(res.inserted_id)}
    
    except Exception as db_error:
        logger.error(f"Error al conectar con la base de datos: {str(db_error)}")
        return JSONResponse({"ok": False, "error": "db_connection_failed"}, status_code=500)
    except Exception as e:
        logger.error(f"Error al crear usuario: {str(e)}")
        traceback.print_exc()
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)


@router.post("/identify")
async def identify_user(request: Request):
    try:
        form = await request.form()
        imgs = []

        for key in form.keys():
            if key.startswith("photo"):
                file = form[key]
                if not hasattr(file, "file"):
                    continue
                contents = await file.read()
                img = cv2.imdecode(np.frombuffer(contents, np.uint8), cv2.IMREAD_COLOR)
                if img is None:
                    logger.warning(f"No se pudo procesar la imagen: {file.filename}")
                    continue
                imgs.append(img)
               
        if not imgs:
            return JSONResponse({"ok": False, "error": "no_photos"}, status_code=400)

        ok_liv, reason, probe_vec, planar_alert = liveness_antispoof(imgs)
        probe = None
        db = get_db()

        if planar_alert is None:
            planar_alert = False

        if ok_liv and probe_vec is not None:
            probe = _normalize(probe_vec.astype(np.float32))
        else:
            # fallback: try single-frame embedding extraction
            planar_alert = False  # reset planar alert on fallback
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
        best_score = 0.0
        best_user = None
        threshold = float(os.getenv("VERIFY_THRESHOLD", 0.35))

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

        matched = bool(best_score >= threshold)
        resp = {
            "ok": True,
            "match": matched,
            "score": float(best_score),
            "threshold": threshold,
            "name": best_user.get("name") if matched and best_user else None,
            "age": best_user.get("age") if matched and best_user else None,
            "user_id": best_user.get("_id") if matched and best_user else None,
            "planar_alert": planar_alert  # <-- alerta de imagen plana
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


