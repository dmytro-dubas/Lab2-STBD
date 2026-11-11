import os
import sys
import time
import json
import random
import statistics
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor

try:
    sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
except Exception:
    pass

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from postgres_service import PostgresService
from mongo_service import MongoService
from redis_service import RedisTrackingCacheService
from generate_data import generate_dataset, seed_both_databases


class BenchmarkRunner:
    def __init__(self, pg_service, mongo_service, redis_service):
        self.pg = pg_service
        self.mongo = mongo_service
        self.redis = redis_service
        self.results = {}

    def measure_operations(self, name: str, func, iterations: int = 300, warmup: int = 30):
        for _ in range(warmup):
            func()

        latencies_ms = []
        t_start = time.perf_counter()
        for _ in range(iterations):
            op_start = time.perf_counter()
            func()
            op_end = time.perf_counter()
            latencies_ms.append((op_end - op_start) * 1000.0)
        t_total = time.perf_counter() - t_start

        latencies_ms.sort()
        med = statistics.median(latencies_ms)
        p95 = latencies_ms[int(len(latencies_ms) * 0.95)]
        p99 = latencies_ms[int(len(latencies_ms) * 0.99)]
        avg = statistics.mean(latencies_ms)
        throughput = iterations / t_total if t_total > 0 else 0

        return {
            "name": name,
            "iterations": iterations,
            "total_time_sec": round(t_total, 3),
            "throughput_ops_sec": round(throughput, 1),
            "median_ms": round(med, 3),
            "p95_ms": round(p95, 3),
            "p99_ms": round(p99, 3),
            "avg_ms": round(avg, 3),
            "min_ms": round(min(latencies_ms), 3),
            "max_ms": round(max(latencies_ms), 3)
        }

    def measure_concurrent(self, name: str, make_func, workers: int = 8, ops_per_worker: int = 250):
        def worker(_w):
            f = make_func()
            local_lat = []
            for _ in range(ops_per_worker):
                t0 = time.perf_counter()
                f()
                t1 = time.perf_counter()
                local_lat.append((t1 - t0) * 1000.0)
            return local_lat

        lat = []
        t_start = time.perf_counter()
        with ThreadPoolExecutor(max_workers=workers) as executor:
            for part in executor.map(worker, range(workers)):
                lat.extend(part)
        t_total = time.perf_counter() - t_start

        lat.sort()
        n = len(lat)
        return {
            "name": name,
            "iterations": n,
            "workers": workers,
            "total_time_sec": round(t_total, 3),
            "throughput_ops_sec": round(n / t_total, 1) if t_total > 0 else 0,
            "median_ms": round(statistics.median(lat), 3),
            "p95_ms": round(lat[int(n * 0.95)], 3),
            "p99_ms": round(lat[int(n * 0.99)], 3),
            "avg_ms": round(statistics.mean(lat), 3),
            "min_ms": round(lat[0], 3),
            "max_ms": round(lat[-1], 3)
        }

    def cache_aside_read(self, tn: str):
        doc = self.redis.get_cached_waybill(tn)
        if doc is None:
            doc = self.mongo.get_parcel_by_tracking_number(tn)
            if doc:
                self.redis.set_cached_waybill(tn, doc, ttl_seconds=600)
        return doc

    def run_all_benchmarks(self, sample_tracking_numbers: list, sample_sender_ids: list):
        print("\nТестування продуктивності")
        m_mode = "mongomock" if self.mongo.is_mock else "MongoDB Community"
        r_mode = "fakeredis" if self.redis.is_fake else "Redis Native 6379"
        print(f"Режим підключення: PostgreSQL 17, {m_mode}, {r_mode}")

        print("\nСценарій 1: Point Read повної ТТН...")
        for tn in sample_tracking_numbers[:50]:
            doc = self.mongo.get_parcel_by_tracking_number(tn)
            if doc:
                self.redis.set_cached_waybill(tn, doc, ttl_seconds=600)

        rnd_s1 = random.Random(42)
        s1_tns = [rnd_s1.choice(sample_tracking_numbers) for _ in range(550)]
        s1_redis_tns = [rnd_s1.choice(sample_tracking_numbers[:50]) for _ in range(550)]

        pg_idx = 0
        def run_pg_point_read():
            nonlocal pg_idx
            tn = s1_tns[pg_idx % len(s1_tns)]
            pg_idx += 1
            return self.pg.get_parcel_by_tracking_number(tn)

        mongo_idx = 0
        def run_mongo_point_read():
            nonlocal mongo_idx
            tn = s1_tns[mongo_idx % len(s1_tns)]
            mongo_idx += 1
            return self.mongo.get_parcel_by_tracking_number(tn)

        redis_idx = 0
        def run_redis_point_read():
            nonlocal redis_idx
            tn = s1_redis_tns[redis_idx % len(s1_redis_tns)]
            redis_idx += 1
            return self.redis.get_cached_waybill(tn)

        res_pg_read = self.measure_operations("PostgreSQL 4-Table JOIN", run_pg_point_read, iterations=500, warmup=50)
        res_mongo_read = self.measure_operations("MongoDB Document Read", run_mongo_point_read, iterations=500, warmup=50)
        res_redis_read = self.measure_operations("Redis Key-Value Cache", run_redis_point_read, iterations=500, warmup=50)

        self.results["scenario_1_point_read"] = {
            "PostgreSQL": res_pg_read,
            "MongoDB": res_mongo_read,
            "Redis": res_redis_read
        }

        print("Сценарій 2: Атомарне оновлення статусу та подія трекінгу...")
        statuses = ["ACCEPTED_AT_BRANCH", "IN_TRANSIT", "ARRIVED_AT_DESTINATION", "OUT_FOR_DELIVERY"]
        rnd_s2 = random.Random(101)
        s2_tns = rnd_s2.sample(sample_tracking_numbers, min(220, len(sample_tracking_numbers)))
        s2_ops = [
            (tn, rnd_s2.choice(statuses), rnd_s2.randint(1, 20), f"Оновлення #{i}")
            for i, tn in enumerate(s2_tns)
        ]

        pg_upd_idx = 0
        def run_pg_update():
            nonlocal pg_upd_idx
            tn, st, br, note = s2_ops[pg_upd_idx % len(s2_ops)]
            pg_upd_idx += 1
            return self.pg.add_tracking_event_with_lock(tn, st, branch_id=br, note=note)

        mongo_upd_idx = 0
        def run_mongo_update():
            nonlocal mongo_upd_idx
            tn, st, br, note = s2_ops[mongo_upd_idx % len(s2_ops)]
            mongo_upd_idx += 1
            return self.mongo.add_tracking_event_with_lock(tn, st, branch_id=br, note=note)

        res_pg_update = self.measure_operations("PostgreSQL CTE Atomic", run_pg_update, iterations=200, warmup=20)
        res_mongo_update = self.measure_operations("MongoDB $set+$push", run_mongo_update, iterations=200, warmup=20)

        self.results["scenario_2_atomic_update"] = {
            "PostgreSQL": res_pg_update,
            "MongoDB": res_mongo_update
        }

        print("Сценарій 3: Аналітична агрегація виручки за відділеннями...")

        def run_pg_agg():
            return self.pg.aggregate_revenue_by_branch()

        def run_mongo_agg():
            return self.mongo.aggregate_revenue_by_branch()

        res_pg_agg = self.measure_operations("PostgreSQL GROUP BY", run_pg_agg, iterations=50, warmup=5)
        res_mongo_agg = self.measure_operations("MongoDB Aggregation Pipeline", run_mongo_agg, iterations=50, warmup=5)

        self.results["scenario_3_aggregation"] = {
            "PostgreSQL": res_pg_agg,
            "MongoDB": res_mongo_agg
        }

        print("Сценарій 4: Історія посилок клієнта за складеним індексом...")
        rnd_s4 = random.Random(202)
        s4_sids = [rnd_s4.choice(sample_sender_ids) for _ in range(330)]

        pg_range_idx = 0
        def run_pg_range():
            nonlocal pg_range_idx
            sid = s4_sids[pg_range_idx % len(s4_sids)]
            pg_range_idx += 1
            return self.pg.get_sender_parcels_page(sid, limit=20)

        mongo_range_idx = 0
        def run_mongo_range():
            nonlocal mongo_range_idx
            sid = s4_sids[mongo_range_idx % len(s4_sids)]
            mongo_range_idx += 1
            return self.mongo.get_sender_parcels_page(sid, limit=20)

        res_pg_range = self.measure_operations("PostgreSQL Composite Index", run_pg_range, iterations=300, warmup=30)
        res_mongo_range = self.measure_operations("MongoDB ESR Index", run_mongo_range, iterations=300, warmup=30)

        self.results["scenario_4_range_scan"] = {
            "PostgreSQL": res_pg_range,
            "MongoDB": res_mongo_range
        }

        print("Сценарій 5: Паралельний Read Burst (8 потоків)...")
        workers = 8
        def make_pg_burst():
            svc = PostgresService()
            r = random.Random()
            return lambda: svc.get_parcel_by_tracking_number(r.choice(sample_tracking_numbers))

        def make_mongo_burst():
            r = random.Random()
            return lambda: self.mongo.get_parcel_by_tracking_number(r.choice(sample_tracking_numbers))

        def make_redis_burst():
            r = random.Random()
            return lambda: self.redis.get_cached_waybill(r.choice(sample_tracking_numbers[:50]))

        res_pg_burst = self.measure_concurrent("PostgreSQL 8 потоків", make_pg_burst, workers=workers, ops_per_worker=125)
        res_mongo_burst = self.measure_concurrent("MongoDB 8 потоків", make_mongo_burst, workers=workers, ops_per_worker=125)
        res_redis_burst = self.measure_concurrent("Redis 8 потоків", make_redis_burst, workers=workers, ops_per_worker=125)

        self.results["scenario_5_read_burst"] = {
            "PostgreSQL": res_pg_burst,
            "MongoDB": res_mongo_burst,
            "Redis": res_redis_burst
        }

        print("Сценарій 6: Cache-Aside (Redis + MongoDB) при різному Hit Rate...")
        hot = sample_tracking_numbers[:50]
        cold_pool = sample_tracking_numbers[50:]
        res6 = {}
        for hit in (0.0, 0.5, 0.8, 0.95):
            self.redis.flush_test_keys()
            for tn in hot:
                self.redis.set_cached_waybill(tn, self.mongo.get_parcel_by_tracking_number(tn), ttl_seconds=600)
            rnd = random.Random(500)
            cold_iter = iter(rnd.sample(cold_pool, len(cold_pool)))
            seq = [rnd.choice(hot) if rnd.random() < hit else next(cold_iter) for _ in range(530)]
            idx = 0
            def op():
                nonlocal idx
                tn = seq[idx]
                idx += 1
                return self.cache_aside_read(tn)
            res6[f"Hit Rate {int(hit * 100)}%"] = self.measure_operations(
                f"Cache-aside hit {int(hit * 100)}%", op, iterations=500, warmup=30)
        self.results["scenario_6_cache_aside"] = res6

        self.print_summary_table()
        self.generate_charts()
        self.save_results_json()

    def print_summary_table(self):
        scenario_titles = {
            "scenario_1_point_read": "Сценарій 1: Point Read",
            "scenario_2_atomic_update": "Сценарій 2: Atomic Update",
            "scenario_3_aggregation": "Сценарій 3: Aggregation",
            "scenario_4_range_scan": "Сценарій 4: Range Scan",
            "scenario_5_read_burst": "Сценарій 5: Concurrent Read Burst (8 потоків)",
            "scenario_6_cache_aside": "Сценарій 6: Cache-Aside Hit Rates"
        }
        print(f"\n{'Сценарій / Технологія':<35} | {'Median, мс':<12} | {'P95, мс':<10} | {'P99, мс':<10} | {'Throughput, оп/с':<18}")
        for sc_name, sc_data in self.results.items():
            title = scenario_titles.get(sc_name, sc_name)
            print(f"{title}:")
            for tech, m in sc_data.items():
                print(f"  {tech:<33} | {m['median_ms']:<12.3f} | {m['p95_ms']:<10.3f} | {m['p99_ms']:<10.3f} | {m['throughput_ops_sec']:<18.1f}")

    def generate_charts(self, output_dir=None):
        if output_dir is None:
            output_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "benchmarks"))
        os.makedirs(output_dir, exist_ok=True)

        # 1. Графік P95 затримки
        labels = ["Point Read", "Atomic Update", "Aggregation", "Range Scan"]
        pg_p95 = [
            self.results["scenario_1_point_read"]["PostgreSQL"]["p95_ms"],
            self.results["scenario_2_atomic_update"]["PostgreSQL"]["p95_ms"],
            self.results["scenario_3_aggregation"]["PostgreSQL"]["p95_ms"],
            self.results["scenario_4_range_scan"]["PostgreSQL"]["p95_ms"]
        ]
        mongo_p95 = [
            self.results["scenario_1_point_read"]["MongoDB"]["p95_ms"],
            self.results["scenario_2_atomic_update"]["MongoDB"]["p95_ms"],
            self.results["scenario_3_aggregation"]["MongoDB"]["p95_ms"],
            self.results["scenario_4_range_scan"]["MongoDB"]["p95_ms"]
        ]

        x = range(len(labels))
        width = 0.35

        plt.figure(figsize=(10, 6))
        plt.bar([i - width/2 for i in x], pg_p95, width=width, label="PostgreSQL", color="#2b5c8f")
        plt.bar([i + width/2 for i in x], mongo_p95, width=width, label="MongoDB", color="#13aa52")
        plt.xlabel("Сценарії тестування")
        plt.ylabel("P95 затримка, мс")
        plt.title("Порівняння затримки P95: PostgreSQL та MongoDB")
        plt.xticks(x, labels)
        plt.legend()
        plt.grid(axis="y", linestyle="--", alpha=0.7)
        plt.tight_layout()
        plt.savefig(os.path.join(output_dir, "benchmark_latency_p95.png"), dpi=200)
        plt.close()

        # 2. Графік Throughput
        tp_labels = ["Point Read", "Atomic Update", "Range Scan", "Read Burst"]
        pg_tp = [
            self.results["scenario_1_point_read"]["PostgreSQL"]["throughput_ops_sec"],
            self.results["scenario_2_atomic_update"]["PostgreSQL"]["throughput_ops_sec"],
            self.results["scenario_4_range_scan"]["PostgreSQL"]["throughput_ops_sec"],
            self.results["scenario_5_read_burst"]["PostgreSQL"]["throughput_ops_sec"]
        ]
        mongo_tp = [
            self.results["scenario_1_point_read"]["MongoDB"]["throughput_ops_sec"],
            self.results["scenario_2_atomic_update"]["MongoDB"]["throughput_ops_sec"],
            self.results["scenario_4_range_scan"]["MongoDB"]["throughput_ops_sec"],
            self.results["scenario_5_read_burst"]["MongoDB"]["throughput_ops_sec"]
        ]
        redis_tp_s1 = self.results["scenario_1_point_read"]["Redis"]["throughput_ops_sec"]
        redis_tp_s5 = self.results["scenario_5_read_burst"]["Redis"]["throughput_ops_sec"]

        x2 = range(len(tp_labels))
        w2 = 0.25

        plt.figure(figsize=(11, 6))
        plt.bar([i - w2 for i in x2], pg_tp, width=w2, label="PostgreSQL", color="#2b5c8f")
        plt.bar([i for i in x2], mongo_tp, width=w2, label="MongoDB", color="#13aa52")
        plt.bar([0 + w2, 3 + w2], [redis_tp_s1, redis_tp_s5], width=w2, label="Redis", color="#d82c20")
        plt.xlabel("Сценарії тестування")
        plt.ylabel("Пропускна здатність, оп/с")
        plt.title("Порівняння Throughput: PostgreSQL, MongoDB, Redis")
        plt.xticks(x2, tp_labels)
        plt.legend()
        plt.grid(axis="y", linestyle="--", alpha=0.7)
        plt.tight_layout()
        plt.savefig(os.path.join(output_dir, "benchmark_throughput.png"), dpi=200)
        plt.close()

        # 3. Графік Cache-Aside Hit Rate
        hit_rates = ["0%", "50%", "80%", "95%"]
        hit_keys = ["Hit Rate 0%", "Hit Rate 50%", "Hit Rate 80%", "Hit Rate 95%"]
        hit_tp = [self.results["scenario_6_cache_aside"][k]["throughput_ops_sec"] for k in hit_keys]
        hit_med = [self.results["scenario_6_cache_aside"][k]["median_ms"] for k in hit_keys]

        plt.figure(figsize=(9, 5))
        plt.plot(hit_rates, hit_tp, marker="o", color="#d82c20", linewidth=2.5, label="Throughput (оп/с)")
        plt.xlabel("Hit Rate кешу Redis")
        plt.ylabel("Пропускна здатність, оп/с")
        plt.title("Вплив Cache-Aside Hit Rate на продуктивність")
        plt.grid(True, linestyle="--", alpha=0.6)
        plt.tight_layout()
        plt.savefig(os.path.join(output_dir, "benchmark_cache_hit_rate.png"), dpi=200)
        plt.close()

        print(f"Графіки збережено: {output_dir}")

    def save_results_json(self, output_path=None):
        if output_path is None:
            output_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "benchmarks", "benchmark_results.json"))
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(self.results, f, indent=2, ensure_ascii=False)
        print(f"Результати JSON збережено: {output_path}")
