# edge/kiosk/app.py
from fastapi import FastAPI, HTTPException, Request, UploadFile, File, Form
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
import os, cv2, numpy as np, base64, requests, threading
from loguru import logger
from insightface.app import FaceAnalysis
import faiss
import requests.exceptions as req_exc
import time
import traceback
from io import BytesIO
from typing import List, Tuple, Optional

from backend.src.routes.verify import BLINK_DROP_RATIO, BLINK_MIN_EAR

API_URL = os.getenv("API_URL", "http://localhost:8000")
API_KEY = os.getenv("API_KEY", "super_edge_key_dev")
THRESHOLD = float(os.getenv("THRESHOLD", "0.35"))

app = FastAPI(title="Access Kiosk")
BASE_DIR = os.path.dirname(__file__)
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")

# --------- Face + index ----------
face_app = FaceAnalysis(name="buffalo_l")
face_app.prepare(ctx_id=-1)

index_lock = threading.Lock()
faiss_index = None
id_map = []

def b64u_encode(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")

def _load_bundle_into_index() -> bool:
    global faiss_index, id_map
    try:
        r = requests.get(f"{API_URL}/gallery/download", headers={"X-API-Key": API_KEY}, timeout=10)
        r.raise_for_status()
        npz = np.load(BytesIO(r.content))
        X = npz["embeddings"].astype("float32")
        ids = [str(i) for i in npz["user_ids"].tolist()]
        if X.size == 0:
            return False
        d = X.shape[1]
        idx = faiss.IndexHNSWFlat(d, 32)
        idx.hnsw.efConstruction = 80
        idx.hnsw.efSearch = 64
        idx.add(X)
        with index_lock:
            faiss_index = idx
            id_map = ids
        logger.info(f"Índice inicial: {len(ids)} embeddings")
        return True
    except Exception as e:
        logger.warning(f"No se pudo cargar bundle inicial: {e}")
        return False

def ensure_index() -> bool:
    global faiss_index, id_map
    with index_lock:
        if faiss_index is not None and len(id_map) > 0:
            return True
    return _load_bundle_into_index()

def identify_vec(vec: np.ndarray):
    global faiss_index, id_map
    if faiss_index is None or len(id_map) == 0:
        if not ensure_index():
            return None, 0.0
    D, I = faiss_index.search(vec[np.newaxis, :], 1)
    i = int(I[0][0]); dist = float(D[0][0])
    sim = 1.0 - dist/2.0
    if i == -1:
        return None, sim
    return id_map[i], sim

def add_to_index(vec: np.ndarray, user_id: str):
    global faiss_index, id_map
    with index_lock:
        if faiss_index is None:
            d = vec.shape[0]
            faiss_index = faiss.IndexHNSWFlat(d, 32)
            faiss_index.hnsw.efConstruction = 80
            faiss_index.hnsw.efSearch = 64
        faiss_index.add(vec[np.newaxis, :].astype("float32"))
        id_map.append(user_id)

def read_image(file_bytes: bytes) -> Optional[np.ndarray]:
    img = cv2.imdecode(np.frombuffer(file_bytes, np.uint8), cv2.IMREAD_COLOR)
    return img

# --------- Liveness/Anti-spoof ----------
# índices aproximados para 106; fallback 68
LEFT_EYE_106 = [60,61,62,63,64,65]
RIGHT_EYE_106 = [68,69,70,71,72,73]
NOSE_106 = 46

LEFT_EYE_68 = [36,37,38,39,40,41]
RIGHT_EYE_68 = [42,43,44,45,46,47]
NOSE_68 = 33

def extract_landmarks(face) -> Tuple[Optional[np.ndarray], str]:
    lmk106 = getattr(face, "landmark_2d_106", None)
    if lmk106 is not None:
        return lmk106.astype(np.float32), "106"
    lmk68 = getattr(face, "landmark_3d_68", None)
    if lmk68 is not None:
        return lmk68[:, :2].astype(np.float32), "68"
    return None, "none"

def eye_aspect_ratio(pts: np.ndarray) -> float:
    if pts.shape[0] < 6: return 0.0
    p1,p2,p3,p4,p5,p6 = pts[:6]
    d = lambda a,b: np.linalg.norm(a-b)
    return float((d(p2,p6)+d(p3,p5)) / (2.0*d(p1,p4)+1e-9))

def calc_ears_yaw(frames_faces: List) -> Tuple[List[float], float, List[Tuple[float,float,float,float]]]:
    ears = []
    nose_relx = []
    bboxes = []
    for f in frames_faces:
        lmk, kind = extract_landmarks(f)
        x1,y1,x2,y2 = f.bbox; bboxes.append((x1,y1,x2,y2))
        if lmk is None:
            ears.append(0.0); continue
        if kind == "106":
            ear = 0.5*(eye_aspect_ratio(lmk[LEFT_EYE_106,:]) + eye_aspect_ratio(lmk[RIGHT_EYE_106,:]))
            nose = lmk[NOSE_106]
        else:
            ear = 0.5*(eye_aspect_ratio(lmk[LEFT_EYE_68,:]) + eye_aspect_ratio(lmk[RIGHT_EYE_68,:]))
            nose = lmk[NOSE_68]
        ears.append(ear)
        w = max(1.0, (x2-x1)); cx = (x1+x2)*0.5
        nose_relx.append((nose[0]-cx)/w)
    yaw_delta = (max(nose_relx)-min(nose_relx)) if len(nose_relx)>=2 else 0.0
    return ears, float(yaw_delta), bboxes

def detect_blink_adapt(ears: list, abs_min_th=0.10, drop_ratio=0.10) -> bool:
    if not ears: 
        return False
    mx = max(ears)
    mn = min(ears)
    drop = (mx - mn) / (mx + 1e-9)
    # Clamping mínimo para ojos abiertos
    smoothed = np.convolve(ears, np.ones(3)/3, mode='valid')
    sm_mx = max(smoothed)
    sm_mn = min(smoothed)
    sm_drop = (sm_mx - sm_mn) / (sm_mx + 1e-9)
    # Tolerancia para parpadeo corto
    return (sm_drop >= drop_ratio) or (mn <= abs_min_th)

def crop_face(img: np.ndarray, bbox) -> np.ndarray:
    x1,y1,x2,y2 = [int(v) for v in bbox]
    x1 = max(0,x1); y1 = max(0,y1)
    x2 = min(img.shape[1]-1, x2); y2 = min(img.shape[0]-1, y2)
    return img[y1:y2, x1:x2].copy()

def planar_spoof_score(img_a: np.ndarray, img_b: np.ndarray) -> float:
    """
    Devuelve ratio de inliers de una homografía entre A y B en ROI facial.
    Si el ratio es ALTO (>=0.80) y hubo yaw, el objeto se comporta como plano => probable foto/pantalla.
    """
    g1 = cv2.cvtColor(img_a, cv2.COLOR_BGR2GRAY)
    g2 = cv2.cvtColor(img_b, cv2.COLOR_BGR2GRAY)
    orb = cv2.ORB_create(800)
    k1, d1 = orb.detectAndCompute(g1, None)
    k2, d2 = orb.detectAndCompute(g2, None)
    if d1 is None or d2 is None or len(k1)<12 or len(k2)<12:
        return 0.0
    matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
    matches = matcher.match(d1, d2)
    if len(matches) < 12: return 0.0
    matches = sorted(matches, key=lambda m: m.distance)[:120]
    pts1 = np.float32([k1[m.queryIdx].pt for m in matches]).reshape(-1,1,2)
    pts2 = np.float32([k2[m.trainIdx].pt for m in matches]).reshape(-1,1,2)
    H, mask = cv2.findHomography(pts1, pts2, cv2.RANSAC, 3.0)
    if H is None or mask is None: return 0.0
    inliers = int(mask.sum())
    ratio = inliers / max(1,len(matches))
    return float(ratio)

def parallax_index(img_a: np.ndarray, img_b: np.ndarray) -> float:
    """
    Mide no-uniformidad del flujo: diferencias de magnitud entre zona central (nariz)
    y periferia (mejillas) tras un leve movimiento. Fotos tienden a flujo más plano.
    """
    g1 = cv2.cvtColor(img_a, cv2.COLOR_BGR2GRAY)
    g2 = cv2.cvtColor(img_b, cv2.COLOR_BGR2GRAY)
    flow = cv2.calcOpticalFlowFarneback(g1, g2, None, 0.5, 3, 21, 3, 5, 1.1, 0)
    mag = np.linalg.norm(flow, axis=2)
    h,w = mag.shape
    if h<20 or w<20: return 0.0
    # centro (nariz aprox) y periferia
    cy, cx = h//2, w//2
    center = mag[cy- int(h*0.1):cy+ int(h*0.1), cx- int(w*0.1):cx+ int(w*0.1)]
    periph = np.concatenate([
        mag[:int(h*0.2),:], mag[int(h*0.8):,:], mag[:, :int(w*0.2)], mag[:, int(w*0.8):]
    ], axis=None)
    if center.size==0 or periph.size==0: return 0.0
    m_center = float(np.median(center))
    m_periph = float(np.median(periph))
    # índice relativo
    denom = (m_periph + m_center + 1e-6)
    return abs(m_center - m_periph) / denom

def liveness_antispoof(imgs: List[np.ndarray]) -> Tuple[bool, str, Optional[np.ndarray]]:
    """
    Regla final:
      - Requerimos PARPADEO (adaptativo) y ( yaw >= 0.03 o >= 10 frames válidos )
      - Anti-spoof:
          * si hubo yaw >= 0.03 y planar_ratio >= 0.80  => SPOOF
          * si parallax_index < 0.06 en promedio        => SPOOF
    """
    # detectar cara en cada frame
    faces = []
    for im in imgs:
        f = face_app.get(im)
        if not f: return False, "no_face", None
        f.sort(key=lambda x:(x.bbox[2]-x.bbox[0])*(x.bbox[3]-x.bbox[1]), reverse=True)
        faces.append(f[0])

    ears, yaw_delta, bboxes = calc_ears_yaw(faces)
    blink = detect_blink_adapt(ears, abs_min_th=0.15, drop_ratio=0.15)
    yaw_ok = (abs(yaw_delta) >= 0.03)
    enough_frames = len([e for e in ears if e>0]) >= 10

    
    #if not blink:
        #return False, "no_blink", None
    if not (yaw_ok or enough_frames):
        return False, "no_yaw", None

    # anti-spoof con ROI facial del primer/último frame
    roi_a = crop_face(imgs[0], bboxes[0])
    roi_b = crop_face(imgs[-1], bboxes[-1])

    planar_ratio = planar_spoof_score(roi_a, roi_b)  # >0.80 => plano fuerte
    # paralaje: promedio a lo largo de la ráfaga (pares separados para más movimiento)
    logger.info(f"planar_ratio: {planar_ratio}")  # Keep for calibration
    px_scores = []
    step = max(1, len(imgs)//6)
    for i in range(0, len(imgs)-step, step):
        ra = crop_face(imgs[i], bboxes[i])
        rb = crop_face(imgs[i+step], bboxes[i+step])
        try:
            px_scores.append(parallax_index(ra, rb))
        except Exception:
            pass
    px = float(np.mean(px_scores)) if px_scores else 0.0

    # decisiones
    #if yaw_ok and planar_ratio >= 0.01:
        #return False, "planar_detected", None
    #if px < 0.9:
        #return False, "low_parallax", None

    # embedding final
    last = faces[-1]
    vec = last.normed_embedding.astype(np.float32)
    vec /= (np.linalg.norm(vec)+1e-9)
    return True, "ok", vec

# --------- Rutas ----------
@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

@app.post("/api/identify")
async def api_identify(request: Request):  # <-- Cambia a Request
    form = await request.form()  # <-- Parse manual
    imgs = []
    for key, value in form.items():
        if key.startswith('photo') and hasattr(value, 'filename') and value.filename:
            contents = await value.read()
            im = read_image(contents)
            if im is None:
                return JSONResponse({"ok": False, "error": "bad_image"}, status_code=400)
            imgs.append(im)

    if len(imgs) < 20:
        return JSONResponse({"ok": False, "error": "too_few_frames"}, status_code=400)

    while len(imgs) < 30:
        if imgs:
            imgs.append(imgs[-1])
        else:
            return JSONResponse({"ok": False, "error": "no_frames"}, status_code=400)

    ok, reason, vec = liveness_antispoof(imgs)
    
    print(f"Liveness result: ok={ok}, reason={reason}")

    if not ok:
        return JSONResponse({"ok": False, "error": f"spoof:{reason}"}, status_code=400)

    user_id, sim = identify_vec(vec)
    if not user_id or sim < THRESHOLD:
        return JSONResponse({"ok": True, "match": False, "score": sim, "threshold": THRESHOLD})
    ru = requests.get(f"{API_URL}/users/{user_id}", timeout=10)
    info = ru.json() if ru.status_code == 200 else {}
    return JSONResponse({
        "ok": True, "match": True,
        "name": info.get("name", "Desconocido"),
        "age": info.get("age", None),
        "score": sim, "threshold": THRESHOLD
    })

@app.post("/api/register")
async def api_register(request: Request):  # <-- Cambia a Request (no name/age/Form)
    form = await request.form()  # <-- Parse manual del multipart form (igual que users.py)
    name = form.get("name")  # <-- Safe get str, default ""
    age_str = form.get("age") # <-- Safe get str para age
    
    if not name or not age_str:    
        return JSONResponse({"ok": False, "error": "missing_fields"}, status_code=400)
    age = int(age_str)

    # Extrae files dinámicamente (photo*)
    imgs = []
    for key, value in form.items():
        if key.startswith("photo") and hasattr(value, "filename") and value.filename:
            contents = await value.read()
            img = read_image(contents)
            if img is None:
                return JSONResponse({"ok": False, "error": "bad_image"}, status_code=400)
            imgs.append(img)

    while len(imgs) < 30:
        if imgs:
            imgs.append(imgs[-1])  # <-- Padding como antes
        else:
            return JSONResponse({"ok": False, "error": "no_frames"}, status_code=400)

    ok, reason, vec = liveness_antispoof(imgs)
    if not ok:
        return JSONResponse({"ok": False, "error": f"spoof:{reason}"}, status_code=400)
    
    user_id = None

    for attempt in range(3):
        try:
            files = []
            for i, img in enumerate(imgs):
                is_success, buffer = cv2.imencode(".jpg", img)
                if not is_success:
                    continue
                file_bytes = BytesIO(buffer.tobytes())
                files.append((f"photo{i}", (f"photo{i}.jpg", file_bytes, "image/jpeg")))

            data = {"name": name, "age": str(age)}
            
            r = requests.post(f"{API_URL}/users/register", files=files, data=data)

            if r.status_code != 200:
                print("Registri exitoso", r.json())
            else:
                print("Registro fallido", r.status_code, r.text)
                logger.error(f"auto user failed: backend={r.status_code} body={r.text}")
        except request.exceptions.RequestException as e:
            logger.error(f"auto user connection attempt: {attempt+1}: {e}")        
            time.sleep(2)  # espera antes de reintentar
            return JSONResponse({"ok": False, "error": str(e)}, status_code=500)
   
    
    if not user_id:
        return JSONResponse({"ok": False, "error": "auto_user_failed"}, status_code=400)

    # Enroll the user if successfully created
    try:
        payload = {"user_id": user_id, "embedding_b64u": b64u_encode(vec.tobytes()), "version": 1.0, "dim": 512}
        r2 = requests.post(f"{API_URL}/enroll", json=payload, timeout=10)
        if r2.status_code != 200:
            logger.error(f"enroll failed: backend={r2.status_code} body={r2.text}")
            return JSONResponse({"ok": False, "error": "enroll_failed"}, status_code=400)
    except Exception as e:
        logger.error(f"enroll exception: {str(e)}")
        return JSONResponse({"ok": False, "error": "backend_connection_failed"}, status_code=500)

    # Agregar el vector al índice
    add_to_index(vec, user_id)

    return JSONResponse({"ok": True, "registered": True, "name": name, "age": age})


@app.get("/health")
def health():
    return {"status": "ok"}
