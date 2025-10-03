import os
from pymongo import MongoClient
from typing import Optional

MONGO_URI = os.environ.get("MONGO_URI", "mongodb://root:123@localhost:27017/access_mongo?authSource=admin")
MONGO_DB_NAME = os.environ.get("MONGO_DB_NAME", "access_mongo")



_client = None

def test_mongo_connection():
    try:
        db = get_db()
        # Perform a simple query to test if it's connected
        db.command('ping')
        print("MongoDB connected successfully!")
    except Exception as e:
        print(f"Error connecting to MongoDB: {e}")

def get_mongo_client() -> MongoClient:
    global _client
    if _client is None:
        _client = MongoClient(MONGO_URI)
    return _client

def get_db():
    client = get_mongo_client()
    return client[MONGO_DB_NAME]
