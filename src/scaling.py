import os
import sys
import random
from itertools import cycle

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
from benchmark import BenchmarkRunner


def run_scaling_benchmark(sizes=None):
    if sizes is None:
        sizes = [5000, 15000, 30000]

    print("Дослідження масштабованості (Scaling Benchmark)")
    pg = PostgresService()
    mongo = MongoService()
    redis_svc = RedisTrackingCacheService()
    runner = BenchmarkRunner(pg, mongo, redis_svc)

    res = {}
    for n in sizes:
        print(f"\nГенерація та тестування на вибірці {n} посилок...")
        data = generate_dataset(n, seed=42)
        seed_both_databases(data, pg, mongo, batch_size=2000)

        r = random.Random(7)
        tns = [r.choice(data)["tracking_number"] for _ in range(500)]
        sids = [r.choice(data)["sender_id"] for _ in range(300)]
        c1, c2, c3, c4 = cycle(tns), cycle(tns), cycle(sids), cycle(sids)
        m = runner.measure_operations

        res[n] = {
            "PostgreSQL Point Read": m("pg_read", lambda: pg.get_parcel_by_tracking_number(next(c1)), 300, 30)["median_ms"],
            "MongoDB Point Read": m("mongo_read", lambda: mongo.get_parcel_by_tracking_number(next(c2)), 300, 30)["median_ms"],
            "PostgreSQL Range Scan": m("pg_range", lambda: pg.get_sender_parcels_page(next(c3)), 200, 20)["median_ms"],
            "MongoDB Range Scan": m("mongo_range", lambda: mongo.get_sender_parcels_page(next(c4)), 200, 20)["median_ms"],
            "PostgreSQL Aggregation": m("pg_agg", pg.aggregate_revenue_by_branch, 30, 3)["median_ms"],
            "MongoDB Aggregation": m("mongo_agg", mongo.aggregate_revenue_by_branch, 30, 3)["median_ms"],
        }
        print(f"Обсяг {n}: {res[n]}")

    out_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "benchmarks"))
    os.makedirs(out_dir, exist_ok=True)

    plt.figure(figsize=(10, 6))
    for key in res[sizes[0]]:
        style = "--" if "MongoDB" in key else "-"
        plt.plot(sizes, [res[n][key] for n in sizes], marker="o", linestyle=style, label=key)

    plt.xscale("linear")
    plt.yscale("log")
    plt.xlabel("Кількість посилок у базі даних")
    plt.ylabel("Медіанна затримка, мс (логарифмічна шкала)")
    plt.title("Залежність затримки операцій від обсягу даних")
    plt.legend()
    plt.grid(True, linestyle="--", alpha=0.6)
    plt.tight_layout()
    chart_path = os.path.join(out_dir, "benchmark_scaling.png")
    plt.savefig(chart_path, dpi=200)
    plt.close()
    print(f"\nГрафік масштабованості збережено: {chart_path}")


if __name__ == "__main__":
    run_scaling_benchmark()
