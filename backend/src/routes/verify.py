# backend/src/routes/verify.py
from typing import List, Tuple, Optional, Dict 
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from insightface.app import FaceAnalysis
import math
import numpy as np
from ..services.mongo import get_db
from ..utils.base64u import b64u_decode
from io import BytesIO
import cv2
import logging 
import os 

router = APIRouter(prefix="/verify", tags=["verify"])
face_app = FaceAnalysis()
face_app.prepare(ctx_id=-1)

ctx = int(os.getenv("FACE_CTX_ID", "-1"))  # -1=CPU, 0=GPU
face_app = FaceAnalysis(name="buffalo_l")
face_app.prepare(ctx_id=ctx)

logger = logging.getLogger("verify")
if not logger.handlers:
    h = logging.StreamHandler()
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(h)
    logger.setLevel(logging.INFO)


try:
    import onnxruntime as ort
except Exception:
    ort = None

# Config via env
PAD_CNN_ONNX = os.environ.get("PAD_CNN_ONNX", "")  # ruta a onnx si la tienes
PAD_THRESHOLD = float(os.environ.get("PAD_THRESHOLD", "0.35"))  # score mínimo live para aceptar
PAD_HEUR_WEIGHT = float(os.environ.get("PAD_HEUR_WEIGHT", "0.5"))  # peso heurística
PAD_CNN_WEIGHT = float(os.environ.get("PAD_CNN_WEIGHT", "0.5"))    # peso cnn

# -- Utilities: HF energy / Laplacian metrics ---------------------------------
def _grayscale(img: np.ndarray) -> np.ndarray:
    if img.ndim == 3:
        return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return img

def read_image(file: UploadFile = File(...)) -> np.ndarray:
    image_data = file.file.read()
    img = cv2.imdecode(np.frombuffer(image_data, np.uint8), cv2.IMREAD_COLOR)
    return img


def cosine_sim(a: np.ndarray, b: np.ndarray) -> float:
    denom = (np.linalg.norm(a) * np.linalg.norm(b)) + 1e-9
    return float(np.dot(a, b) / denom)


BLINK_MIN_EAR = float(os.getenv("BLINK_MIN_EAR", "0.16"))       # antes 0.19
BLINK_DROP_RATIO = float(os.getenv("BLINK_DROP_RATIO", "0.15")) # antes 0.20
MIN_VALID_FRAMES = int(os.getenv("MIN_VALID_FRAMES", "8"))      # antes 10
YAW_DELTA_MIN = float(os.getenv("YAW_DELTA_MIN", "0.03"))

# Planar / parallax defaults (se pueden sobreescribir por env)
PLANAR_RATIO_THRESH = float(os.getenv("PLANAR_RATIO_THRESH", "0.80"))
PARALLAX_MIN = float(os.getenv("PARALLAX_MIN", "0.04"))

# Flags para habilitar/deshabilitar checks (útiles para debugging)
PARALLAX_CHECK = os.getenv("PARALLAX_CHECK", "1") == "1"   # "1" habilitado, "0" deshabilitado
PLANAR_CHECK = os.getenv("PLANAR_CHECK", "1") == "1"
# Valor mínimo de parallax en fallback por si landmarks fallan; configurable
PARALLAX_FALLBACK = float(os.getenv("PARALLAX_FALLBACK", "0.12"))

# backend/src/routes/verify.py

# ------------------ helpers copiados desde edge/kiosk/app.py ------------------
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
    # pts: array Nx2 con puntos del ojo; protegemos contra entradas inválidas
    try:
        if pts is None or pts.shape[0] < 6:
            return 0.0
        p1,p2,p3,p4,p5,p6 = pts[:6]
        d = lambda a,b: np.linalg.norm(a-b)
        num = (d(p2,p6)+d(p3,p5))
        den = (2.0*d(p1,p4) + 1e-9)
        ear = float(num / den)
        # Clampear a un rango razonable para evitar valores extremos por error
        if not np.isfinite(ear):
            return 0.0
        return float(max(0.0, min(ear, 1.0)))
    except Exception:
        logger.exception("eye_aspect_ratio failed")
        return 0.0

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

