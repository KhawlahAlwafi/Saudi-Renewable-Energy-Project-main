# Step 5 / Stage 4: Analytics & Dashboard (Streamlit)

Interactive dashboard on top of the project's PostgreSQL database.

| Page | What it shows |
|---|---|
| **Overview** (`app.py`) | Installed / planned capacity, projects by type, status, year and region, monitored-site map, project table |
| **Solar Energy** | Satellite irradiance (GHI/DNI/GTI), daily energy potential, hourly profile, NASA POWER, dust vs. radiation |
| **Wind Energy** | Wind speed at 10 / 80 / 180 m over time and distribution, hourly profile, estimated power density, NASA POWER |
| **Forecast Accuracy** | Day-ahead GHI forecast (ECMWF / GFS) vs satellite on matched daytime windows, MBE / RMSE table, fixed panel vs single- and dual-axis trackers |

Interactive filters (sidebar): time window / custom dates, monitoring locations, forecast model, wind height, forecast horizon, daytime-only toggle, energy type, status, region, year range, selectable irradiance components. Each page has a CSV download.

## Run it

From the **project root** (the folder that contains `database/` and `docker-compose.yml`):

```bash
# 1. database up (uses your .env)
docker compose up -d postgres schema-init

# 2. dashboard dependencies
pip install -r dashboard/requirements.txt

# 3. start the dashboard
streamlit run dashboard/app.py
```

Or run everything (pipeline + dashboard) in Docker: `docker compose up -d --build`, then open http://localhost:8501.

It reads the same `.env` as the other stages (`POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`). The dashboard is **read-only**: it never writes to the database.

The `dashboard` service is already defined in the root `docker-compose.yml`.

## Where the data comes from

The dashboard reads the processed tables from `database/schema.sql` and the views from `database/analytics_views.sql`: `weather_data` (one row per forecast model and lead day; the newest issue of the chosen model is shown), `satellite_radiation`, `tilted_irradiance` + `panel_configurations`, `air_quality`, `v_nasa_power_daily` (hourly NASA POWER summed per day), `v_renewable_projects` (projects with their region name), `v_ghi_forecast_vs_satellite`, plus `locations` and `raw_data` (for pipeline status). **These are filled by the ETL step (`process_raw_data.py`).** If they are empty the pages say so. At startup the dashboard checks that every table/column it needs exists and shows a clear message if not.

## How new data appears (task 8)

* Query results are cached for 30 seconds (`CACHE_TTL` in `utils/db.py`).
* Each page re-reads the database automatically (sidebar: **Auto-refresh**, every 30 s / 1 min / 5 min) and has a **Refresh now** button.
* The time window is anchored on the latest observation, so "Last 24 hours" moves forward as new rows arrive.
* The status line shows the last raw data received and how many raw records are still pending.

Verified by `dashboard/tests/test_dashboard.py::test_new_data_appears_after_cache_expires`, which inserts a new weather row and checks that the page picks it up.

```bash
pip install pytest
pytest dashboard/tests -v
```

## Data notes (also shown in the app)

* **Project capacity is not a plain sum.** The same project is reported by several sources, e.g. Sakaka 300 MW appears 4 times. Records are collapsed to one row per project (capacity = median across sources, spelling variants merged). Unnamed or aggregate records are excluded from totals.
* **Units:** wind speed is stored in **m/s** (the collector requests `wind_speed_unit=ms`; older km/h files are converted by the ETL). Radiation is W/m², NASA irradiance kWh/m²/day, air quality µg/m³.
* **NASA POWER** publishes irradiance with a delay of about a week; the collector requests an older window, and any `-999` is stored as NULL (and logged in `data_quality_flags`). Both sites are in the same NASA grid cell, so their NASA values are identical.
* Power density is a rough indicator (0.5·ρ·v³), not turbine output. There is no wind direction in the data.
* **Forecast accuracy** is only available once the satellite archive covers the forecast day (the archive lags by about a day), so day-ahead scores appear 2–3 days after the first collection.
* Times are shown in Riyadh time (UTC+3); the database stores UTC.

## Structure

```
dashboard/
  app.py                 Overview page
  pages/1_Solar_Energy.py
  pages/2_Wind_Energy.py
  pages/3_Forecast_Accuracy.py
  utils/db.py            read-only queries, caching, schema check
  utils/projects.py      project de-duplication
  utils/ui.py            sidebar filters, KPI cards, chart style
  tests/test_dashboard.py
  requirements.txt  Dockerfile
```

## Screenshots for the deliverable

Take one screenshot per page with the sidebar visible (Overview, Solar, Wind, Forecast Accuracy), one showing a filter applied, and one of the status line after a refresh with new data.
