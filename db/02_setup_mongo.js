db.createCollection("parcels", {
  validator: {
    $jsonSchema: {
      bsonType: "object",
      required: [
        "tracking_number",
        "sender_id",
        "recipient_id",
        "origin_branch_id",
        "destination_branch_id",
        "status",
        "weight_kg",
        "dimensions",
        "financials",
        "items",
        "tracking_events",
        "version",
        "created_at",
        "updated_at"
      ],
      properties: {
        _id: {
          bsonType: "objectId"
        },
        tracking_number: {
          bsonType: "string",
          pattern: "^[A-Z0-9]{10,32}$",
          description: "Унікальний номер експрес-накладної (ТТН)"
        },
        sender_id: {
          bsonType: ["int", "long"],
          description: "ID відправника (зовнішнє посилання на users)"
        },
        recipient_id: {
          bsonType: ["int", "long"],
          description: "ID одержувача (зовнішнє посилання на users)"
        },
        origin_branch_id: {
          bsonType: "int",
          description: "ID відділення відправки"
        },
        destination_branch_id: {
          bsonType: "int",
          description: "ID відділення призначення"
        },
        status: {
          bsonType: "string",
          enum: [
            "CREATED",
            "ACCEPTED_AT_BRANCH",
            "IN_TRANSIT",
            "ARRIVED_AT_DESTINATION",
            "OUT_FOR_DELIVERY",
            "DELIVERED",
            "RETURNED",
            "CANCELLED"
          ],
          description: "Поточний бізнесовий стан посилки"
        },
        weight_kg: {
          bsonType: ["double", "decimal"],
          minimum: 0.001,
          description: "Фактична вага у кілограмах"
        },
        dimensions: {
          bsonType: "object",
          required: ["length_cm", "width_cm", "height_cm"],
          properties: {
            length_cm: { bsonType: "int", minimum: 1 },
            width_cm: { bsonType: "int", minimum: 1 },
            height_cm: { bsonType: "int", minimum: 1 }
          }
        },
        financials: {
          bsonType: "object",
          required: ["declared_value", "delivery_cost", "payer", "is_paid"],
          properties: {
            declared_value: { bsonType: ["double", "decimal"], minimum: 0 },
            delivery_cost: { bsonType: ["double", "decimal"], minimum: 0 },
            payer: { bsonType: "string", enum: ["sender", "recipient"] },
            is_paid: { bsonType: "bool" }
          }
        },
        items: {
          bsonType: "array",
          minItems: 1,
          description: "Вкладені товарні позиції (усуває 1NF реляційне розділення)",
          items: {
            bsonType: "object",
            required: ["description", "quantity", "unit_price"],
            properties: {
              description: { bsonType: "string" },
              quantity: { bsonType: "int", minimum: 1 },
              unit_price: { bsonType: ["double", "decimal"], minimum: 0 }
            }
          }
        },
        tracking_events: {
          bsonType: "array",
          description: "Хронологічний аудит-трейл подій руху посилки",
          items: {
            bsonType: "object",
            required: ["status", "event_time"],
            properties: {
              status: { bsonType: "string" },
              branch_id: { bsonType: ["int", "null"] },
              employee_id: { bsonType: ["int", "long", "null"] },
              event_time: { bsonType: "date" },
              note: { bsonType: ["string", "null"] }
            }
          }
        },
        version: {
          bsonType: "int",
          minimum: 1,
          description: "Версія документа для оптимістичного блокування (Optimistic Locking)"
        },
        created_at: {
          bsonType: "date"
        },
        updated_at: {
          bsonType: "date"
        }
      }
    }
  }
});

// 2. Створення індексів (правило ESR: Equality -> Sort -> Range)
// Унікальний індекс за номером ТТН (Point lookup O(1) B-Tree)
db.parcels.createIndex(
  { tracking_number: 1 },
  { unique: true, name: "idx_parcels_tracking_number" }
);

// Складений індекс для вибірки посилок відправника з сортуванням за часом:
// Equality: sender_id, Sort: created_at desc (Лекція 6, слайд 13)
db.parcels.createIndex(
  { sender_id: 1, created_at: -1 },
  { name: "idx_parcels_sender_created" }
);

// Складений індекс для вибірки посилок одержувача з сортуванням за часом
db.parcels.createIndex(
  { recipient_id: 1, created_at: -1 },
  { name: "idx_parcels_recipient_created" }
);

// Складений індекс для оперативного моніторингу за статусом і датою
db.parcels.createIndex(
  { status: 1, updated_at: -1 },
  { name: "idx_parcels_status_updated" }
);

// Складений індекс для пошуку посилок у відділенні призначення
db.parcels.createIndex(
  { destination_branch_id: 1, status: 1 },
  { name: "idx_parcels_dest_status" }
);

// Багатоключовий (Multikey) індекс для пошуку за історією статусів у масиві подій
db.parcels.createIndex(
  { "tracking_events.status": 1, "tracking_events.event_time": -1 },
  { name: "idx_parcels_events_status_time" }
);