def detect_blink_adapt(ears: List[float], abs_min_th=BLINK_MIN_EAR, drop_ratio=BLINK_DROP_RATIO) -> bool:
    if not ears: return False
    mx = max(ears); mn = min(ears)
    if mx <= 0: return False
    drop = (mx-mn)/mx
    return (mn <= abs_min_th) and (drop >= drop_ratio)

def crop_face(img: np.ndarray, bbox) -> Optional[np.ndarray]:
    x1,y1,x2,y2 = [int(v) for v in bbox]
    x1 = max(0,x1); y1 = max(0,y1)
    x2 = min(img.shape[1], x2); y2 = min(img.shape[0], y2)
    if x2 <= x1 or y2 <= y1:
        return None
    roi = img[y1:y2, x1:x2].copy()
    # si ROI demasiado pequeño, devolver None
    if roi.size == 0 or roi.shape[0] < 8 or roi.shape[1] < 8:
        return None
    return roi

def planar_spoof_score(img_a: np.ndarray, img_b: np.ndarray) -> float:
    # downscale face ROIs to max 320 px largo para acelerar
    h,w = img_a.shape[:2]
    s = 1.0
    if max(h,w) > 320:
        s = 320.0 / max(h,w)
        img_a = cv2.resize(img_a, (int(w*s), int(h*s)))
        img_b = cv2.resize(img_b, (int(w*s), int(h*s)))
    g1 = cv2.cvtColor(img_a, cv2.COLOR_BGR2GRAY)
    g2 = cv2.cvtColor(img_b, cv2.COLOR_BGR2GRAY)
    orb = cv2.ORB_create(400)   # menos detectores -> más rápido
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
    # si alguno es None, o tamaños distintos, devolvemos 0.0 (no confiable)
    if img_a is None or img_b is None:
        return 0.0
    try:
        # redimensionar para velocidad/estabilidad; mantener tamaño común
        h1,w1 = img_a.shape[:2]
        h2,w2 = img_b.shape[:2]
        target_w = min(w1, w2, 320)
        target_h = min(h1, h2, 320)
        if target_w <= 8 or target_h <= 8:
            return 0.0
        img_a_r = cv2.resize(img_a, (target_w, target_h))
        img_b_r = cv2.resize(img_b, (target_w, target_h))

        g1 = cv2.cvtColor(img_a_r, cv2.COLOR_BGR2GRAY)
        g2 = cv2.cvtColor(img_b_r, cv2.COLOR_BGR2GRAY)

        # Flow requiere mismas dimensiones y single-channel; ya garantizado
        flow = cv2.calcOpticalFlowFarneback(g1, g2, None, 0.5, 3, 15, 3, 5, 1.1, 0)
        mag = np.linalg.norm(flow, axis=2)
        h,w = mag.shape
        if h < 10 or w < 10:
            return 0.0
        cy, cx = h//2, w//2
        ch = max(1, int(h*0.1)); cw = max(1, int(w*0.1))
        center = mag[max(0,cy-ch):min(h,cy+ch), max(0,cx-cw):min(w,cx+cw)]
        periph = np.concatenate([
            mag[:int(h*0.2), :].ravel(),
            mag[int(h*0.8):, :].ravel(),
            mag[:, :int(w*0.2)].ravel(),
            mag[:, int(w*0.8):].ravel()
        ]) if (h>=5 and w>=5) else np.array([])
        if center.size == 0 or periph.size == 0:
            return 0.0
        m_center = float(np.median(center))
        m_periph = float(np.median(periph))
        denom = (abs(m_periph) + abs(m_center) + 1e-6)
        return float(abs(m_center - m_periph) / denom)
    except cv2.error as e:
        logger.exception("parallax_index cv2 error: %s", e)
        return 0.0
    except Exception as e:
        logger.exception("parallax_index failed: %s", e)
        return 0.0
    
