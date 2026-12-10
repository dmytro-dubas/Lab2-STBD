import os
from datetime import datetime, timezone
import pymongo
from pymongo import MongoClient, ASCENDING, DESCENDING
from pymongo.errors import ServerSelectionTimeoutError

try:
    import mongomock
except ImportError:
    mongomock = None


class MongoService:
    def __init__(self, uri=None, db_name=None, force_mock=False):
        self.uri = uri or os.environ.get("MONGO_URI", "mongodb://127.0.0.1:27017")
        self.db_name = db_name or os.environ.get("MONGO_DB", "postal_nosql_db")
        self.force_mock = force_mock
        self.client = None
        self.db = None
        self.is_mock = False

    def connect(self):
        if self.db is not None:
            return self.db

        if not self.force_mock:
            try:
                # Спроба з'єднання з реальним сервером MongoDB (короткий таймаут для детекції)
                real_client = MongoClient(self.uri, serverSelectionTimeoutMS=1500)
                # Перевірка пінгу
                real_client.admin.command('ping')
                self.client = real_client
                self.db = self.client[self.db_name]
                self.is_mock = False
                return self.db
            except (ServerSelectionTimeoutError, Exception):
                pass

        # Якщо реальний сервер ще завантажується або недоступний — підключаємо mongomock
        if mongomock:
            self.client = mongomock.MongoClient()
            self.db = self.client[self.db_name]
            self.is_mock = True
            return self.db
        else:
            raise RuntimeError("MongoDB недоступна, а бібліотека mongomock не встановлена!")

    def init_indexes(self):
        db = self.connect()
        coll = db.parcels

        # 1. Унікальний індекс ТТН
        coll.create_index([("tracking_number", ASCENDING)], unique=True, name="idx_tn_unique")

        # 2. ESR Складений індекс для вибірки відправника
        coll.create_index([("sender_id", ASCENDING), ("created_at", DESCENDING)], name="idx_sender_created")

        # 3. ESR Складений індекс для вибірки одержувача
        coll.create_index([("recipient_id", ASCENDING), ("created_at", DESCENDING)], name="idx_recipient_created")

        # 4. Складений індекс за статусом та часом оновлення
        coll.create_index([("status", ASCENDING), ("updated_at", DESCENDING)], name="idx_status_updated")

        # 5. Складений індекс за відділенням доставки
        coll.create_index([("destination_branch_id", ASCENDING), ("status", ASCENDING)], name="idx_dest_status")

        # 6. Мультиключовий індекс за історією статусів
        coll.create_index([("tracking_events.status", ASCENDING), ("tracking_events.event_time", DESCENDING)], name="idx_events_status_time")

    def get_parcel_by_tracking_number(self, tracking_number: str) -> dict:
        db = self.connect()
        doc = db.parcels.find_one({"tracking_number": tracking_number})
        if doc and "_id" in doc:
            doc["_id"] = str(doc["_id"])
        return doc

    def insert_parcel_aggregate(self, parcel_data: dict) -> str:
        db = self.connect()
        doc = dict(parcel_data)
        if "version" not in doc:
            doc["version"] = 1
        res = db.parcels.insert_one(doc)
        return str(res.inserted_id)

    def insert_parcels_batch(self, parcels_list: list):
        db = self.connect()
        return db.parcels.insert_many(parcels_list, ordered=False)

    def add_tracking_event_with_lock(self, tracking_number: str, new_status: str, branch_id: int, note: str) -> bool:
        db = self.connect()
        now = datetime.now(timezone.utc)
        event = {
            "status": new_status,
            "branch_id": branch_id,
            "employee_id": None,
            "event_time": now,
            "note": note
        }
        res = db.parcels.update_one(
            {
                "tracking_number": tracking_number,
                "status": {"$ne": new_status}
            },
            {
                "$set": {
                    "status": new_status,
                    "updated_at": now
                },
                "$inc": {"version": 1},
                "$push": {"tracking_events": event}
            }
        )
        return res.modified_count > 0

    def get_sender_parcels_page(self, sender_id: int, limit: int = 20) -> list:
        db = self.connect()
        cursor = db.parcels.find(
            {"sender_id": sender_id},
            {"tracking_number": 1, "status": 1, "created_at": 1, "financials": 1}
        ).sort("created_at", DESCENDING).limit(limit)
        
        results = []
        for doc in cursor:
            if "_id" in doc:
                doc["_id"] = str(doc["_id"])
            results.append(doc)
        return results

    def aggregate_revenue_by_branch(self) -> list:
        db = self.connect()
        pipeline = [
            {"$match": {"financials.is_paid": True}},
            {"$group": {
                "_id": {
                    "branch_id": "$destination_branch_id",
                    "status": "$status"
                },
                "total_revenue": {"$sum": "$financials.delivery_cost"},
                "total_parcels": {"$sum": 1},
                "avg_weight": {"$avg": "$weight_kg"}
            }},
            {"$sort": {"total_revenue": -1}}
        ]
        res = list(db.parcels.aggregate(pipeline))
        formatted = []
        for r in res:
            formatted.append({
                "branch_id": r["_id"]["branch_id"],
                "status": r["_id"]["status"],
                "total_revenue": float(r["total_revenue"]),
                "total_parcels": r["total_parcels"],
                "avg_weight": round(float(r["avg_weight"]), 3)
            })
        return formatted

    def clear_collection(self):
        db = self.connect()
        db.parcels.delete_many({})
