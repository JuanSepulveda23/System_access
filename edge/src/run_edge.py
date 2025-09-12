import cv2, json, os, numpy as np, faiss
from loguru import logger
from insightface.app import FaceAnalysis

INDEX_PATH = os.getenv("INDEX_PATH", "./gallery.index")
MAP_PATH = os.getenv("MAP_PATH", "./ids.json")
THRESHOLD = float(os.getenv("THRESHOLD", "0.35"))
CAMERA_ID = int(os.getenv("CAMERA_ID", "0"))

def main():
    if not (os.path.exists(INDEX_PATH) and os.path.exists(MAP_PATH)):
        logger.error("Falta índice o ids.json. Construye primero.")
        raise SystemExit(1)
    index = faiss.read_index(INDEX_PATH)
    with open(MAP_PATH) as f: ids = json.load(f)

    app = FaceAnalysis(name="buffalo_l")
    app.prepare(ctx_id=-1)  # CPU
    cap = cv2.VideoCapture(CAMERA_ID)
    if not cap.isOpened():
        logger.error("No se pudo abrir la cámara")
        raise SystemExit(2)

    logger.info("Verificador en vivo iniciado. 'q' para salir.")
    while True:
        ok, frame = cap.read()
        if not ok: break
        faces = app.get(frame)
        for face in faces:
            vec = face.normed_embedding.astype(np.float32)
            vec /= (np.linalg.norm(vec) + 1e-9)
            D, I = index.search(vec[np.newaxis,:], 1)
            i = int(I[0][0])
            dist = float(D[0][0])
            sim = 1.0 - dist/2.0  # heurística para L2 sobre vectores normalizados
            if i != -1 and sim >= THRESHOLD:
                logger.success(f"MATCH user={ids[i]} sim={sim:.2f}")
            else:
                logger.warning(f"NO MATCH sim={sim:.2f} < {THRESHOLD}")

        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    cap.release(); cv2.destroyAllWindows()

if __name__ == "__main__":
    main()
PY