def high_freq_energy(img: np.ndarray) -> float:
    """
    Calcula una combinación de métricas:
      - var(Laplaciano) (micro-textura)
      - ratio de alta-frecuencia (FFT)
      - desviación cromática (Cr/ Cb) -> más variación indica piel real
      - ratio de highlights especulares (posible pantalla/refl.)
    Retorna un valor raw >0 (mayor => más "live-like")
    """
    if img is None or img.size == 0:
        return 0.0
    g = _grayscale(img)
    # small resize for stability
    h, w = g.shape[:2]
    if h < 32 or w < 32:
        g = cv2.resize(g, (max(32, w), max(32, h)))

    # 1) Laplacian variance (micro-texture)
    lap = cv2.Laplacian(g, cv2.CV_64F)
    lap_var = float(np.var(lap))
    lap_score = math.log1p(lap_var)  # compress dynamic range

    # 2) FFT high-frequency ratio
    f = np.fft.fft2(g)
    fshift = np.fft.fftshift(f)
    magnitude = np.abs(fshift)
    cy, cx = magnitude.shape[0] // 2, magnitude.shape[1] // 2
    ly, lx = max(1, int(magnitude.shape[0]*0.08)), max(1, int(magnitude.shape[1]*0.08))
    low = magnitude[cy-ly:cy+ly, cx-lx:cx+lx].sum()
    total = magnitude.sum() + 1e-9
    hf_ratio = float((total - low) / total)  # 0..1 higher => more HF

    # 3) Color channel variability in chroma (YCrCb): skin has micro chroma variance
    try:
        ycrcb = cv2.cvtColor(img, cv2.COLOR_BGR2YCrCb)
        cr = ycrcb[:, :, 1].astype(np.float32)
        cb = ycrcb[:, :, 2].astype(np.float32)
        cr_std = float(np.std(cr))
        cb_std = float(np.std(cb))
        color_var = (cr_std + cb_std) * 0.5
    except Exception:
        color_var = 0.0
    color_score = math.log1p(color_var)

    # 4) Specular highlights ratio: screens/paper with flash often have pixels
    # very close to white. A high fraction of near-white pixels may indicate display/print.
    gray = g
    spec_thresh = 245
    spec_count = float((gray >= spec_thresh).sum())
    spec_ratio = spec_count / (gray.size + 1e-9)  # 0..1

    # combine: tune weights empirically (favor lap & hf; color adds confidence; penalize specular)
    # scale hf_ratio to similar dynamic range
    hf_scaled = hf_ratio * 3.0
    raw = lap_score * 0.5 + hf_scaled * 0.25 + color_score * 0.25 - spec_ratio * 2.0
    return float(max(0.0, raw))


def _normalize_score_raw(x: float, lo: float = 0.0, hi: float = 3.5) -> float:
    """
    Mapea raw score a [0..1] usando clamp lineal dentro de [lo,hi].
    El hi se aumentó a 3.5 por la nueva combinación.
    """
    v = (x - lo) / (hi - lo + 1e-9)
    v = max(0.0, min(1.0, v))
    return v

# -- CNN model scaffold (ONNX) -----------------------------------------------
class CNNPadModel:
    def __init__(self, onnx_path: str):
        if ort is None:
            raise RuntimeError("onnxruntime not installed; set up with `pip install onnxruntime`")
        if not os.path.exists(onnx_path):
            raise FileNotFoundError(f"ONNX model not found: {onnx_path}")
        self.session = ort.InferenceSession(onnx_path, providers=['CPUExecutionProvider'])
        # Guess input name and shape
        self.input_name = self.session.get_inputs()[0].name
        self.input_shape = self.session.get_inputs()[0].shape  # e.g., [1,3,224,224]

    def predict(self, img: np.ndarray) -> float:
        # Preprocess: resize to input_shape and normalize to [0,1], transpose to NCHW
        _, c, h, w = (1, 3, 224, 224) if self.input_shape is None else self.input_shape
        h, w = int(h), int(w)
        img_rgb = img[..., ::-1] if img.shape[-1] == 3 else cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
        resized = cv2.resize(img_rgb, (w, h))
        arr = resized.astype(np.float32) / 255.0
        # (H,W,C) -> (C,H,W)
        arr = np.transpose(arr, (2, 0, 1))[None, ...]
        inputs = {self.input_name: arr}
        out = self.session.run(None, inputs)
        # assume single output logit or probability
        score = float(out[0].ravel()[0])
        # If the model outputs logit, convert with sigmoid; if probability 0..1, keep it.
        if score < 0 or score > 1:
            try:
                score = 1.0 / (1.0 + math.exp(-score))
            except OverflowError:
                score = 0.0
        return float(max(0.0, min(1.0, score)))
