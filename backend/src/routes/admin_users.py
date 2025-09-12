from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field
from typing import Optional, List
from ..services.mongo import get_db
from bson.objectid import ObjectId

router = APIRouter(prefix="/admin", tags=["admin"])

class UserIn(BaseModel):
    name: str
    employee_id: str
    status: Optional[str] = "active"
    consent_signed: Optional[bool] = False
    age: Optional[int] = None

class UserOut(UserIn):
    id: str = Field(..., alias="_id")
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

@router.get("/users", response_model=List[UserOut])
def list_users(skip: int = 0, limit: int = 100):
    db = get_db()
    docs = list(db["users"].find().skip(skip).limit(limit))
    for d in docs:
        # ensure schema mapping: _id remains _id string
        pass
    return docs

@router.get("/users/{user_id}", response_model=UserOut)
def get_user(user_id: str):
    db = get_db()
    u = db["users"].find_one({"_id": user_id})
    if not u:
        raise HTTPException(status_code=404, detail="user not found")
    return u

@router.post("/users", response_model=UserOut)
def create_user(payload: UserIn):
    db = get_db()
    doc = payload.dict()
    # create timestamps
    from datetime import datetime
    doc["created_at"] = datetime.utcnow().isoformat()
    doc["updated_at"] = doc["created_at"]
    # ensure unique employee_id
    existing = db["users"].find_one({"employee_id": doc["employee_id"]})
    if existing:
        raise HTTPException(status_code=400, detail="employee_id exists")
    res = db["users"].insert_one(doc)
    doc["_id"] = str(res.inserted_id)
    return doc

@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(user_id: str, payload: UserIn):
    db = get_db()
    doc = payload.dict()
    doc["updated_at"] = __import__("datetime").datetime.utcnow().isoformat()
    res = db["users"].update_one({"_id": user_id}, {"$set": doc})
    if res.matched_count == 0:
        raise HTTPException(status_code=404, detail="user not found")
    u = db["users"].find_one({"_id": user_id})
    return u

@router.delete("/users/{user_id}")
def delete_user(user_id: str):
    db = get_db()
    res = db["users"].delete_one({"_id": user_id})
    if res.deleted_count == 0:
        raise HTTPException(status_code=404, detail="user not found")
    # also delete embeddings
    db["embeddings"].delete_many({"user_id": user_id})
    return {"deleted": True}
