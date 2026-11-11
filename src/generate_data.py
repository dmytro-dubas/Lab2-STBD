import random
from datetime import datetime, timedelta, timezone

STATUS_CODES = [
    "CREATED",
    "ACCEPTED_AT_BRANCH",
    "IN_TRANSIT",
    "ARRIVED_AT_DESTINATION",
    "OUT_FOR_DELIVERY",
    "DELIVERED"
]

ITEM_DESCRIPTIONS = [
    "Ноутбук Asus ZenBook 14", "Смартфон Samsung Galaxy", "Навушники Sony WH-1000XM5",
    "Книга 'Designing Data-Intensive Applications'", "Одяг зимовий", "Кросівки бігові",
    "Кавоварка DeLonghi", "Механічна клавіатура Keychron", "Графічний планшет Wacom",
    "Павербанк Anker 20000mAh", "Монітор Dell UltraSharp 27", "Документи та договори",
    "Автозапчастини гальмівні", "Спортивне харчування протеїн", "Косметика набір"
]


def generate_dataset(num_parcels: int = 10000, seed: int = 42):
    random.seed(seed)
    parcels = []
    base_time = datetime(2026, 10, 1, 8, 0, 0, tzinfo=timezone.utc)

    for i in range(1, num_parcels + 1):
        tn = f"TN{10000000 + i}UA"
        sender_id = random.randint(1, 5000)
        recipient_id = random.randint(1, 5000)
        while recipient_id == sender_id:
            recipient_id = random.randint(1, 5000)

        origin_branch = random.randint(1, 20)
        dest_branch = random.randint(1, 20)
        while dest_branch == origin_branch:
            dest_branch = random.randint(1, 20)

        weight = round(random.uniform(0.2, 28.5), 3)
        declared_value = round(random.uniform(100.0, 15000.0), 2)
        delivery_cost = round(50.0 + (weight * 6.5) + (declared_value * 0.005), 2)
        payer = "recipient" if random.random() > 0.3 else "sender"
        is_paid = random.random() > 0.15

        # Час створення посилки за останні 40 днів
        created_delta = timedelta(days=random.randint(0, 35), hours=random.randint(0, 23), minutes=random.randint(0, 59))
        created_at = base_time + created_delta

        # Кількість статусів посилки
        num_events = random.randint(2, len(STATUS_CODES))
        events = []
        event_time = created_at

        for step in range(num_events):
            st = STATUS_CODES[step]
            event_time = event_time + timedelta(hours=random.randint(2, 18), minutes=random.randint(5, 50))
            branch_for_event = origin_branch if step <= 1 else (dest_branch if step >= 3 else None)
            events.append({
                "status": st,
                "branch_id": branch_for_event,
                "employee_id": random.randint(1, 50),
                "event_time": event_time,
                "note": f"Статус оновлено: {st}"
            })

        current_status = events[-1]["status"]
        updated_at = events[-1]["event_time"]

        # Вкладені товари: від 1 до 4 позицій
        num_items = random.randint(1, 4)
        items = []
        for _ in range(num_items):
            desc = random.choice(ITEM_DESCRIPTIONS)
            qty = random.randint(1, 3)
            price = round(random.uniform(150.0, 4500.0), 2)
            items.append({
                "description": desc,
                "quantity": qty,
                "unit_price": price
            })

        parcel_doc = {
            "tracking_number": tn,
            "sender_id": sender_id,
            "recipient_id": recipient_id,
            "origin_branch_id": origin_branch,
            "destination_branch_id": dest_branch,
            "status": current_status,
            "weight_kg": weight,
            "dimensions": {
                "length_cm": random.randint(15, 60),
                "width_cm": random.randint(10, 40),
                "height_cm": random.randint(5, 35)
            },
            "financials": {
                "declared_value": declared_value,
                "delivery_cost": delivery_cost,
                "payer": payer,
                "is_paid": is_paid
            },
            "items": items,
            "tracking_events": events,
            "version": len(events),
            "created_at": created_at,
            "updated_at": updated_at
        }
        parcels.append(parcel_doc)

    return parcels


def seed_both_databases(parcels: list, pg_service, mongo_service, batch_size: int = 1000):
    print(f"Початок наповнення баз даних: {len(parcels)} посилок...")

    # 1. MongoDB seeding
    print("Наповнення MongoDB...")
    mongo_service.init_indexes()
    mongo_service.clear_collection()
    
    import copy
    t0 = datetime.now()
    for i in range(0, len(parcels), batch_size):
        chunk = parcels[i:i + batch_size]
        docs_copy = copy.deepcopy(chunk)
        mongo_service.insert_parcels_batch(docs_copy)
    mongo_duration = (datetime.now() - t0).total_seconds()
    print(f"MongoDB наповнено за {mongo_duration:.2f} сек.")

    # 2. PostgreSQL seeding
    print("Наповнення PostgreSQL...")
    pg_service.init_schema()
    pg_service.clear_comparison_data()

    t1 = datetime.now()
    conn = pg_service.connect()
    with conn.cursor() as cur:
        cur.execute("SELECT code, id FROM nosql_cmp_statuses;")
        status_map = {row[0]: row[1] for row in cur.fetchall()}

        p_sql = """
            INSERT INTO nosql_cmp_parcels (
                tracking_number, sender_id, recipient_id, origin_branch_id,
                destination_branch_id, status_id, weight_kg, length_cm, width_cm, height_cm,
                declared_value, delivery_cost, delivery_payer, is_paid, version, created_at, updated_at
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
            ) RETURNING id;
        """
        item_sql = """
            INSERT INTO nosql_cmp_parcel_items (parcel_id, description, quantity, unit_price)
            VALUES (%s, %s, %s, %s);
        """
        event_sql = """
            INSERT INTO nosql_cmp_tracking_events (parcel_id, status_id, branch_id, employee_id, event_time, note)
            VALUES (%s, %s, %s, %s, %s, %s);
        """

        for p in parcels:
            dims = p["dimensions"]
            fin = p["financials"]
            cur.execute(p_sql, (
                p["tracking_number"], p["sender_id"], p["recipient_id"],
                p["origin_branch_id"], p["destination_branch_id"], status_map[p["status"]],
                p["weight_kg"], dims["length_cm"], dims["width_cm"], dims["height_cm"],
                fin["declared_value"], fin["delivery_cost"], fin["payer"], fin["is_paid"],
                p["version"], p["created_at"], p["updated_at"]
            ))
            pid = cur.fetchone()[0]

            item_tuples = [(pid, it["description"], it["quantity"], it["unit_price"]) for it in p["items"]]
            cur.executemany(item_sql, item_tuples)

            ev_tuples = [(pid, status_map[ev["status"]], ev["branch_id"], ev["employee_id"], ev["event_time"], ev["note"]) for ev in p["tracking_events"]]
            cur.executemany(event_sql, ev_tuples)

        cur.execute("ANALYZE nosql_cmp_parcels, nosql_cmp_parcel_items, nosql_cmp_tracking_events;")
    conn.commit()
    pg_duration = (datetime.now() - t1).total_seconds()
    print(f"PostgreSQL наповнено за {pg_duration:.2f} сек.")
    print("Наповнення обох баз завершено.")
