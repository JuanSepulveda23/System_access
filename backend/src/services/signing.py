import os
from nacl import signing
from nacl.encoding import RawEncoder
from ..utils.fs import ensure_dir
from ..utils.base64u import b64u_encode

SIGNING_DIR = os.getenv("SIGNING_DIR", "./signing")
PUBKEY_FILE = os.path.join(SIGNING_DIR, "ed25519.pub")
SECKEY_FILE = os.path.join(SIGNING_DIR, "ed25519.sec")

def _load_or_create_keypair():
    ensure_dir(SIGNING_DIR)
    if os.path.exists(SECKEY_FILE) and os.path.exists(PUBKEY_FILE):
        with open(SECKEY_FILE, "rb") as f:
            sk_bytes = f.read()
        signer = signing.SigningKey(sk_bytes)
        return signer
    signer = signing.SigningKey.generate()
    with open(SECKEY_FILE, "wb") as f:
        f.write(signer.encode(encoder=RawEncoder))
    with open(PUBKEY_FILE, "wb") as f:
        f.write(signer.verify_key.encode(encoder=RawEncoder))
    return signer

_signer = None

def get_signer():
    global _signer
    if _signer is None:
        _signer = _load_or_create_keypair()
    return _signer

def get_public_key_b64u() -> str:
    signer = get_signer()
    pk = signer.verify_key.encode(encoder=RawEncoder)
    return b64u_encode(pk)

def sign_bytes(data: bytes) -> bytes:
    signer = get_signer()
    signed = signer.sign(data, encoder=RawEncoder)
    return signed.signature  # 64 bytes

