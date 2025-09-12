import numpy as np

class Liveness:
    def check(self, face) -> bool:
        # Placeholder: usa score de calidad/pose para filtrar impresiones planas
        # (ej: |yaw|<35°, size bbox mínima, score > umbral)
        bbox = face.bbox
        w = bbox[2] - bbox[0]
        h = bbox[3] - bbox[1]
        area = w*h
        return area > 10_000  # heurística simple para beta

