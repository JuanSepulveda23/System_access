from fastapi import APIRouter, Response, Depends
from ..services.gallery import build_gallery_bundle
from ..schemas import BundleMeta
from ..security import api_key_guard
from ..services.mongo import get_db

router = APIRouter(prefix="/gallery", tags=["gallery"])

@router.get("/signed-bundle", response_model=BundleMeta, dependencies=[Depends(api_key_guard)])
def get_signed_bundle_meta():
    db = get_db()
    bundle_bytes, meta = build_gallery_bundle(db)
    # store in-memory if needed (original code used request_store)
    return meta

@router.get("/download", dependencies=[Depends(api_key_guard)])
def download_bundle():
    db = get_db()
    bundle_bytes, meta = build_gallery_bundle(db)
    headers = {
        "X-Bundle-Name": meta["bundle_name"],
        "X-Bundle-Signature": meta["signature_b64u"],
        "X-Public-Key": meta["public_key_b64u"],
        "X-Count": str(meta["count_embeddings"]),
        "X-Dim": str(meta["dim"]),
        "X-Version": str(meta["version"]),
    }
    return Response(content=bundle_bytes, media_type="application/octet-stream", headers=headers)

