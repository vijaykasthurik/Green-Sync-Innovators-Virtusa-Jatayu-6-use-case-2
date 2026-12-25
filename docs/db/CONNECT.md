# Connecting to the Cloud Postgres Database (Neon)

Teammates do **not** need Docker or a local Postgres installation.

## 1. Add the connection string to `.env`
Ask the project owner privately for the pooled `DATABASE_URL` (never commit it or paste it into chat). Put it in your local `.env`:

```env
DATABASE_URL=postgresql://...   # pooled URL ending in sslmode=require
```

*(To switch back to local SQLite at any time, replace `DATABASE_URL` with `sqlite:///storage/pipeline.db`.)*

## 2. Install the optional Postgres drivers
```bash
pip install -e ".[postgres]"
```

## 3. Verify connectivity
```bash
python scripts/db_health.py
```

Expected output (never prints the URL):
```
db: ok
vector: ok
chain: ok
```
