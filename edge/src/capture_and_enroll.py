# edge/src/capture_and_enroll.py
import os, base64, argparse, numpy as np, cv2, requests, time
from loguru import logger
from insightface.app import FaceAnalysis

def b64u_encode(b: bytes) -> str:
    import base64
    return base64.urlsafe_b64encode(b).decode().rstrip("=")

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--api-url", default=os.getenv("API_URL", "http://localhost:8000"))
    p.add_argument("--user-id", required=True)
    p.add_argument("--camera-id", type=int, default=int(os.getenv("CAMERA_ID", "0")))
    args = p.parse_args()

    cap = cv2.VideoCapture(args.camera_id)
    if not cap.isOpened():
        logger.error("No se pudo abrir la cámara"); raise SystemExit(1)

    app = FaceAnalysis(name="buffalo_l"); app.prepare(ctx_id=-1)
    print("Presiona [SPACE] para capturar, [q] para salir.")
    while True:
        ok, frame = cap.read()
        if not ok: break
        disp = frame.copy()
        faces = app.get(frame)
        for f in faces:
            x1,y1,x2,y2 = map(int, f.bbox)
            cv2.rectangle(disp,(x1,y1),(x2,y2),(0,255,0),2)
        cv2.imshow("Enroll", disp)
        k = cv2.waitKey(1) & 0xFF
        if k == ord(' '):
            if not faces:
                print("No hay rostro. Intenta de nuevo."); continue
            faces.sort(key=lambda f: (f.bbox[2]-f.bbox[0])*(f.bbox[3]-f.bbox[1]), reverse=True)
            f = faces[0]
            vec = f.normed_embedding.astype(np.float32)
            vec /= (np.linalg.norm(vec) + 1e-9)
            payload = {"user_id": args.user_id, "embedding_b64u": b64u_encode(vec.tobytes()), "version": 1.0, "dim": 512}
            r = requests.post(f"{args.api_url}/enroll", json=payload, timeout=30)
            if r.ok: print("Enrolado OK."); 
            else: print("Error:", r.status_code, r.text)
        elif k == ord('q'):
            break
    cap.release(); cv2.destroyAllWindows()

if __name__ == "__main__":
    main()

