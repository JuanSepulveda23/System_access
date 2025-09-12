import os, base64, argparse, numpy as np, cv2, requests
from loguru import logger
from insightface.app import FaceAnalysis

def b64u_encode(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--api-url", default=os.getenv("API_URL", "http://localhost:8000"))
    p.add_argument("--user-id", required=True)
    p.add_argument("--image", required=True)
    args = p.parse_args()

    img = cv2.imread(args.image)
    if img is None:
        logger.error(f"No puedo leer la imagen: {args.image}"); raise SystemExit(1)

    app = FaceAnalysis(name="buffalo_l"); app.prepare(ctx_id=-1)
    faces = app.get(img)
    if not faces:
        logger.error("No se detectaron rostros en la imagen."); raise SystemExit(2)

    faces.sort(key=lambda f: (f.bbox[2]-f.bbox[0])*(f.bbox[3]-f.bbox[1]), reverse=True)
    f = faces[0]
    vec = f.normed_embedding.astype(np.float32)
    vec /= (np.linalg.norm(vec) + 1e-9)

    payload = {"user_id": args.user_id, "embedding_b64u": b64u_encode(vec.tobytes()), "version": 1.0, "dim": 512}
    r = requests.post(f"{args.api_url}/enroll", json=payload, timeout=30)
    if r.ok: logger.success(f"Enrolamiento OK → {r.text}")
    else:
        logger.error(f"Fallo enrolando: {r.status_code} {r.text}")
        raise SystemExit(3)

if __name__ == "__main__":
    main()


