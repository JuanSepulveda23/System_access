import numpy as np, faiss, json, os, sys

BUNDLE_PATH = os.getenv("BUNDLE_PATH", "./gallery_bundle.npz")
INDEX_PATH  = os.getenv("INDEX_PATH",  "./gallery.index")
MAP_PATH    = os.getenv("MAP_PATH",    "./ids.json")

def main():
    if not os.path.exists(BUNDLE_PATH):
        print(f"No existe {BUNDLE_PATH}. Corre el sync_agent primero.", file=sys.stderr)
        sys.exit(1)
    with np.load(BUNDLE_PATH) as npz:
        X = npz["embeddings"]
        ids = [str(i) for i in npz["user_ids"].tolist()]

    if X.size == 0:
        print("Bundle vacío. Nada que indexar.")
        sys.exit(0)

    d = X.shape[1]
    index = faiss.IndexHNSWFlat(d, 32)
    index.hnsw.efConstruction = 80
    index.hnsw.efSearch = 64
    index.add(X.astype("float32"))
    faiss.write_index(index, INDEX_PATH)
    with open(MAP_PATH, "w") as f:
        json.dump(ids, f)
    print(f"Índice guardado en {INDEX_PATH} con {len(ids)} vectores.")

if __name__ == "__main__":
    main()
PY

