# Лабораторна робота №2: NoSQL та реляційні бази даних

**Тема:** NoSQL бази даних та поліглотне збереження даних  
**Виконав:** студент групи ТК-32 Дубас Дмитро  
**Дисципліна:** Сховища та технології баз даних (СТБД)  

---

## 1. Огляд видів NoSQL баз даних

NoSQL бази даних виникли як відповідь на обмеження традиційних реляційних СУБД (RDBMS) щодо горизонтального масштабування, фіксованої схеми даних та обробки неструктурованих чи слабоструктурованих потоків інформації.

### Класифікація NoSQL систем:

1. **Документні (Document Stores)**
   * *Представники:* MongoDB, CouchDB, Amazon DocumentDB.
   * *Модель даних:* Напівструктуровані документи (BSON/JSON) з підтримкою вкладених структур та масивів.
   * *Особливості:* Дозволяють зберігати повний агрегат предметної області в одному документі без необхідності нормалізації та операцій `JOIN`. Підтримують вторинні індекси, конвеєри агрегації (Aggregation Pipeline) та оптимістичний контроль версій на рівні одного документа.
   * *Сфера застосування:* Каталоги товарів, профілі користувачів, контентні платформи, агрегати замовлень і поштових накладних.

2. **Ключ-значення (Key-Value Stores)**
   * *Представники:* Redis, Memcached, DynamoDB.
   * *Модель даних:* Прості асоціативні масиви, де кожному унікальному ключу відповідає довільне значення (рядок, хеш, список, множина).
   * *Особливості:* Максимально висока пропускна здатність та мінімальна затримка (менше 1 мс) завдяки зберіганню в оперативній пам'яті (In-Memory).
   * *Сфера застосування:* Кешування (Cache-Aside), збереження сесій, лімітування запитів (Rate Limiting), черги повідомлень, таблиці лідерів (ZSet).

3. **Колонкові / Стовпчикові (Wide-Column / Column-Family)**
   * *Представники:* Apache Cassandra, ScyllaDB, Apache HBase.
   * *Модель даних:* Розріджені багатовимірні карти: `RowKey -> ColumnFamily -> ColumnQualifier -> Timestamp -> Value`.
   * *Особливості:* Децентралізована архітектура без єдиної точки відмови (Masterless), оптимізація під інтенсивний запис (LSM-дерева), строгий дизайн моделей від запитів (Query-Driven Design) на основі Partition Key та Clustering Columns.
   * *Сфера застосування:* Часові ряди (Time-Series), IoT телеметрія, аудит дій, стрічки подій трекінгу.

4. **Графові (Graph Databases)**
   * *Представники:* Neo4j, Amazon Neptune, Memgraph.
   * *Модель даних:* Property Graph — вершини (Nodes), орієнтовані зв'язки (Relationships) та довільні атрибути на них.
   * *Особливості:* Обхід зв'язків без індексних переглядів (Index-Free Adjacency), відсутність квадратичного сповільнення при обході глибини графа, декларативна мова Cypher.
   * *Сфера застосування:* Логістичні та транспортні маршрути, соціальні графи, рекомендаційні системи, аналіз шахрайства.

---

## 2. Обґрунтування винесення поштового агрегату в NoSQL

У класичній реляційній схемі (3НФ) сутність «Поштове відправлення» (ТТН) розбита на 4 пов'язані таблиці:
1. `parcels` — заголовок накладної (відправник, одержувач, відділення, статус, габарити).
2. `parcel_items` — список вкладених товарів (1:N).
3. `tracking_events` — історія статусів та проходження контрольних точок (1:N).
4. `statuses` — довідник статусів.

