# Saudi Renewable Energy Resource Characterization

End-to-end data engineering pipeline for Vision 2030 solar and wind sites (Sakaka, Dumat Al-Jandal). It combines Open-Meteo forecast (ECMWF / GFS), satellite radiation and air quality, NASA POWER (community=RE, hourly), and KAPSARC renewable project data.

| Step | What | Where |
|---|---|---|
| 1 | Data generation and source containerization: API collector and KAPSARC static dataset streamed over WebSocket | `collector.py`, `websocket_server.py`, `websocket_producer.py`, `websocket_consumer.py`, `Dockerfile`, `docker-compose.yml`, `data_sources_documentation.md` |
| 2 | Relational schema (12 tables, foreign keys) and ER diagram | `database/schema.sql`, `database/renewable_energy_erd.png`, `database/generate_erd.py` |
| 3 | Automated hourly ingestion into `raw_data` | `scheduler.py`, `ingestion.py` |
| 4 | ETL: JSON flattening, Pandera schema validation (field ranges + table contracts), FK normalisation, idempotent upserts, data-quality flags, matched-window MBE | `process_raw_data.py`, `quality_rules.py`, `database/analytics_views.sql`, `REVIEW_FIXES.md` |
| 5 | Interactive Streamlit dashboard (4 pages, live refresh, multiple filters) | `dashboard/` (see `dashboard/README.md`) |

## Quick start

```bash
cp .env.example .env            # then set POSTGRES_PASSWORD
docker compose up -d --build    # postgres, schema-init, websocket, consumer, scheduler, dashboard
```

* Dashboard: http://localhost:8501
* The scheduler collects, streams, ingests and transforms data every hour (`--interval-seconds 3600`).
* After changing `database/schema.sql`, recreate the database once with `docker compose down -v`.

Run parts locally (with `.env` pointing at the database):

```bash
pip install -r requirements.txt -r dashboard/requirements.txt
python collector.py              # one collection round
python ingestion.py              # load latest files into raw_data
python process_raw_data.py       # ETL into the typed tables
streamlit run dashboard/app.py
```

## Tests

```bash
python test_kapsarc_validation.py           # unit tests, no DB needed
python test_weather_upsert.py               # upsert checks (DB needed, changes rolled back)
python test_satellite_upsert.py
python test_air_quality_upsert.py
python test_nasa_power_upsert.py
python test_kapsarc_upsert.py
pip install pytest && pytest dashboard/tests -v
```

## Useful SQL

```sql
SELECT * FROM v_ghi_mbe;                 -- day-ahead GHI MBE, daytime vs all hours
SELECT * FROM v_data_quality_summary;    -- validation rule violations
SELECT * FROM v_ghi_day_ahead_bias_corrected ORDER BY hour_end DESC LIMIT 24;
```