_CNN_MODEL: Optional[CNNPadModel] = None
def get_cnn_model() -> Optional[CNNPadModel]:
    global _CNN_MODEL
    if _CNN_MODEL is None and PAD_CNN_ONNX:
        try:
            _CNN_MODEL = CNNPadModel(PAD_CNN_ONNX)
        except Exception as e:
            # swallow and return None; logs can show why
            print(f"[pad] failed loading CNN PAD model: {e}")
            _CNN_MODEL = None
    return _CNN_MODEL
def predict_pad(image: np.ndarray, face_roi: Optional[np.ndarray] = None) -> Dict:
    """
    Predice PAD score 0..1 (higher == live).
    Fusiona heurística mejorada con modelo CNN ONNX si está disponible.
    """
    if image is None or image.size == 0:
        return {"score": 0.0, "method": "error", "details": {"reason": "empty_image"}}

    # crop to face_roi if provided
    if face_roi is not None:
        x, y, w, h = face_roi
        x, y = max(0, int(x)), max(0, int(y))
        w, h = int(w), int(h)
        if w <= 0 or h <= 0 or y+h > image.shape[0] or x+w > image.shape[1]:
            crop = image
        else:
            crop = image[y:y+h, x:x+w]
    else:
        crop = image

    # Heuristic score (improved)
    raw = high_freq_energy(crop)
    heur_score = _normalize_score_raw(raw, lo=0.0, hi=3.5)

    # CNN score if available
    cnn_score = None
    model = get_cnn_model()
    if model is not None:
        try:
            cnn_score = model.predict(crop)
        except Exception as e:
            # log and ignore CNN failures
            logger.exception("PAD CNN inference failed: %s", e)
            cnn_score = None

    # Fuse scores: if CNN exists, do weighted average; otherwise use heuristic
    if cnn_score is None:
        score = heur_score
        method = "heuristic"
    else:
        score = float(PAD_HEUR_WEIGHT * heur_score + PAD_CNN_WEIGHT * cnn_score)
        method = "fusion"

    # details for debugging
    details = {"heur_score": float(heur_score), "raw_he": float(raw), "spec_penalty": None}
    if cnn_score is not None:
        details["cnn_score"] = float(cnn_score)
    return {"score": float(max(0.0, min(1.0, score))), "method": method, "details": details}

def is_live(image: np.ndarray, face_roi: Optional[np.ndarray] = None, threshold: Optional[float] = None) -> bool:
    res = predict_pad(image, face_roi)
    th = PAD_THRESHOLD if threshold is None else float(threshold)
    return res["score"] >= th  
# ---------------------------------------------------------------------------

