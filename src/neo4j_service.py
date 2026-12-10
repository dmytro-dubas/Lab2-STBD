import os

from neo4j import GraphDatabase


class Neo4jService:
    def __init__(self, uri=None, user=None, password=None):
        uri = uri or os.environ.get("NEO4J_URI", "bolt://127.0.0.1:7687")
        user = user or os.environ.get("NEO4J_USER", "neo4j")
        password = password or os.environ.get("NEO4J_PASSWORD", "neo4j")
        self.driver = GraphDatabase.driver(uri, auth=(user, password))

    def close(self):
        self.driver.close()

    def run(self, query, **params):
        with self.driver.session() as s:
            return [r.data() for r in s.run(query, **params)]

    def direct_routes(self, hub="HUB_KYIV"):
        return self.run("""
            MATCH (k:Hub {id: $id})-[r:TRUNK_ROUTE]->(d:Hub)
            RETURN d.city AS city, r.distance_km AS km, r.transit_hours AS hours
            ORDER BY hours
        """, id=hub)

    def fastest_route(self, a, b):
        return self.run("""
            MATCH (s:Hub {id: $a}), (e:Hub {id: $b})
            MATCH p = (s)-[:TRUNK_ROUTE*1..4]->(e)
            RETURN [n IN nodes(p) | n.city] AS path,
                   reduce(h = 0.0, r IN relationships(p) | h + r.transit_hours) AS hours
            ORDER BY hours LIMIT 1
        """, a=a, b=b)
