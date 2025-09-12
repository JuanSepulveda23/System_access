import numpy as np

class Embedder:
    # usando el embedding que da FaceAnalysis (arcface)
    def to_vec(self, face):
        return face.normed_embedding.astype(np.float32)

