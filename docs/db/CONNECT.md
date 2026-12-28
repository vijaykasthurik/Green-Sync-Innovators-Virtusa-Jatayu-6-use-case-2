# Connecting to Cloud SQL for PostgreSQL

Teammates do **not** need Docker or a local Postgres installation.

## 1. Start the Cloud SQL Auth Proxy
Install the Google Cloud CLI and Cloud SQL Auth Proxy (version 2), sign in, and keep the proxy running in its own terminal (replace `<INSTANCE_CONNECTION_NAME>` with the instance connection name):

```bash
gcloud auth application-default login
cloud-sql-proxy --port 5433 <INSTANCE_CONNECTION_NAME>
```

## 2. Add the connection string to `.env`
Set `DATABASE_URL` in your local `.env` using the `vincara_app` user (never commit it or paste it into chat). Do not add `sslmode=require`; the proxy encrypts the traffic. Leave `TEST_POSTGRES_URL` empty so tests cannot touch the real database.

```env
# Laptop, through the Cloud SQL Auth Proxy: postgresql://USER:PASSWORD@127.0.0.1:5433/vincara
DATABASE_URL=postgresql://USER:PASSWORD@127.0.0.1:5433/vincara
```

*(To switch back to local SQLite at any time, replace `DATABASE_URL` with `sqlite:///storage/pipeline.db`.)*

## 3. Install the optional Postgres drivers
```bash
pip install -e ".[postgres,api]"
```

## 4. Create tables on an empty database (first time only)
```bash
python scripts/apply_schema.py --expect-host 127.0.0.1
```

## 5. Verify connectivity
```bash
python scripts/db_health.py
```

Expected output (never prints the URL):
```
db: ok
vector: ok
chain: ok
```
