import requests, base64, numpy as np, os, sys
from nacl.signing import VerifyKey
from nacl.exceptions import BadSignatureError

API_URL = os.getenv("API_URL", "http://localhost:8000")
API_KEY = os.getenv("API_KEY", "super_edge_key_dev")
BUNDLE_PATH = os.getenv("BUNDLE_PATH", "./gallery_bundle.npz")

def b64u_decode(s: str) -> bytes:
    pad = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s + pad)

def main():
    url = f"{API_URL}/gallery/download"
    headers = {"X-API-Key": API_KEY}
    r = requests.get(url, headers=headers, stream=True, timeout=30)
    r.raise_for_status()

    sig_b64u = r.headers.get("X-Bundle-Signature")
    pk_b64u = r.headers.get("X-Public-Key")
    if not sig_b64u or not pk_b64u:
        print("Faltan headers de firma/clave pública", file=sys.stderr)
        sys.exit(1)

    bundle_bytes = r.content
    signature = b64u_decode(sig_b64u)
    pubkey = b64u_decode(pk_b64u)

    try:
        vk = VerifyKey(pubkey)
        vk.verify(bundle_bytes, signature)
        print("Firma VERIFICADA. Guardando bundle…")
    except BadSignatureError:
        print("Firma INVÁLIDA. Abortando.", file=sys.stderr)
        sys.exit(2)

    with open(BUNDLE_PATH, "wb") as f:
        f.write(bundle_bytes)
    print(f"Bundle guardado en {BUNDLE_PATH}")

    with np.load(BUNDLE_PATH) as npz:
        embs = npz["embeddings"]; ids = npz["user_ids"]
        print("Embeddings:", embs.shape, "Usuarios:", len(ids))

if __name__ == "__main__":
    main()

