# Lab 2: Distributed data

Academic project for the distributed and parallel computing course at Taras Shevchenko National University of Kyiv.

A comparison of four data stores for the same delivery dataset.

## What is inside

Seed data generation, service layers and benchmark scripts for PostgreSQL, MongoDB, Neo4j and Redis,
plus a scaling script and the recorded benchmark results.

## Running it

```
python -m pip install -r requirements.txt
python src/main.py
```

The SQL, MongoDB and Neo4j setup scripts live in `db/`.

## Configuration

Connection settings are read from environment variables. The defaults in the code point at
local instances, so the project runs as is on a standard local setup. To use different hosts
or credentials, copy `.env.example` to `.env` and set the values before starting the services:

```
POSTGRES_HOST, POSTGRES_PORT, POSTGRES_USER, POSTGRES_PASSWORD, POSTGRES_DB
MONGO_URI, MONGO_DB
NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD
REDIS_HOST, REDIS_PORT
```

This is a student portfolio project.
