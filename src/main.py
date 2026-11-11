import sys
import os
import random

try:
    sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
except Exception:
    pass

from postgres_service import PostgresService
from mongo_service import MongoService
from redis_service import RedisTrackingCacheService
from graph_service import PostalLogisticsGraphService
from generate_data import generate_dataset, seed_both_databases
from benchmark import BenchmarkRunner


def run_pipeline(num_parcels: int = 5000, seed: int = 42, skip_seed_if_filled: bool = False):
    print("Лабораторна робота №2: NoSQL та реляційні бази даних")

    pg = PostgresService()
    mongo = MongoService()
    redis_svc = RedisTrackingCacheService()
    graph_svc = PostalLogisticsGraphService()

    print("\nПідключення до баз даних:")
    pg_conn = pg.connect()
    print("PostgreSQL: підключено")

    mongo_db = mongo.connect()
    print("MongoDB: підключено")

    redis_cli = redis_svc.connect()
    print("Redis: підключено")

    print(f"\nПеревірка наявності {num_parcels} посилок:")
    parcels_data = generate_dataset(num_parcels=num_parcels, seed=seed)
    
    need_seed = True
    if skip_seed_if_filled:
        with pg.connect().cursor() as cur:
            cur.execute("SELECT count(*) FROM nosql_cmp_parcels;")
            pg_cnt = cur.fetchone()[0]
        mongo_cnt = mongo.connect().parcels.count_documents({})
        if pg_cnt >= num_parcels and mongo_cnt >= num_parcels:
            print(f"Дані знайдено: SQL={pg_cnt}, Mongo={mongo_cnt}")
            need_seed = False

    if need_seed:
        seed_both_databases(parcels_data, pg, mongo, batch_size=1000)

    sample_tns = [p["tracking_number"] for p in random.Random(1).sample(parcels_data, min(1000, len(parcels_data)))]
    sample_senders = list({p["sender_id"] for p in random.Random(2).sample(parcels_data, min(1000, len(parcels_data)))})

    print("\nБазові та агрегаційні запити:")
    test_tn = sample_tns[0]
    print(f"Посилка: {test_tn}")
    pg_doc = pg.get_parcel_by_tracking_number(test_tn)
    mongo_doc = mongo.get_parcel_by_tracking_number(test_tn)
    print(f"PostgreSQL: {pg_doc['tracking_number']}, статус: {pg_doc['status']}, позицій: {len(pg_doc['items'])}, подій: {len(pg_doc['tracking_events'])}")
    print(f"MongoDB:    {mongo_doc['tracking_number']}, статус: {mongo_doc['status']}, позицій: {len(mongo_doc['items'])}, подій: {len(mongo_doc['tracking_events'])}")

    pg_aggs = pg.aggregate_revenue_by_branch()[:3]
    mongo_aggs = mongo.aggregate_revenue_by_branch()[:3]
    print(f"Агрегація PostgreSQL: {pg_aggs}")
    print(f"Агрегація MongoDB:    {mongo_aggs}")

    print("\nПеревірка Redis та графової моделі:")
    redis_svc.set_cached_waybill(test_tn, mongo_doc, ttl_seconds=300)
    cached = redis_svc.get_cached_waybill(test_tn)
    print(f"Redis кеш: {cached['tracking_number']}, вага {cached['weight_kg']} кг")

    client_ip = "192.168.1.105"
    print(f"Rate limiter 1: {redis_svc.check_rate_limit(client_ip, limit=5)}")
    print(f"Rate limiter 2: {redis_svc.check_rate_limit(client_ip, limit=5)}")

    fastest = graph_svc.find_fastest_route_dijkstra("BR_LVIV_04", "BR_ODESA_10")
    print(f"Найшвидший маршрут: {' -> '.join(fastest['fastest_path'])}, час: {fastest['total_transit_hours']} год, відстань: {fastest['total_distance_km']} км")

    try:
        from neo4j_service import Neo4jService
        neo = Neo4jService()
        direct = neo.direct_routes("HUB_KYIV")
        if direct:
            print(f"Neo4j: прямих рейсів з Києва знайдено {len(direct)}")
        neo.close()
    except Exception:
        pass

    print("\nЗапуск бенчмарку:")
    runner = BenchmarkRunner(pg, mongo, redis_svc)
    runner.run_all_benchmarks(sample_tns, sample_senders)

    print("\nВсі тести виконано успішно.")


if __name__ == "__main__":
    run_pipeline(num_parcels=5000, seed=42, skip_seed_if_filled=True)
