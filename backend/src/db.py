import os
from fastapi import HTTPException
import pymongo
from pymongo.errors import PyMongoError


MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB_NAME = os.getenv("MONGO_DB_NAME", "access_mongo")
MONGO_CONNECT_TIMEOUT_MS = int(os.getenv("MONGO_CONNECT_TIMEOUT_MS", "2000"))

_client: pymongo.MongoClient | None = None

def get_mongo_client() -> pymongo.MongoClient:
    global _client
    if _client is None:
        # deja que pymongo use el DNS/replica-set uri si lo necesitas en producción
        _client = pymongo.MongoClient(MONGO_URI, serverSelectionTimeoutMS=MONGO_CONNECT_TIMEOUT_MS)
    return _client

def get_db():
    """
    Devuelve la instancia de la base de datos (pymongo.Database).
    Lanza HTTPException(500) si falla la conexión a Mongo (útil en FastAPI).
    """
    client = get_mongo_client()
    try:
        # Ping para verificar la conexión en startup/request-time
        client.admin.command('ping')
    except PyMongoError as e:
        # Aquí usamos HTTPException para propagar el error al caller HTTP
        raise HTTPException(status_code=500, detail=f"Error de conexión a MongoDB: {e}")
    return client[MONGO_DB_NAME]

