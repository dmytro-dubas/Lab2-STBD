CREATE TABLE IF NOT EXISTS nosql_cmp_statuses (
    id SMALLINT PRIMARY KEY,
    code VARCHAR(30) NOT NULL UNIQUE,
    name VARCHAR(100) NOT NULL
);

INSERT INTO nosql_cmp_statuses (id, code, name) VALUES
(1, 'CREATED', 'Створено замовлення'),
(2, 'ACCEPTED_AT_BRANCH', 'Прийнято у відділенні відправки'),
(3, 'IN_TRANSIT', 'У дорозі до сортувального центру / міста'),
(4, 'ARRIVED_AT_DESTINATION', 'Прибуло у відділення призначення'),
(5, 'OUT_FOR_DELIVERY', 'Передано кур''єру на доставку'),
(6, 'DELIVERED', 'Успішно вручено одержувачу'),
(7, 'RETURNED', 'Повернено відправнику'),
(8, 'CANCELLED', 'Скасовано')
ON CONFLICT (id) DO NOTHING;

-- Таблиця посилок
CREATE TABLE IF NOT EXISTS nosql_cmp_parcels (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tracking_number VARCHAR(32) NOT NULL UNIQUE,
    sender_id BIGINT NOT NULL,
    recipient_id BIGINT NOT NULL,
    origin_branch_id INT NOT NULL,
    destination_branch_id INT NOT NULL,
    status_id SMALLINT NOT NULL REFERENCES nosql_cmp_statuses(id),
    weight_kg DECIMAL(8,3) NOT NULL,
    length_cm INT NOT NULL DEFAULT 20,
    width_cm INT NOT NULL DEFAULT 15,
    height_cm INT NOT NULL DEFAULT 10,
    declared_value DECIMAL(12,2) NOT NULL DEFAULT 200.00,
    delivery_cost DECIMAL(10,2) NOT NULL,
    delivery_payer VARCHAR(20) NOT NULL DEFAULT 'recipient',
    is_paid BOOLEAN NOT NULL DEFAULT FALSE,
    version INT NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Таблиця товарних позицій
CREATE TABLE IF NOT EXISTS nosql_cmp_parcel_items (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    parcel_id BIGINT NOT NULL REFERENCES nosql_cmp_parcels(id) ON DELETE CASCADE,
    description VARCHAR(255) NOT NULL,
    quantity INT NOT NULL DEFAULT 1,
    unit_price DECIMAL(10,2) NOT NULL DEFAULT 0.00
);

-- Таблиця подій трекінгу
CREATE TABLE IF NOT EXISTS nosql_cmp_tracking_events (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    parcel_id BIGINT NOT NULL REFERENCES nosql_cmp_parcels(id) ON DELETE CASCADE,
    status_id SMALLINT NOT NULL REFERENCES nosql_cmp_statuses(id),
    branch_id INT,
    employee_id BIGINT,
    event_time TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    note VARCHAR(255)
);

-- Індекси
CREATE INDEX IF NOT EXISTS idx_nosql_cmp_parcels_tn ON nosql_cmp_parcels(tracking_number);
CREATE INDEX IF NOT EXISTS idx_nosql_cmp_parcels_sender ON nosql_cmp_parcels(sender_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_nosql_cmp_parcels_recipient ON nosql_cmp_parcels(recipient_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_nosql_cmp_parcels_status ON nosql_cmp_parcels(status_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_nosql_cmp_parcels_dest ON nosql_cmp_parcels(destination_branch_id, status_id);

CREATE INDEX IF NOT EXISTS idx_nosql_cmp_items_parcel ON nosql_cmp_parcel_items(parcel_id);
CREATE INDEX IF NOT EXISTS idx_nosql_cmp_events_parcel ON nosql_cmp_tracking_events(parcel_id, event_time ASC);
CREATE INDEX IF NOT EXISTS idx_nosql_cmp_events_status_time ON nosql_cmp_tracking_events(status_id, event_time DESC);
