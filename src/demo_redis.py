import sys
import time
import json
from redis_service import RedisTrackingCacheService

try:
    sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
except Exception:
    pass


def demo_redis_key_value():
    print("Демонстрація Redis")

    redis_svc = RedisTrackingCacheService()
    redis_client = redis_svc.connect()
    mode = "fakeredis" if redis_svc.is_fake else "Redis Native 6379"
    print(f"Підключено до Redis: {mode}\n")

    redis_svc.flush_test_keys()

    print("1. Cache-Aside патерн та TTL:")
    test_tn = "TN10042026UA"
    dummy_db_waybill = {
        "tracking_number": test_tn,
        "sender": "Олексій Федорус",
        "recipient": "Дмитро Дубас",
        "status": "IN_TRANSIT",
        "current_branch": "Відділення 1, Київ",
        "weight_kg": 2.45,
        "cost_uah": 120.00
    }

    t0 = time.perf_counter()
    cached_data = redis_svc.get_cached_waybill(test_tn)
    miss_time = (time.perf_counter() - t0) * 1000

    if cached_data is None:
        redis_svc.set_cached_waybill(test_tn, dummy_db_waybill, ttl_seconds=60)
        print(f"  Запит 1, промах кешу: дані збережено в кеш, TTL 60с. Час: {miss_time:.3f} мс")

    t1 = time.perf_counter()
    hit_data = redis_svc.get_cached_waybill(test_tn)
    hit_time = (time.perf_counter() - t1) * 1000
    print(f"  Запит 2, знайдено в кеші: прочитано за {hit_time:.3f} мс")
    print(f"  ТТН={hit_data['tracking_number']}, статус='{hit_data['status']}', відділення='{hit_data['current_branch']}'")
    if hit_time > 0:
        speedup = miss_time / hit_time
        print(f"  Прискорення: у {speedup:.1f} разів швидше за читання з диску")

    print("\n2. Інвалідація кешу при оновленні:")
    dummy_db_waybill["status"] = "ARRIVED_AT_DESTINATION"
    redis_svc.invalidate_cached_waybill(test_tn)
    check_again = redis_svc.get_cached_waybill(test_tn)
    print(f"  Кеш інвалідовано. Повторна перевірка: {check_again}")

    print("\n3. Rate Limiting запитів:")
    test_ip = "194.44.112.5"
    print(f"  Ліміт: до 4 запитів на 5 секунд для IP {test_ip}")
    for req_idx in range(1, 7):
        allowed = redis_svc.check_rate_limit(test_ip, limit=4, window_seconds=5)
        status_str = "Дозволено, 200 OK" if allowed else "Відхилено, 429 Too Many Requests"
        print(f"    Запит #{req_idx}: {status_str}")

    print("\n4. Рейтинг навантаження відділень через ZSet:")
    redis_svc.increment_branch_load(1, 1)
    redis_svc.increment_branch_load(4, 3)
    redis_svc.increment_branch_load(10, 2)

    top_branches = redis_svc.get_top_busy_branches(limit=3)
    for rank, (b_id, score) in enumerate(top_branches, 1):
        print(f"    #{rank}: {b_id} -> {int(score)} посилок")

    print("\nДемонстрацію Redis завершено.")


if __name__ == "__main__":
    demo_redis_key_value()