### Проблеми реляційного підходу під високим навантаженням:
1. **Декартове множення та накладні витрати `JOIN`:** Для відображення сторінки трекінгу посилки мобільним додатком необхідно з'єднати 4 таблиці. При наявності 3 товарів та 6 подій трекінгу сирий реляційний `JOIN` генерує 18 проміжних рядків, які сервер баз даних або ORM змушені групувати в пам'яті.
2. **Блокування при оновленні історії трекінгу:** Додавання нової події трекінгу вимагає розподіленої транзакції: оновлення статусу в батьківській таблиці `parcels` та вставки запису в `tracking_events`. При пікових навантаженнях (акції, свята) це призводить до блокувань рядків (`Row-level locks`) і черг у пулі з'єднань.
3. **Незмінність історичних даних:** 95% запитів до системи трекінгу є точковими операціями читання за номером ТТН (`Point Read`). 

### Рішення на базі Document NoSQL (MongoDB):
Посилка разом з її вкладеннями та історією статусів моделюється як **єдиний неподільний агрегат (Document Aggregate)**:
* Уся інформація про ТТН читається за 1 звернення до диску за унікальним індексом `{ tracking_number: 1 }` без жодного `JOIN`.
* Додавання нового статусу є атомарною локальною операцією `$push` у вкладений масив `tracking_events` разом з оновленням поточного статусу через `$set`, що не зачіпає інші документи.

---

## 3. Реалізація в NoSQL (MongoDB)

Схема колекції `parcels` реалізована з валідацією JSON Schema (файл `db/02_setup_mongo.js`).

### Структура документа:
```json
{
  "_id": "67326b4f91e92d77a82b9a11",
  "tracking_number": "TN10000001UA",
  "sender_id": 1420,
  "recipient_id": 3812,
  "origin_branch_id": 3,
  "destination_branch_id": 14,
  "status": "ARRIVED_AT_DESTINATION",
  "weight_kg": 6.517,
  "dimensions": { "length_cm": 35, "width_cm": 20, "height_cm": 15 },
  "financials": {
    "declared_value": 3500.00,
    "delivery_cost": 112.50,
    "payer": "recipient",
    "is_paid": true
  },
  "items": [
    { "description": "Ноутбук Asus ZenBook 14", "quantity": 1, "unit_price": 32000.00 }
  ],
  "tracking_events": [
    { "status": "CREATED", "branch_id": 3, "event_time": "2026-10-15T10:00:00Z", "note": "Створено" },
    { "status": "ACCEPTED_AT_BRANCH", "branch_id": 3, "event_time": "2026-10-15T12:30:00Z", "note": "Прийнято" },
    { "status": "IN_TRANSIT", "branch_id": null, "event_time": "2026-10-16T04:15:00Z", "note": "У дорозі" },
    { "status": "ARRIVED_AT_DESTINATION", "branch_id": 14, "event_time": "2026-10-16T18:00:00Z", "note": "Прибуло" }
  ],
  "version": 4,
  "created_at": "2026-10-15T10:00:00Z",
  "updated_at": "2026-10-16T18:00:00Z"
}
```

### Складені індекси (ESR Rule):
* `{ tracking_number: 1 }` (унікальний) — для миттєвого пошуку ТТН.
* `{ sender_id: 1, created_at: -1 }` — для сторінкової вибірки відправлень клієнта.
* `{ destination_branch_id: 1, status: 1 }` — для оперативних звітів відділень.

---

## 4. Еквівалентна реляційна модель (PostgreSQL 17)

Реляційна схема нормалізована до 3НФ (файл `db/01_setup_sql.sql`):
* `nosql_cmp_statuses` (довідник статусів)
* `nosql_cmp_parcels` (заголовок ТТН)
* `nosql_cmp_parcel_items` (товари, FK на parcels)
* `nosql_cmp_tracking_events` (історія статусів, FK на parcels та statuses)

