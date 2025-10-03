// init-mongo.js
db = db.getSiblingDB('access_mongo'); // Selecciona la DB
db.createCollection('users');
db.createCollection('embeddings');

