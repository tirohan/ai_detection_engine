db = db.getSiblingDB('car_ai');

db.users.createIndex({ "email": 1 }, { unique: true });
db.inspections.createIndex({ "created_by": 1 });
db.inspections.createIndex({ "created_at": 1 });
db.inspections.createIndex({ "vin": 1 });
db.inspections.createIndex({ "vin": 1, "created_at": -1 });

print("Database initialized with indexes");