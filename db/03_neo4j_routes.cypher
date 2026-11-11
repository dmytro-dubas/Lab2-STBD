CREATE CONSTRAINT hub_id_unique IF NOT EXISTS
FOR (h:Hub) REQUIRE h.id IS UNIQUE;

CREATE CONSTRAINT branch_id_unique IF NOT EXISTS
FOR (b:Branch) REQUIRE b.id IS UNIQUE;

// 2. Створення вершин сортувальних терміналів (Hubs) та відділень (Branches)
MERGE (h_kiev:Hub {id: "HUB_KYIV", name: "Київський Центральний Хаб", city: "Київ", capacity: 500000})
MERGE (h_lviv:Hub {id: "HUB_LVIV", name: "Львівський Західний Хаб", city: "Львів", capacity: 250000})
MERGE (h_dnipro:Hub {id: "HUB_DNIPRO", name: "Дніпровський Східний Хаб", city: "Дніпро", capacity: 200000})
MERGE (h_odesa:Hub {id: "HUB_ODESA", name: "Одеський Південний Хаб", city: "Одеса", capacity: 180000})
MERGE (h_vin:Hub {id: "HUB_VINNYTSIA", name: "Вінницький Транзитний Хаб", city: "Вінниця", capacity: 120000})
MERGE (h_kharkiv:Hub {id: "HUB_KHARKIV", name: "Харківський Східний Хаб", city: "Харків", capacity: 220000})

MERGE (b1:Branch {id: "BR_KYIV_01", branch_number: 1, city: "Київ", address: "вул. Хрещатик, 22"})
MERGE (b2:Branch {id: "BR_KYIV_42", branch_number: 42, city: "Київ", address: "пр. Перемоги, 112"})
MERGE (b3:Branch {id: "BR_LVIV_04", branch_number: 4, city: "Львів", address: "вул. Городоцька, 15"})
MERGE (b4:Branch {id: "BR_ODESA_10", branch_number: 10, city: "Одеса", address: "вул. Дерибасівська, 5"})
MERGE (b5:Branch {id: "BR_DNIPRO_02", branch_number: 2, city: "Дніпро", address: "пр. Гагаріна, 8"});

// 3. Створення зв'язків «Останньої милі»: Відділення -> Обслуговуючий Хаб
MERGE (b1)-[:SERVICED_BY {distance_km: 12, transit_hours: 0.8}]->(h_kiev)
MERGE (b2)-[:SERVICED_BY {distance_km: 18, transit_hours: 1.0}]->(h_kiev)
MERGE (b3)-[:SERVICED_BY {distance_km: 8, transit_hours: 0.5}]->(h_lviv)
MERGE (b4)-[:SERVICED_BY {distance_km: 14, transit_hours: 0.9}]->(h_odesa)
MERGE (b5)-[:SERVICED_BY {distance_km: 10, transit_hours: 0.6}]->(h_dnipro);

// 4. Створення магістральних ребер між хабами (TRUNK_ROUTE) з ваговими коефіцієнтами
MERGE (h_kiev)-[:TRUNK_ROUTE {distance_km: 540, transit_hours: 7.0, cost: 1200}]->(h_lviv)
MERGE (h_lviv)-[:TRUNK_ROUTE {distance_km: 540, transit_hours: 7.0, cost: 1200}]->(h_kiev)

MERGE (h_kiev)-[:TRUNK_ROUTE {distance_km: 480, transit_hours: 6.5, cost: 1100}]->(h_dnipro)
MERGE (h_dnipro)-[:TRUNK_ROUTE {distance_km: 480, transit_hours: 6.5, cost: 1100}]->(h_kiev)

MERGE (h_kiev)-[:TRUNK_ROUTE {distance_km: 475, transit_hours: 6.0, cost: 1050}]->(h_odesa)
MERGE (h_odesa)-[:TRUNK_ROUTE {distance_km: 475, transit_hours: 6.0, cost: 1050}]->(h_kiev)

MERGE (h_kiev)-[:TRUNK_ROUTE {distance_km: 260, transit_hours: 3.5, cost: 600}]->(h_vin)
MERGE (h_vin)-[:TRUNK_ROUTE {distance_km: 260, transit_hours: 3.5, cost: 600}]->(h_kiev)

MERGE (h_vin)-[:TRUNK_ROUTE {distance_km: 360, transit_hours: 5.0, cost: 850}]->(h_lviv)
MERGE (h_lviv)-[:TRUNK_ROUTE {distance_km: 360, transit_hours: 5.0, cost: 850}]->(h_vin)

MERGE (h_vin)-[:TRUNK_ROUTE {distance_km: 430, transit_hours: 6.0, cost: 950}]->(h_odesa)
MERGE (h_odesa)-[:TRUNK_ROUTE {distance_km: 430, transit_hours: 6.0, cost: 950}]->(h_vin)

MERGE (h_dnipro)-[:TRUNK_ROUTE {distance_km: 215, transit_hours: 3.0, cost: 500}]->(h_kharkiv)
MERGE (h_kharkiv)-[:TRUNK_ROUTE {distance_km: 215, transit_hours: 3.0, cost: 500}]->(h_dnipro)

MERGE (h_kiev)-[:TRUNK_ROUTE {distance_km: 480, transit_hours: 6.0, cost: 1100}]->(h_kharkiv)
MERGE (h_kharkiv)-[:TRUNK_ROUTE {distance_km: 480, transit_hours: 6.0, cost: 1100}]->(h_kiev);

// Прямі рейси з Києва
MATCH (k:Hub {id: 'HUB_KYIV'})-[r:TRUNK_ROUTE]->(dest:Hub)
RETURN dest.name AS DestinationHub, dest.city AS City, r.distance_km AS DistanceKm, r.transit_hours AS Hours
ORDER BY Hours ASC;

// Транзитні маршрути від Львова до Харкова
MATCH p = (origin:Hub {id: 'HUB_LVIV'})-[:TRUNK_ROUTE*1..3]->(dest:Hub {id: 'HUB_KHARKIV'})
RETURN [n IN nodes(p) | n.city] AS RoutePath, length(p) AS TransferHops;

// Найкоротший шлях між відділеннями
MATCH (start:Branch {id: 'BR_LVIV_04'}), (end:Branch {id: 'BR_DNIPRO_02'})
MATCH p = shortestPath((start)-[:SERVICED_BY|TRUNK_ROUTE*]-(end))
RETURN [n IN nodes(p) | coalesce(n.name, n.id)] AS Waypoints, length(p) AS TotalHops;

// Оптимальний маршрут за часом
MATCH p = (start:Hub {id: 'HUB_LVIV'})-[:TRUNK_ROUTE*1..4]->(end:Hub {id: 'HUB_ODESA'})
RETURN [n IN nodes(p) | n.city] AS Path,
       reduce(totalHours = 0.0, r IN relationships(p) | totalHours + r.transit_hours) AS TotalHours,
       reduce(totalKm = 0, r IN relationships(p) | totalKm + r.distance_km) AS TotalKm
ORDER BY TotalHours ASC
LIMIT 3;