def liveness_antispoof(imgs: List[np.ndarray]) -> Tuple[bool, str, Optional[np.ndarray]]:
    """
    Detección de vida y anti-spoofing con fallback cuando landmarks son poco fiables.
    Ahora soporta override para sujetos quietos si PAD tiene alta confianza.
    Retorna (ok:bool, reason:str, embedding:Optional[np.ndarray])
    """
    # detectar cara en cada frame
    faces = []
    for im in imgs:
        f = face_app.get(im)
        if not f:
            return False, "no_face", None
        f.sort(key=lambda x: (x.bbox[2]-x.bbox[0])*(x.bbox[3]-x.bbox[1]), reverse=True)
        faces.append(f[0])

    # calcular ears, yaw y bboxes
    try:
        ears, yaw_delta, bboxes = calc_ears_yaw(faces)
    except Exception:
        logger.exception("calc_ears_yaw failed")
        return False, "calc_ears_yaw_error", None

    # preparar ROI facial y medidas anti-spoof (planar + parallax)
    try:
        roi_a = crop_face(imgs[0], bboxes[0])
        roi_b = crop_face(imgs[-1], bboxes[-1])
        planar_ratio = planar_spoof_score(roi_a, roi_b) if (roi_a is not None and roi_b is not None) else 0.0

        px_scores = []
        step = max(1, len(imgs)//6)
        for i in range(0, len(imgs)-step, step):
            ra = crop_face(imgs[i], bboxes[i])
            rb = crop_face(imgs[i+step], bboxes[i+step])
            if ra is None or rb is None:
                continue
            try:
                v = parallax_index(ra, rb)
                if v > 0:
                    px_scores.append(v)
            except Exception:
                logger.exception("parallax_index failed on pair %d", i)
                continue
        px = float(np.mean(px_scores)) if px_scores else 0.0

        # If parallax checks are disabled, treat parallax as strong (pass)
        if not PARALLAX_CHECK:
            px = max(px, 1.0)
    except Exception:
        logger.exception("liveness anti-spoof preproc failed")
        return False, "postproc_error", None

    # ahora evaluamos blink y otras señales básicas
    try:
        mx = max(ears) if ears else 0.0
        mn = min(ears) if ears else 0.0
        drop = (mx - mn) / (mx + 1e-9) if mx > 0 else 0.0

        blink = detect_blink_adapt(ears, abs_min_th=BLINK_MIN_EAR, drop_ratio=BLINK_DROP_RATIO)
        yaw_ok = (abs(yaw_delta) >= YAW_DELTA_MIN)
        enough_frames = len([e for e in ears if e > 0]) >= MIN_VALID_FRAMES

        # Si landmarks parecen inválidos (EAR muy alto/constante), marcar unreliable
        landmarks_unreliable = (mx >= 0.6 and (mx - mn) < 0.02)
    except Exception:
        logger.exception("blink/eval failed")
        return False, "blink_eval_error", None

    # PAD: computar score por frame (si PAD_CHECK habilitado)
    pad_avg = 0.0
    pad_max = 0.0
    pad_scores = []
    PAD_STILL_THRESHOLD = float(os.getenv("PAD_STILL_THRESHOLD", "0.85"))  # override threshold para sujetos quietos
    try:
        if os.getenv("PAD_CHECK", "1") == "1":
            for idx, (im, bb) in enumerate(zip(imgs, bboxes)):
                crop = crop_face(im, bb)
                if crop is None:
                    continue
                try:
                    res = predict_pad(crop)
                    score = float(res.get("score", 0.0))
                    pad_scores.append(score)
                except Exception:
                    logger.exception("predict_pad failed on frame %d", idx)
                    continue
            if pad_scores:
                pad_avg = float(np.mean(pad_scores))
                pad_max = float(np.max(pad_scores))
            else:
                pad_avg = 0.0
                pad_max = 0.0
            logger.info("pad_scores: avg=%.3f max=%.3f samples=%d", pad_avg, pad_max, len(pad_scores))
    except Exception:
        logger.exception("pad overall eval failed")
        pad_avg = 0.0
        pad_max = 0.0
        pad_scores = []

    # Decisión basada en PAD:
    # - si pad_avg >= PAD_THRESHOLD -> OK (PAD supports live)
    # - si pad_avg < PAD_THRESHOLD:
    #     * allow override if pad_max >= PAD_STILL_THRESHOLD and (blink or yaw_ok or enough_frames)
    #     * else reject (pad_low)
    try:
        pad_override_for_still = False
        if os.getenv("PAD_CHECK", "1") == "1":
            if pad_avg < PAD_THRESHOLD:
                if pad_max >= PAD_STILL_THRESHOLD and (blink or yaw_ok or enough_frames):
                    pad_override_for_still = True
                    logger.info("PAD still-override: pad_max=%.3f >= PAD_STILL_THRESHOLD=%.3f and (blink/yaw/frames) satisfied", pad_max, PAD_STILL_THRESHOLD)
                else:
                    logger.info("PAD low: avg=%.3f thresh=%.3f max=%.3f -> rejecting unless other heuristics pass", pad_avg, PAD_THRESHOLD, pad_max)
                    return False, "pad_low", None
            else:
                # pad_avg >= PAD_THRESHOLD -> considered live from PAD
                logger.info("PAD passes: avg=%.3f >= PAD_THRESHOLD=%.3f", pad_avg, PAD_THRESHOLD)
    except Exception:
        logger.exception("pad decision failed")
        return False, "pad_eval_error", None

    # ahora evaluamos blink y fallback como antes, pero si pad_override_for_still True entonces
    # no rechazamos por no_blink (permitimos sujeto quieto)
    try:
        if not blink:
            if landmarks_unreliable:
                if PARALLAX_CHECK and not pad_override_for_still:
                    needed_px = max(PARALLAX_MIN, PARALLAX_FALLBACK)
                    PLANAR_MAX_FALLBACK = min(PLANAR_RATIO_THRESH + 0.05, 0.90)
                    if not (yaw_ok and px >= needed_px and planar_ratio < PLANAR_MAX_FALLBACK):
                        return False, "no_blink", None
                    logger.info("fallback: landmarks_unreliable but parallax ok (px=%.3f, planar=%.3f)", px, planar_ratio)
                else:
                    # if PARALLAX_CHECK disabled or pad_override_for_still true, accept based on yaw or pad override
                    if pad_override_for_still:
                        logger.info("accepting despite no_blink due to PAD still-override")
                    else:
                        if not yaw_ok:
                            return False, "no_blink", None
                        logger.info("fallback: landmarks_unreliable but PARALLAX_CHECK disabled; accepting (yaw_ok=%s)", yaw_ok)
            else:
                return False, "no_blink", None
    except Exception:
        logger.exception("blink/fallback evaluation failed")
        return False, "blink_eval_error", None

    # Loguear valores para calibración (incluimos pad info)
    try:
        logger.info(
            "ears_stats: max=%.3f min=%.3f drop=%.3f yaw_delta=%.4f planar_ratio=%.3f parallax=%.3f PAD_avg=%.3f PAD_max=%.3f PAD_CHECK=%s PARALLAX_CHECK=%s PLANAR_CHECK=%s",
            mx, mn, drop, yaw_delta, planar_ratio, px, pad_avg, pad_max, os.getenv("PAD_CHECK", "1"), PARALLAX_CHECK, PLANAR_CHECK
        )
    except Exception:
        logger.exception("logging ears_stats failed")

    # Reglas finales anti-spoof (planar and parallax checks)
    # Si yaw y planar ratio indican plano fuerte -> reject (solo si enabled and pad override not applied)
    if PLANAR_CHECK and yaw_ok and planar_ratio >= PLANAR_RATIO_THRESH and not pad_override_for_still:
        return False, "planar_detected", None
    # Requerir parallax mínimo (solo si enabled and no pad override)
    if PARALLAX_CHECK and px < PARALLAX_MIN and not pad_override_for_still:
        return False, "low_parallax", None

    # Embedding final
    last = faces[-1]
    try:
        vec = last.normed_embedding.astype(np.float32)
        vec /= (np.linalg.norm(vec) + 1e-9)
    except Exception:
        logger.exception("extracting embedding failed")
        return False, "embedding_error", None

    return True, "ok", vec

from pydantic import BaseModel

class VerifyPayload(BaseModel):
    embedding_b64u: str
    dim: int = 512
    threshold: float = 0.35

@router.post("/user/{user_id}")
def verify_user_embedding(
    user_id: str,
    payload: VerifyPayload,
):
    db = get_db()
    u = db["users"].find_one({"_id": user_id})
    if not u or u.get("status") != "active" or not u.get("consent_signed"):
        raise HTTPException(status_code=404, detail="user not found or inactive")

    emb_b = payload.embedding_b64u
    if not emb_b:
        raise HTTPException(status_code=400, detail="embedding_b64u required")
    dim = int(payload.dim)
    threshold = float(payload.threshold)

    vec_bytes = b64u_decode(emb_b)
    n = len(vec_bytes) // 4
    if n != dim:
        raise HTTPException(status_code=400, detail=f"embedding dim mismatch: got {n} expected {dim}")
    probe = np.frombuffer(vec_bytes, dtype=np.float32)
    probe = (probe / (np.linalg.norm(probe) + 1e-9)).astype(np.float32)

    embs = list(db["embeddings"].find({"user_id": user_id}))
    if not embs:
        return {"user_id": str(u.get("_id")), "pass": False, "score": 0.0, "reason": "no_enrollments"}

    best = -1.0
    for e in embs:
        ref = None
        if "vector" in e and e["vector"] is not None:
            ref = np.asarray(e["vector"], dtype=np.float32)
        elif "vector_bytes" in e and e["vector_bytes"] is not None:
            ref = np.frombuffer(e["vector_bytes"], dtype=np.float32)
        if ref is None:
            continue
        ref = (ref / (np.linalg.norm(ref) + 1e-9)).astype(np.float32)
        s = cosine_sim(probe, ref)
        if s > best:
            best = s

    return {
        "user_id": str(u.get("_id")),
        "pass": bool(best >= threshold),
        "score": float(best),
        "threshold": threshold
    }

