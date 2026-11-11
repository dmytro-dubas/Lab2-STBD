import sys
import time

try:
    sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)
except Exception:
    pass

from generate_data import generate_dataset, seed_both_databases
from postgres_service import PostgresService
from mongo_service import MongoService


def main():
    print("Генерація та завантаження тестових даних: 5000 посилок")

    t_start = time.time()
    parcels = generate_dataset(num_parcels=5000, seed=42)
    print(f"Згенеровано {len(parcels)} посилок у пам'яті за {time.time() - t_start:.2f} сек.")

    pg = PostgresService()
    mongo = MongoService()

    seed_both_databases(parcels, pg, mongo, batch_size=1000)

    with pg.connect().cursor() as cur:
        cur.execute("SELECT count(*) FROM nosql_cmp_parcels;")
        sql_parcels = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM nosql_cmp_parcel_items;")
        sql_items = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM nosql_cmp_tracking_events;")
        sql_events = cur.fetchone()[0]

    mongo_cnt = mongo.connect().parcels.count_documents({})

    print(f"PostgreSQL: {sql_parcels} посилок, {sql_items} позицій, {sql_events} подій, разом {sql_parcels + sql_items + sql_events + 8} рядків")
    print(f"MongoDB:    {mongo_cnt} документів")
    print("Завантаження завершено.")


if __name__ == "__main__":
    main()
