import os
import time
import psycopg2
from psycopg2.extras import RealDictCursor

DB_CONFIG = {
    "host": "127.0.0.1",
    "port": 5432,
    "user": "postgres",
    "password": "postgres",
    "dbname": "postal_delivery_db"
}


class PostgresService:
    def __init__(self, config=None):
        self.config = config or DB_CONFIG
        self.conn = None

    def connect(self):
        if not self.conn or self.conn.closed:
            self.conn = psycopg2.connect(**self.config)
            self.conn.autocommit = False
        return self.conn

    def close(self):
        if self.conn and not self.conn.closed:
            self.conn.close()

    def init_schema(self, schema_file_path=None):
        if schema_file_path is None:
            schema_file_path = os.path.join(os.path.dirname(__file__), "..", "db", "01_setup_sql.sql")
        conn = self.connect()
        with conn.cursor() as cur:
            with open(schema_file_path, "r", encoding="utf-8") as f:
                cur.execute(f.read())
        conn.commit()

    def get_parcel_by_tracking_number(self, tracking_number: str) -> dict:
        conn = self.connect()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                query = """
                    SELECT 
                        p.id,
                        p.tracking_number,
                        p.sender_id,
                        p.recipient_id,
                        p.origin_branch_id,
                        p.destination_branch_id,
                        s.code AS status,
                        p.weight_kg,
                        json_build_object(
                            'length_cm', p.length_cm,
                            'width_cm', p.width_cm,
                            'height_cm', p.height_cm
                        ) AS dimensions,
                        json_build_object(
                            'declared_value', p.declared_value,
                            'delivery_cost', p.delivery_cost,
                            'payer', p.delivery_payer,
                            'is_paid', p.is_paid
                        ) AS financials,
                        p.length_cm,
                        p.width_cm,
                        p.height_cm,
                        p.declared_value,
                        p.delivery_cost,
                        p.delivery_payer,
                        p.is_paid,
                        p.version,
                        p.created_at,
                        p.updated_at,
                        COALESCE(
                            (SELECT json_agg(json_build_object(
                                'description', pi.description,
                                'quantity', pi.quantity,
                                'unit_price', pi.unit_price
                             ))
                             FROM nosql_cmp_parcel_items pi
                             WHERE pi.parcel_id = p.id), '[]'::json
                        ) AS items,
                        COALESCE(
                            (SELECT json_agg(json_build_object(
                                'status', ts.code,
                                'branch_id', te.branch_id,
                                'employee_id', te.employee_id,
                                'event_time', te.event_time,
                                'note', te.note
                             ) ORDER BY te.event_time ASC)
                             FROM nosql_cmp_tracking_events te
                             JOIN nosql_cmp_statuses ts ON ts.id = te.status_id
                             WHERE te.parcel_id = p.id), '[]'::json
                        ) AS tracking_events
                    FROM nosql_cmp_parcels p
                    JOIN nosql_cmp_statuses s ON s.id = p.status_id
                    WHERE p.tracking_number = %s;
                """
                cur.execute(query, (tracking_number,))
                row = cur.fetchone()
                conn.commit()
                return dict(row) if row else None
        except Exception:
            conn.rollback()
            raise

    def insert_parcel_aggregate(self, parcel_data: dict) -> int:
        conn = self.connect()
        try:
            with conn.cursor() as cur:
                status_sql = "SELECT code, id FROM nosql_cmp_statuses;"
                cur.execute(status_sql)
                status_map = {row[0]: row[1] for row in cur.fetchall()}
                status_id = status_map.get(parcel_data["status"], 1)

                p_sql = """
                    INSERT INTO nosql_cmp_parcels (
                        tracking_number, sender_id, recipient_id,
                        origin_branch_id, destination_branch_id, status_id,
                        weight_kg, length_cm, width_cm, height_cm,
                        declared_value, delivery_cost, delivery_payer,
                        is_paid, version, created_at, updated_at
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
                    ) RETURNING id;
                """
                dims = parcel_data["dimensions"]
                fin = parcel_data["financials"]
                cur.execute(p_sql, (
                    parcel_data["tracking_number"],
                    parcel_data["sender_id"],
                    parcel_data["recipient_id"],
                    parcel_data["origin_branch_id"],
                    parcel_data["destination_branch_id"],
                    status_id,
                    parcel_data["weight_kg"],
                    dims["length_cm"],
                    dims["width_cm"],
                    dims["height_cm"],
                    fin["declared_value"],
                    fin["delivery_cost"],
                    fin["payer"],
                    fin["is_paid"],
                    parcel_data.get("version", 1),
                    parcel_data["created_at"],
                    parcel_data["updated_at"]
                ))
                parcel_id = cur.fetchone()[0]

                # 2. Вкладені позиції
                if parcel_data.get("items"):
                    item_sql = """
                        INSERT INTO nosql_cmp_parcel_items (parcel_id, description, quantity, unit_price)
                        VALUES (%s, %s, %s, %s);
                    """
                    item_rows = [
                        (parcel_id, it["description"], it["quantity"], it["unit_price"])
                        for it in parcel_data["items"]
                    ]
                    cur.executemany(item_sql, item_rows)

                # 3. Подія трекінгу
                if parcel_data.get("tracking_events"):
                    event_sql = """
                        INSERT INTO nosql_cmp_tracking_events (parcel_id, status_id, branch_id, employee_id, event_time, note)
                        VALUES (%s, %s, %s, %s, %s, %s);
                    """
                    event_rows = [
                        (
                            parcel_id,
                            status_map.get(ev["status"], 1),
                            ev.get("branch_id"),
                            ev.get("employee_id"),
                            ev.get("event_time"),
                            ev.get("note")
                        )
                        for ev in parcel_data["tracking_events"]
                    ]
                    cur.executemany(event_sql, event_rows)

                conn.commit()
                return parcel_id
        except Exception:
            conn.rollback()
            raise

    def add_tracking_event_with_lock(self, tracking_number: str, new_status: str, branch_id: int, note: str) -> bool:
        conn = self.connect()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM nosql_cmp_statuses WHERE code = %s;", (new_status,))
                st_row = cur.fetchone()
                if not st_row:
                    conn.rollback()
                    return False
                new_status_id = st_row[0]

                update_sql = """
                    UPDATE nosql_cmp_parcels
                    SET status_id = %s,
                        version = version + 1,
                        updated_at = NOW()
                    WHERE tracking_number = %s AND status_id <> %s
                    RETURNING id;
                """
                cur.execute(update_sql, (new_status_id, tracking_number, new_status_id))
                res = cur.fetchone()
                if not res:
                    conn.rollback()
                    return False
                parcel_id = res[0]

                cur.execute("""
                    INSERT INTO nosql_cmp_tracking_events (parcel_id, status_id, branch_id, event_time, note)
                    VALUES (%s, %s, %s, NOW(), %s);
                """, (parcel_id, new_status_id, branch_id, note))

                conn.commit()
                return True
        except Exception:
            conn.rollback()
            raise

    def get_sender_parcels_page(self, sender_id: int, limit: int = 20) -> list:
        conn = self.connect()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("""
                    SELECT p.id, p.tracking_number, s.code AS status, p.created_at, p.delivery_cost
                    FROM nosql_cmp_parcels p
                    JOIN nosql_cmp_statuses s ON s.id = p.status_id
                    WHERE p.sender_id = %s
                    ORDER BY p.created_at DESC
                    LIMIT %s;
                """, (sender_id, limit))
                rows = cur.fetchall()
                conn.commit()
                return [dict(r) for r in rows]
        except Exception:
            conn.rollback()
            raise

    def aggregate_revenue_by_branch(self) -> list:
        conn = self.connect()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute("""
                    SELECT 
                        p.destination_branch_id AS branch_id,
                        s.code AS status,
                        SUM(p.delivery_cost) AS total_revenue,
                        COUNT(*) AS total_parcels,
                        ROUND(AVG(p.weight_kg), 3) AS avg_weight
                    FROM nosql_cmp_parcels p
                    JOIN nosql_cmp_statuses s ON s.id = p.status_id
                    WHERE p.is_paid = TRUE
                    GROUP BY p.destination_branch_id, s.code
                    ORDER BY total_revenue DESC;
                """)
                rows = cur.fetchall()
                conn.commit()
                return [dict(r) for r in rows]
        except Exception:
            conn.rollback()
            raise

    def clear_comparison_data(self):
        conn = self.connect()
        with conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE nosql_cmp_tracking_events, nosql_cmp_parcel_items, nosql_cmp_parcels RESTART IDENTITY CASCADE;")
        conn.commit()
