from insightface.app import FaceAnalysis
import numpy as np

class Detector:
    def __init__(self, providers=None):
        self.app = FaceAnalysis(name="buffalo_l")
        self.app.prepare(ctx_id=0 if providers is None else -1)

    def detect(self, bgr):
        # retorna lista de dicts con bbox y kps
        faces = self.app.get(bgr)
        return faces

