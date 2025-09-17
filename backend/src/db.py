from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase
import pymongo
import os

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_USER = os.getenv("DB_USER", "app")
DB_PASSWORD = os.getenv("DB_PASSWORD", "app")
DB_NAME = os.getenv("DB_NAME", "access")

DATABASE_URL = f"postgresql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)

class Base(DeclarativeBase):
    pass

def get_db():
    mongo_uri = os.getenv("MONGO_URI", "mongodb://localhost:27017")  # Asegúrate de que el URI es correcto
    client = pymongo.MongoClient(mongo_uri)  # Establece la conexión
    db = client[os.getenv("MONGO_DB_NAME", "access_mongo")]  # Nombre de la base de datos

    # Verifica si la conexión fue exitosa
    try:
        # Intentar acceder a la base de datos (esto asegurará que la conexión sea exitosa)
        client.admin.command('ping')
        print("Conexión a MongoDB exitosa!")
    except pymongo.errors.ConnectionFailure:
        print("Error al conectar a MongoDB. Verifique la configuración.")
        raise HTTPException(status_code=500, detail="Error de conexión a MongoDB.")
    
    return db

