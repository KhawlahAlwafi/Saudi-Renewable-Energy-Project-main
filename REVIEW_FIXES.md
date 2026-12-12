# Review Fixes (Steps 1–4)

This file lists the changes made after the Steps 1–4 review, why each was needed, and how to run the updated pipeline.

## How to apply (reset the database once)

The schema changed (new tables, new columns, new unique keys). `CREATE TABLE IF NOT EXISTS` does not alter existing tables, so recreate the database volume once:

```bash
docker compose down -v          # removes the old postgres_data volume
docker compose up -d --build    # schema-init runs schema.sql + analytics_views.sql
```

Raw files already in `data_sources/` are re-sent by the scheduler, and old-format files are still understood by the ETL (legacy paths are kept).

## Bugs fixed

| # | Problem | Fix |
|---|---------|-----|
| 1 | `wind_speed_10m` arrived in km/h but was stored in a `_ms` column. | Collector sends `wind_speed_unit=ms`. ETL reads `hourly_units` and converts km/h, mph and kn, so older files are corrected too. |
| 2 | NASA POWER radiation was NULL for every day: the last ~7 days are published as `-999`. The quality check missed this because it only counted `null`. | Window moved to the 7 days ending 8 days ago. Switched to the **hourly** endpoint required by the topic (`temporal/hourly/point`, `community=RE`). `-999` is logged as a `nasa_fill_value` flag, and `check_data_quality.py` now counts `-999` as missing. |
| 3 | `interval_minutes = 10` was hard-coded. MSG/IODC are 15 min and SARAH3 is 30 min. | Interval is detected from consecutive timestamps. |
| 4 | The KAPSARC unique key included `capacity_mw`, so a revised capacity inserted a duplicate project. | Natural key excludes capacity, and the upsert now updates `capacity_mw`. |

## Topic requirements added

### Backward-averaged vs instantaneous radiation
* Forecast: `shortwave_radiation` (mean of the preceding hour) and `shortwave_radiation_instant` are both stored, with `radiation_period_start = observation_time - 1h`.
* Satellite: `avg_period_start = observation_time - interval`.
* Column comments in `schema.sql` document the meaning of each value.

### Tilt / azimuth and trackers
* New `panel_configurations` table: `fixed_25_south`, `horizontal_single_axis` (tilt=nan), `vertical_single_axis` (azimuth=nan), `dual_axis` (both nan). NULL in the table means `nan` was sent to the API, and a CHECK constraint enforces the valid combinations.
* Collector requests satellite GTI once per configuration. The results go to the new `tilted_irradiance` table (FK to `panel_configurations`).

### Forecast variables and models
* Forecast now includes `direct_radiation`, `diffuse_radiation`, `direct_normal_irradiance`, `global_tilted_irradiance`, `wind_speed_80m`, and `wind_speed_180m`.
* Two models are requested: `ecmwf_ifs025` and `gfs_seamless`.
* `weather_data` stores `forecast_model`, `forecast_issued_at`, and `lead_day`. The unique key `(location, model, time, lead_day)` means a day-ahead forecast is never overwritten by a later same-day forecast. Within the same key, only a newer issue can replace a row.

### Day-ahead GHI MBE over matched daytime windows
`database/analytics_views.sql` provides:
* `solar_elevation_deg(lat, lon, ts)`: NOAA solar position, used for the day/night test.
* `v_satellite_ghi_hourly`: satellite samples averaged over the same (H-1h, H] window as the forecast, with a completeness flag.
* `v_ghi_forecast_vs_satellite`: matched pairs with `is_daytime`.
* `v_ghi_mbe`: daytime MBE, relative MBE, and RMSE per location / model / lead day, plus the diluted all-hours MBE for comparison.
* `v_ghi_day_ahead_bias_corrected`: day-ahead forecast minus the trailing 7-day daytime MBE (no look-ahead).

## Data quality validation (Step 4)
New `quality_rules.py` and the `data_quality_flags` table:
* **Rejected** (value loaded as NULL and flagged): GHI/direct > 1500, DNI > 1400, diffuse > 1000, GTI > 1600 W/m², any negative irradiance, temperature outside -40…65 °C, RH outside 0…100 %, wind outside 0…75 m/s, PM outside 0…20000 µg/m³, and NASA `-999`.
* **Warning** (value kept and flagged):
  * radiation at night (sun below -2°)
  * GHI above 1.2 × extraterrestrial horizontal + 50
  * closure error |direct + diffuse − GHI| > max(20, 8 % GHI)
  * diffuse > GHI
  * PM2.5 > PM10

  Flags are recomputed idempotently when a time window is reprocessed. Summary view: `SELECT * FROM v_data_quality_summary;`

## Foreign-key normalisation
* New `regions` table. `renewable_projects.region_id` and `locations.region_id` reference it, replacing the free-text `region` column.
* `v_renewable_projects` gives the same columns as before, including `region` as text, for the dashboard.

## Test results (local PostgreSQL 16)
* Old-format files: 9 files ingested, 0 failed. Re-running inserted 0 new rows (idempotent).
* New-format files (synthetic, because the sandbox cannot reach the APIs): forecast with 2 models, satellite with 4 GTI configurations, NASA hourly with `-999` tail. All processed. Out-of-range RH and `-999` values were flagged.
* Full WebSocket path (server → consumer → raw_data → ETL): 76 messages, 0 failed.
* `test_*_upsert.py` (5 scripts) PASS, and `test_kapsarc_validation.py` 7/7 OK.

**Not tested live:** the real Open-Meteo / NASA API calls (the sandbox blocks those hosts). Run `python collector.py` once and check that each source prints "successful".

## Step 5 merged into this repository
* Dashboard files from the second repository are now in `dashboard/` (`app.py`, `pages/`, `utils/`, `tests/`, `requirements.txt`, `Dockerfile`). In the second repository they had been flattened into the project root, which broke the `from utils import ...` imports and overwrote the root `Dockerfile` / `requirements.txt`.
* Dashboard updated to the new schema:
  * `v_renewable_projects` for regions
  * forecast model filter on `weather_data`
  * `v_nasa_power_daily` (hourly NASA summed per day, wind at 10 m / 50 m)
  * wind height selector (10 / 80 / 180 m)
* New page **Forecast Accuracy**:
  * day-ahead GHI forecast vs satellite on matched daytime windows, with an MBE / RMSE table
  * comparison of the fixed panel with horizontal, vertical and dual-axis trackers
* `seed_demo_data.py` was dropped: the real ETL (`process_raw_data.py`) now fills every table the dashboard reads.
* A `dashboard` service was added to `docker-compose.yml` (port 8501).
* `pytest dashboard/tests` passes: 8 of 8 tests.
