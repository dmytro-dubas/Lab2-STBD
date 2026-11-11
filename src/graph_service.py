import networkx as nx


class PostalLogisticsGraphService:
    def __init__(self):
        self.g = nx.DiGraph()
        self.build_default_topology()

    def build_default_topology(self):
        self.g.clear()

        # Сортувальні хаби
        hubs = [
            ("HUB_KYIV", {"label": "Hub", "name": "Київський Центральний Хаб", "city": "Київ", "capacity": 500000}),
            ("HUB_LVIV", {"label": "Hub", "name": "Львівський Західний Хаб", "city": "Львів", "capacity": 250000}),
            ("HUB_DNIPRO", {"label": "Hub", "name": "Дніпровський Східний Хаб", "city": "Дніпро", "capacity": 200000}),
            ("HUB_ODESA", {"label": "Hub", "name": "Одеський Південний Хаб", "city": "Одеса", "capacity": 180000}),
            ("HUB_VINNYTSIA", {"label": "Hub", "name": "Вінницький Транзитний Хаб", "city": "Вінниця", "capacity": 120000}),
            ("HUB_KHARKIV", {"label": "Hub", "name": "Харківський Східний Хаб", "city": "Харків", "capacity": 220000}),
        ]
        for hid, attrs in hubs:
            self.g.add_node(hid, **attrs)

        # Відділення
        branches = [
            ("BR_KYIV_01", {"label": "Branch", "branch_number": 1, "city": "Київ", "address": "вул. Хрещатик, 22"}),
            ("BR_KYIV_42", {"label": "Branch", "branch_number": 42, "city": "Київ", "address": "пр. Перемоги, 112"}),
            ("BR_LVIV_04", {"label": "Branch", "branch_number": 4, "city": "Львів", "address": "вул. Городоцька, 15"}),
            ("BR_ODESA_10", {"label": "Branch", "branch_number": 10, "city": "Одеса", "address": "вул. Дерибасівська, 5"}),
            ("BR_DNIPRO_02", {"label": "Branch", "branch_number": 2, "city": "Дніпро", "address": "пр. Гагаріна, 8"}),
        ]
        for bid, attrs in branches:
            self.g.add_node(bid, **attrs)

        # Маршрути останньої милі
        last_mile = [
            ("BR_KYIV_01", "HUB_KYIV", 12, 0.8),
            ("BR_KYIV_42", "HUB_KYIV", 18, 1.0),
            ("BR_LVIV_04", "HUB_LVIV", 8, 0.5),
            ("BR_ODESA_10", "HUB_ODESA", 14, 0.9),
            ("BR_DNIPRO_02", "HUB_DNIPRO", 10, 0.6),
        ]
        for b, h, dist, hrs in last_mile:
            self.g.add_edge(b, h, rel_type="SERVICED_BY", distance_km=dist, transit_hours=hrs)
            self.g.add_edge(h, b, rel_type="SERVICED_BY", distance_km=dist, transit_hours=hrs)

        # Магістральні маршрути між хабами
        trunks = [
            ("HUB_KYIV", "HUB_LVIV", 540, 7.0),
            ("HUB_KYIV", "HUB_DNIPRO", 480, 6.5),
            ("HUB_KYIV", "HUB_ODESA", 475, 6.0),
            ("HUB_KYIV", "HUB_VINNYTSIA", 260, 3.5),
            ("HUB_KYIV", "HUB_KHARKIV", 480, 6.0),
            ("HUB_VINNYTSIA", "HUB_LVIV", 360, 5.0),
            ("HUB_VINNYTSIA", "HUB_ODESA", 430, 6.0),
            ("HUB_DNIPRO", "HUB_KHARKIV", 215, 3.0),
        ]
        for u, v, dist, hrs in trunks:
            self.g.add_edge(u, v, rel_type="TRUNK_ROUTE", distance_km=dist, transit_hours=hrs)
            self.g.add_edge(v, u, rel_type="TRUNK_ROUTE", distance_km=dist, transit_hours=hrs)

    def find_direct_connections(self, hub_id="HUB_KYIV") -> list:
        results = []
        for neighbor in self.g.successors(hub_id):
            edge = self.g[hub_id][neighbor]
            if edge.get("rel_type") == "TRUNK_ROUTE":
                node_data = self.g.nodes[neighbor]
                results.append({
                    "destination_id": neighbor,
                    "city": node_data.get("city"),
                    "name": node_data.get("name"),
                    "distance_km": edge.get("distance_km"),
                    "transit_hours": edge.get("transit_hours")
                })
        results.sort(key=lambda x: x["transit_hours"])
        return results

    def find_shortest_hop_route(self, origin_id: str, destination_id: str) -> dict:
        path = nx.shortest_path(self.g, source=origin_id, target=destination_id)
        total_km = 0
        total_hours = 0.0
        waypoints = []

        for i in range(len(path) - 1):
            u, v = path[i], path[i + 1]
            e = self.g[u][v]
            total_km += e.get("distance_km", 0)
            total_hours += e.get("transit_hours", 0.0)

        for nid in path:
            node = self.g.nodes[nid]
            waypoints.append({
                "id": nid,
                "type": node.get("label"),
                "city": node.get("city"),
                "name": node.get("name", nid)
            })

        return {
            "path_ids": path,
            "waypoints": waypoints,
            "total_hops": len(path) - 1,
            "total_distance_km": total_km,
            "total_transit_hours": round(total_hours, 2)
        }

    def find_fastest_route_dijkstra(self, origin_id: str, destination_id: str) -> dict:
        path = nx.dijkstra_path(self.g, source=origin_id, target=destination_id, weight="transit_hours")
        cost = nx.dijkstra_path_length(self.g, source=origin_id, target=destination_id, weight="transit_hours")
        total_km = sum(self.g[path[i]][path[i+1]].get("distance_km", 0) for i in range(len(path)-1))

        waypoints = [{"id": nid, "city": self.g.nodes[nid].get("city")} for nid in path]
        return {
            "fastest_path": path,
            "waypoints": waypoints,
            "total_transit_hours": round(cost, 2),
            "total_distance_km": total_km,
            "hops": len(path) - 1
        }

    def find_all_reachable_within_transfers(self, origin_hub: str, max_transfers: int = 2) -> list:
        reachable = []
        lengths = nx.single_source_shortest_path_length(self.g, origin_hub, cutoff=max_transfers)
        for nid, hops in lengths.items():
            if nid != origin_hub and self.g.nodes[nid].get("label") == "Hub":
                reachable.append({
                    "hub_id": nid,
                    "city": self.g.nodes[nid].get("city"),
                    "transfers": hops
                })
        reachable.sort(key=lambda x: x["transfers"])
        return reachable

    def analyze_critical_hubs_centrality(self) -> list:
        """
        Аналіз критичних вузлів поштової мережі:
        Betweenness Centrality визначає хаби, через які проходить найбільше найкоротших транзитних маршрутів.
        Вихід з ладу такого хаба призводить до паралічу логістики.
        """
        subgraph = self.g.subgraph([n for n, d in self.g.nodes(data=True) if d.get("label") == "Hub"])
        centrality = nx.betweenness_centrality(subgraph, weight="transit_hours")
        res = []
        for hid, score in centrality.items():
            res.append({
                "hub_id": hid,
                "city": self.g.nodes[hid].get("city"),
                "name": self.g.nodes[hid].get("name"),
                "betweenness_score": round(score, 4)
            })
        res.sort(key=lambda x: x["betweenness_score"], reverse=True)
        return res
