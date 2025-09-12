import cv2, time
from loguru import logger
from detect import Detector
from liveness import Liveness
from embed import Embedder
from verify import Verifier

THRESHOLD = 0.35  # similitud coseno ~ aproximado (ajustar en sitio)

def cos_sim(a,b):
    return float((a@b) / ( (a**2).sum()**0.5 * (b**2).sum()**0.5 ))

def run():
    det = Detector()
    liv = Liveness()
    emb = Embedder()
    ver = Verifier(dim=512)

    cap = cv2.VideoCapture(0)
    assert cap.isOpened(), "No se pudo abrir la cámara"

    logger.info("Edge pipeline iniciado")
    while True:
        ok, frame = cap.read()
        if not ok: break
        faces = det.detect(frame)
        for f in faces:
            if not liv.check(f): 
                logger.info("Liveness falló"); continue
            vec = emb.to_vec(f)
            matches = ver.search(vec, k=3)
            # convierte distancia a similitud: asumimos embeddings normalizados
            best_id, best_score = None, -1.0
            for uid, dist in matches:
                # si el índice está en L2, puedes aproximar similitud  ~ 1 - dist/2 (heurística)
                sim = 1 - (dist/2.0)
                if sim > best_score:
                    best_id, best_score = uid, sim

            if best_id and best_score >= THRESHOLD:
                logger.success(f"ACCESO: user={best_id} sim={best_score:.2f}")
                # TODO: activar relé/torniquete
            else:
                logger.warning("NO MATCH → flujo visitante")
        if cv2.waitKey(1) & 0xFF == ord('q'): break

    cap.release()
    cv2.destroyAllWindows()

if __name__ == "__main__":
    run()

