import faiss, numpy as np, os, json

class Verifier:
    def __init__(self, dim=512, store_path="gallery.index", map_path="ids.json"):
        self.dim = dim
        self.index = faiss.IndexHNSWFlat(dim, 32)
        self.index.hnsw.efSearch = 64
        self.index.hnsw.efConstruction = 80
        self.store_path, self.map_path = store_path, map_path
        self.ids = []
        if os.path.exists(store_path):
            faiss.read_index(store_path, self.index)
        if os.path.exists(map_path):
            self.ids = json.load(open(map_path))

    def save(self):
        faiss.write_index(self.index, self.store_path)
        json.dump(self.ids, open(self.map_path,"w"))

    def add(self, user_id, vec):
        self.index.add(vec[np.newaxis, :])
        self.ids.append(user_id)
        self.save()

    def search(self, vec, k=3):
        D, I = self.index.search(vec[np.newaxis,:], k)
        return [(self.ids[i], float(D[0][j])) for j,i in enumerate(I[0]) if i!=-1]