### Приклад вибірки агрегату в SQL:
```sql
SELECT 
    p.id, p.tracking_number, p.sender_id, p.recipient_id,
    p.origin_branch_id, p.destination_branch_id, s.code AS status,
    p.weight_kg, p.declared_value, p.delivery_cost, p.is_paid,
    COALESCE((
        SELECT json_agg(json_build_object(
            'description', pi.description, 'quantity', pi.quantity, 'unit_price', pi.unit_price
        )) FROM nosql_cmp_parcel_items pi WHERE pi.parcel_id = p.id
    ), '[]'::json) AS items,
    COALESCE((
        SELECT json_agg(json_build_object(
            'status', ts.code, 'branch_id', te.branch_id, 'event_time', te.event_time, 'note', te.note
        ) ORDER BY te.event_time ASC)
        FROM nosql_cmp_tracking_events te
        JOIN nosql_cmp_statuses ts ON ts.id = te.status_id
        WHERE te.parcel_id = p.id
    ), '[]'::json) AS tracking_events
FROM nosql_cmp_parcels p
JOIN nosql_cmp_statuses s ON s.id = p.status_id
WHERE p.tracking_number = 'TN10000001UA';
```

---

## 5. Тестування швидкодії (Бенчмаркінг)

### Методологія тестування:
* **Обсяг даних:** 5 000 посилок (37 387 рядків у реляційній базі PostgreSQL).
* **Синхронізація генератора:** Фіксований seed (`seed=42`) гарантує 100% ідентичність даних в обох базах.
* **Warmup:** Кожен сценарій виконує фазу прогріву для наповнення кешу WiredTiger (MongoDB) та Shared Buffers (PostgreSQL).
* **Метрики:** Розраховано медіану (Median), 95-й перцентиль (P95), 99-й перцентиль (P99) та пропускну здатність (Throughput, операцій/сек).
* **Паралельне навантаження (Сценарій 5):** Використовує `ThreadPoolExecutor(max_workers=8)` для заміру конкурентного Read Burst.
* **Аналіз Hit Rate (Сценарій 6):** Оцінює спектр ефективності Cache-Aside при Hit Rate від 0% до 95%.

### Результати вимірювань:

| Сценарій тестування | Технологія | Median, мс | P95, мс | P99, мс | Throughput, оп/с |
|---|---|---|---|---|---|
| **Сценарій 1: Point Read ТТН** (500 оп.) | PostgreSQL (4-Table JOIN) | 1.535 | 3.617 | 8.496 | 510.7 |
| | MongoDB (Document Read) | 0.990 | 1.858 | 2.494 | 898.1 |
| | Redis Cache (In-Memory) | 0.124 | 0.193 | 0.262 | 7733.5 |
| **Сценарій 2: Atomic Update** (200 оп.) | PostgreSQL (CTE Atomic) | 1.180 | 3.613 | 4.464 | 680.9 |
| | MongoDB ($set + $push) | 1.410 | 2.643 | 4.317 | 638.4 |
| **Сценарій 3: Aggregation GROUP BY** (50 оп.) | PostgreSQL (HashAggregate) | 5.793 | 17.588 | 28.303 | 119.8 |
| | MongoDB (Aggregation Pipeline) | 25.817 | 35.063 | 39.153 | 39.3 |
| **Сценарій 4: Range Scan** (300 оп.) | PostgreSQL (Composite B-Tree) | 0.732 | 1.612 | 2.993 | 1145.5 |
| | MongoDB (ESR Index) | 1.012 | 2.042 | 3.646 | 869.2 |
| **Сценарій 5: Concurrent Read Burst** (8 потоків, 1000 оп.) | PostgreSQL (8 потоків) | 1.510 | 2.353 | 3.304 | 2636.1 |
| | MongoDB (8 потоків) | 3.323 | 8.662 | 14.370 | 1954.0 |
| | Redis (8 потоків) | 0.270 | 1.132 | 29.618 | 2414.2 |
| **Сценарій 6: Cache-Aside Hit Rates** (500 оп.) | Hit Rate 0% (Cache Miss) | 1.704 | 5.947 | 8.290 | 425.7 |
| | Hit Rate 50% | 0.968 | 4.852 | 8.314 | 795.5 |
| | Hit Rate 80% | 0.344 | 4.221 | 7.461 | 1125.9 |
| | Hit Rate 95% | 0.396 | 1.847 | 4.785 | 1692.2 |

