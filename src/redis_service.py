import json
import os
import time
import redis

try:
    import fakeredis
except ImportError:
    fakeredis = None


class RedisTrackingCacheService:
    def __init__(self, host=None, port=None, db=0, force_fake=False):
        self.host = host or os.environ.get("REDIS_HOST", "127.0.0.1")
        self.port = int(port or os.environ.get("REDIS_PORT", "6379"))
        self.db_num = db
        self.force_fake = force_fake
        self.client = None
        self.is_fake = False

    def connect(self):
        if self.client is not None:
            return self.client

        if not self.force_fake:
            try:
                r = redis.Redis(
                    host=self.host,
                    port=self.port,
                    db=self.db_num,
                    socket_timeout=1.0,
                    socket_connect_timeout=0.5,
                    decode_responses=True,
                    protocol=2
                )
                r.ping()
                self.client = r
                self.is_fake = False
                return self.client
            except (redis.ConnectionError, redis.TimeoutError, Exception):
                pass

        if fakeredis:
            self.client = fakeredis.FakeStrictRedis(decode_responses=True)
            self.is_fake = True
            return self.client
        else:
            raise RuntimeError("Redis недоступний, а fakeredis не встановлений!")

    def get_cached_waybill(self, tracking_number: str) -> dict:
        r = self.connect()
        key = f"postal:cache:waybill:{tracking_number}:v1"
        data = r.get(key)
        if data:
            return json.loads(data)
        return None

    def set_cached_waybill(self, tracking_number: str, waybill_data: dict, ttl_seconds: int = 300):
        r = self.connect()
        key = f"postal:cache:waybill:{tracking_number}:v1"
        r.setex(key, ttl_seconds, json.dumps(waybill_data, default=str))

    def invalidate_cached_waybill(self, tracking_number: str):
        r = self.connect()
        key = f"postal:cache:waybill:{tracking_number}:v1"
        r.delete(key)

    def set_live_status(self, tracking_number: str, status: str, current_branch_id: int, updated_at: str):
        r = self.connect()
        key = f"postal:live:{tracking_number}"
        r.hset(key, mapping={
            "status": status,
            "current_branch_id": str(current_branch_id),
            "updated_at": updated_at
        })
        r.expire(key, 86400)

    def get_live_status(self, tracking_number: str) -> dict:
        r = self.connect()
        key = f"postal:live:{tracking_number}"
        return r.hgetall(key)

    def push_timeline_event(self, tracking_number: str, event_text: str, max_events: int = 10):
        r = self.connect()
        key = f"postal:timeline:{tracking_number}"
        r.lpush(key, event_text)
        r.ltrim(key, 0, max_events - 1)

    def get_timeline_events(self, tracking_number: str) -> list:
        r = self.connect()
        key = f"postal:timeline:{tracking_number}"
        return r.lrange(key, 0, -1)

    def add_parcel_to_branch_queue(self, branch_id: int, tracking_number: str):
        r = self.connect()
        key = f"postal:branch:{branch_id}:incoming"
        r.sadd(key, tracking_number)

    def remove_parcel_from_branch_queue(self, branch_id: int, tracking_number: str):
        r = self.connect()
        key = f"postal:branch:{branch_id}:incoming"
        r.srem(key, tracking_number)

    def get_branch_queue_count(self, branch_id: int) -> int:
        r = self.connect()
        key = f"postal:branch:{branch_id}:incoming"
        return r.scard(key)

    def increment_branch_load(self, branch_id: int, processed_parcels: int = 1):
        r = self.connect()
        key = "postal:branch:activity_leaderboard"
        r.zincrby(key, processed_parcels, f"branch:{branch_id}")

    def get_top_busy_branches(self, limit: int = 5) -> list:
        r = self.connect()
        key = "postal:branch:activity_leaderboard"
        return r.zrevrange(key, 0, limit - 1, withscores=True)

    def check_rate_limit(self, client_identifier: str, limit: int = 100, window_seconds: int = 60) -> bool:
        r = self.connect()
        current_window = int(time.time() // window_seconds)
        key = f"postal:ratelimit:{client_identifier}:{current_window}"
        
        current_count = r.incr(key)
        if current_count == 1:
            r.expire(key, window_seconds + 5)
        
        return current_count <= limit

    def flush_test_keys(self):
        r = self.connect()
        keys = r.keys("postal:*")
        if keys:
            r.delete(*keys)
