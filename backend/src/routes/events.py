from fastapi import APIRouter
from ..services.mongo import get_db
from ..schemas import AccessEventIn, AccessEventOut
import __main__

router = APIRouter(prefix="/events", tags=["events"])

@router.post("", response_model=AccessEventOut)
def post_event(payload: AccessEventIn):
    db = get_db()
    evdoc = {
        "_id": str(__import__("uuid").uuid4()),
        "user_id": payload.user_id,
        "timestamp": __import__("datetime").datetime.utcnow().isoformat(),
        "result": payload.result,
        "score": float(payload.score) if payload.score is not None else None,
        "device_id": payload.device_id
    }
    db["access_events"].insert_one(evdoc)
    # Normalize output to match AccessEventOut
    return evdoc