### Графіки результатів:
![Графік P95 затримки](benchmarks/benchmark_latency_p95.png)
![Графік Throughput](benchmarks/benchmark_throughput.png)
![Графік Cache Hit Rate](benchmarks/benchmark_cache_hit_rate.png)

---

## 6. Реалізація інших типів NoSQL

### 6.1. Key-Value сховище (Redis)
Файл `src/demo_redis.py` та сервіс `src/redis_service.py` демонструють ключові патерни:
* **Cache-Aside з TTL:** Кешування готових об'єктів ТТН з часом життя 300 секунд. При оновленні статусу кеш інвалідується (`DEL`).
* **Rate Limiting:** Атомарний лічильник `INCR` з вікном у 5 секунд для захисту API від перевантаження.
* **ZSet (Впорядковані множини):** Рейтинг найнавантаженіших відділень у реальному часі через `ZINCRBY` та `ZREVRANGE`.

### 6.2. Графова модель (Neo4j Cypher + NetworkX)
Файли `db/03_neo4j_routes.cypher`, `src/neo4j_service.py` та `src/graph_service.py`:
* Моделюють топологію української поштової магістралі: 6 головних сортувальних хабів (Київ, Львів, Дніпро, Одеса, Вінниця, Харків) та регіональні відділення.
* Підтримують пряме підключення до сервера Neo4j через офіційний драйвер `neo4j` та локальну модель NetworkX.
* Розрахунок найшвидшого логістичного маршруту між відділеннями за алгоритмом Дейкстри з урахуванням часу транзиту вантажівок.

---

## 7. Структура проєкту

```
.
├── requirements.txt                   # Залежності Python
├── README.md                          # Документація проекту та результати
├── Звіт_Лабораторна_2.docx            # Академічний звіт
├── Звіт_Лабораторна_2.md              # Звіт у форматі Markdown
├── benchmarks/                        # Збережені графіки та сирі метрики
│   ├── benchmark_latency_p95.png
│   ├── benchmark_throughput.png
│   ├── benchmark_cache_hit_rate.png
│   └── benchmark_results.json
├── db/                                # DDL та скрипти ініціалізації
│   ├── 01_setup_sql.sql               # PostgreSQL 17 схема
│   ├── 02_setup_mongo.js              # MongoDB валідація та індекси
│   └── 03_neo4j_routes.cypher         # Cypher топологія та запити
└── src/                               # Програмний код
    ├── main.py                        # Головний файл запуску демонстрації
    ├── benchmark.py                   # Модуль бенчмаркінгу з підтримкою потоків
    ├── demo_redis.py                  # Демонстрація Redis патернів
    ├── scaling.py                     # Тест масштабованості на різних обсягах
    ├── generate_data.py               # Генератор синтетичного датасету
    ├── seed_data.py                   # Скрипт наповнення баз даних
    ├── postgres_service.py            # PostgreSQL сервіс (CTE атомарність)
    ├── mongo_service.py               # MongoDB сервіс
    ├── redis_service.py               # Redis сервіс (з нативним фолбеком на fakeredis)
    ├── neo4j_service.py               # Neo4j клієнт
    └── graph_service.py               # Графовий логістичний сервіс
```

---

## 8. Запуск коду

### Встановлення залежностей:
```bash
pip install -r requirements.txt
```

### Наповнення баз даних (5 000 посилок):
```bash
python src/seed_data.py
```

### Запуск демонстрації Redis (Cache-Aside, Rate Limit, ZSet):
```bash
python src/demo_redis.py
```

### Запуск повного бенчмарку та генерації графіків:
```bash
python src/main.py
```

### Дослідження масштабованості (Scaling):
```bash
python src/scaling.py
```
