# Data Sources Documentation
## Saudi Renewable Energy Resource Characterization Project

### 1. Project Overview

This project collects environmental and renewable energy data for two locations in Saudi Arabia:

- **Sakaka**
- **Dumat Al-Jandal**

The collected data will support the analysis of environmental conditions affecting renewable energy generation, including solar radiation, weather conditions, air quality, and renewable energy capacity.

### 2. Geographical Locations

| Location | Latitude | Longitude |
|---|---:|---:|
| Sakaka | 29.9697 | 40.2064 |
| Dumat Al-Jandal | 29.954878 | 39.909946 |

### 3. Data Sources

#### 3.1 Open-Meteo Weather API

- **API Name:** Open-Meteo Forecast API
- **Endpoint:** https://api.open-meteo.com/v1/forecast
- **Purpose:** Collect weather forecast data.
- **Collected Variables:**
  - Temperature at 2 meters (`temperature_2m`)
  - Relative humidity (`relative_humidity_2m`)
  - Wind speed at 10, 80 and 180 meters (`wind_speed_10m`, `wind_speed_80m`, `wind_speed_180m`), requested in m/s with `wind_speed_unit=ms` (the API default is km/h)
  - GHI as a backward average of the preceding hour (`shortwave_radiation`) and as an instantaneous value (`shortwave_radiation_instant`)
  - Direct radiation (`direct_radiation`), diffuse radiation (`diffuse_radiation`), DNI (`direct_normal_irradiance`)
  - GTI for the fixed 25° south-facing panel (`global_tilted_irradiance`, `tilt=25`, `azimuth=0`)
- **Models:** ECMWF IFS 0.25° (`ecmwf_ifs025`) and NCEP GFS (`gfs_seamless`), one request per model, stored together in one collector envelope with the forecast issue time (`forecast_issued_at_utc`).
- **Data Resolution:** Hourly.
- **Collection Period:** Two forecast days (lead day 0 = same day, lead day 1 = day-ahead).
- **Timezone:** Asia/Riyadh (converted to UTC with `utc_offset_seconds`).

#### 3.2 Open-Meteo Satellite Radiation API

- **API Name:** Open-Meteo Satellite Radiation API
- **Endpoint:** https://satellite-api.open-meteo.com/v1/archive
- **Purpose:** Collect satellite-based solar radiation data.
- **Collected Variables:**
  - Shortwave radiation (`shortwave_radiation`)
  - Direct radiation (`direct_radiation`)
  - Diffuse radiation (`diffuse_radiation`)
  - Direct normal irradiance (`direct_normal_irradiance`)
  - Global tilted irradiance (`global_tilted_irradiance`)
  - Instantaneous shortwave radiation (`shortwave_radiation_instant`)
- **Model:** Satellite Radiation Seamless.
- **Temporal Resolution:** Native.
- **Panel configurations (GTI):** four configurations from the `panel_configurations` table. Open-Meteo convention: azimuth 0° = South, -90° = East, 90° = West.
  - `fixed_25_south`: tilt 25°, azimuth 0°.
  - `horizontal_single_axis`: `tilt=nan`, azimuth 0° (up-down tracker).
  - `vertical_single_axis`: tilt 25°, `azimuth=nan` (east-west tracker).
  - `dual_axis`: `tilt=nan`, `azimuth=nan` (bi-axial tracker).
- **Native interval:** detected from consecutive timestamps (10 min for MTG, 15 min for MSG/IODC, 30 min for SARAH3), never hard-coded.
- **Timezone:** UTC.
- **Collection Period:** two days, from two days ago to yesterday. Overlapping downloads are merged with an upsert that keeps existing values when a later download has a gap.

#### 3.3 Open-Meteo Air Quality API

- **API Name:** Open-Meteo Air Quality API
- **Endpoint:** https://air-quality-api.open-meteo.com/v1/air-quality
- **Purpose:** Monitor air quality and dust-related conditions.
- **Collected Variables:**
  - PM10 (`pm10`)
  - PM2.5 (`pm2_5`)
  - Dust (`dust`)
- **Data Resolution:** Hourly.
- **Collection Period:** Two forecast days.
- **Timezone:** Asia/Riyadh.

#### 3.4 NASA POWER API

- **API Name:** NASA POWER Hourly Point API (the endpoint wrapped by `pvlib.iotools.get_nasa_power`; called directly so the untouched JSON is stored for provenance)
- **Endpoint:** https://power.larc.nasa.gov/api/temporal/hourly/point
- **Purpose:** Collect hourly solar and meteorological reanalysis data as an independent reference.
- **Collected Variables:**
  - All Sky Surface Shortwave Downward Irradiance (`ALLSKY_SFC_SW_DWN`), DNI (`ALLSKY_SFC_SW_DNI`), diffuse (`ALLSKY_SFC_SW_DIFF`)
  - Temperature at 2 meters (`T2M`)
  - Wind speed at 10 and 50 meters (`WS10M`, `WS50M`)
- **Community:** Renewable Energy (`RE`).
- **Temporal Resolution:** Hourly (keys `YYYYMMDDHH`).
- **Collection Period:** Seven days ending eight days before the current date. NASA POWER solar parameters are published with a delay of several days; the previous window (ending two days ago) returned only the fill value `-999`, so the radiation column was completely empty.
- **Format:** JSON.
- **Time Standard:** UTC.

#### 3.5 KAPSARC Renewable Energy Dataset

- **Dataset Name:** Saudi Arabia Planned and Installed Renewables by Project.
- **Purpose:** Provide information about renewable energy projects in Saudi Arabia.
- **Collected Information:**
  - Project name
  - Renewable energy type (Solar/Wind)
  - Capacity
  - Installation status
  - Year
  - Location
  - Data source
- **Dataset Format:** JSON.
- **Number of Records Collected:** 68.
- **Relevant Projects:**
  - Sakaka Solar Project: 300 MW.
  - Dumat Al-Jandal Wind Project: 400 MW.

**Note:** The dataset contains records from different sources and years. Repeated project records should not be treated as separate capacity additions or summed without verification.

### 4. Data Collection and Storage

A Python-based API Collector was developed to retrieve data from the selected APIs.

The collector performs the following tasks:

1. Sends HTTP requests to the selected APIs.
2. Retrieves data for Sakaka and Dumat Al-Jandal.
3. Checks the API responses for successful requests.
4. Saves the collected responses as JSON files.
5. Organizes the collected files inside the `data_sources` directory.

The collected files include:

- `Sakaka_weather_collected.json`
- `Dumat_Al_Jandal_weather_collected.json`
- `Sakaka_satellite_collected.json`
- `Dumat_Al_Jandal_satellite_collected.json`
- `Sakaka_air_quality_collected.json`
- `Dumat_Al_Jandal_air_quality_collected.json`
- `Sakaka_nasa_power_collected.json`
- `Dumat_Al_Jandal_nasa_power_collected.json`

The KAPSARC dataset is stored separately as `kapsarc_renewables.json`.

### 5. Data Collection and Update Mechanism

The project uses a Python-based collector to retrieve environmental data from four API sources for Sakaka and Dumat Al-Jandal.

The automated scheduler is configured to execute the collection pipeline every hour (3600 seconds).

The collection process includes:
- Retrieving two-day weather forecasts from Open-Meteo.
- Retrieving air quality forecasts from Open-Meteo.
- Retrieving satellite radiation data at its native temporal resolution.
- Retrieving daily meteorological and solar data from NASA POWER.
- Streaming the static KAPSARC renewable energy dataset through the WebSocket pipeline.

The KAPSARC dataset contains 68 project records. Each record is transmitted as an individual WebSocket message.

### 5.1 API Rate Limits and Retry Handling

The collector uses HTTP GET requests to retrieve data from the selected APIs.

To improve reliability, the HTTP session is configured with a retry strategy:

- Maximum of 3 retries.
- Exponential backoff using a backoff factor of 2.
- Retries for HTTP status codes 429, 500, 502, 503, and 504.
- Respect for the API-provided Retry-After header.
- Request timeouts are configured for API calls.

The collector handles request exceptions separately for each data source so that a failure in one source does not prevent attempts to collect data from the remaining sources.

The hourly collection schedule is designed to avoid unnecessary frequent requests. API-specific usage limits should be checked against the current provider documentation.

**API Usage Limitations:**

The project uses the selected APIs according to their publicly available access policies. Exact request quotas may vary by provider, service, and access plan. No specific numeric quota is assumed in this documentation.

The collector uses a one-hour execution interval, request timeouts, and retry handling for temporary HTTP errors to improve reliability and reduce unnecessary repeated requests.

### 5.2 Data Provenance and Source Update Characteristics

The project preserves the origin and context of collected data.

- Open-Meteo Weather and Air Quality APIs provide forecast data retrieved during each collection cycle.
- Open-Meteo Satellite Radiation provides historical satellite-based radiation data for the requested date.
- NASA POWER provides hourly historical solar and meteorological data, published with a delay of several days (`-999` = not yet available).

**Solar-specific provenance issues handled by the pipeline:**

1. **Backward-averaged vs instantaneous radiation.** `shortwave_radiation`, `direct_radiation`, `diffuse_radiation`, `direct_normal_irradiance` and `global_tilted_irradiance` are averages over the period *before* the timestamp (one hour for the forecast, the native 10/15/30-minute step for the satellite). `*_instant` values are the instantaneous, zenith-adjusted values at the timestamp. Every row stores the start of its averaging window (`radiation_period_start` / `avg_period_start`), and both kinds of value are kept in separate columns.
2. **Tilted-plane configuration.** GTI depends on the panel's tilt and azimuth. All configurations are stored in `panel_configurations`; setting `tilt` or `azimuth` to NULL (sent as `nan`) simulates horizontal single-axis, vertical single-axis, or dual-axis trackers.
3. **Day-ahead GHI MBE over matched daytime windows.** Satellite samples are averaged to the same (H-1h, H] window as the hourly forecast (`v_satellite_ghi_hourly`). Only complete windows with the sun above the horizon at the window midpoint are used (`v_ghi_forecast_vs_satellite`, `v_ghi_mbe`), so winter-night zeros do not dilute the error. The diluted all-hours MBE is reported next to it for comparison. `v_ghi_day_ahead_bias_corrected` subtracts the trailing 7-day daytime MBE known before the forecast was issued.
4. **Units.** Wind speed is requested in m/s; older files in km/h are converted using `hourly_units`.
- KAPSARC provides historical installed and planned renewable energy project information.

Collected API responses are saved as timestamped JSON files. The ingestion module stores the original payload, source information, filename, and payload hash in PostgreSQL.

The KAPSARC dataset is a static packaged dataset and is not automatically refreshed from its original portal during each hourly cycle. Its last reported update was April 3, 2024, and it is marked as discontinued.

### 6. Docker Containerization and Services

Docker and Docker Compose are used to containerize and orchestrate the project components.

The Docker Compose configuration includes the following services:

- **PostgreSQL:** Stores raw and processed project data.
- **Schema Init:** Initializes the database tables using `database/schema.sql`.
- **WebSocket Server:** Receives and relays messages between the producer and consumer.
- **Consumer:** Receives WebSocket messages and inserts raw payloads into PostgreSQL.
- **Scheduler:** Runs the collection and processing workflow every hour.
- **Collector:** Provides a manually executable collection service.

The Docker image includes the Python dependencies, application scripts, database schema, and the KAPSARC static dataset.

### 6.1 Database Structure and Relationships

The project uses PostgreSQL 16 as its relational database management system.

The database schema consists of twelve relational tables:

1. `regions`: Lookup table of administrative regions (foreign-key normalisation of the KAPSARC `location` text).
2. `locations`: Study locations, linked to `regions`.
3. `panel_configurations`: Fixed panel and tracker configurations used for GTI.
4. `raw_data`: Original JSON payloads received through the ingestion pipeline.
5. `weather_data`: Hourly forecasts per model (`forecast_model`) and lead day (`lead_day`).
6. `satellite_radiation`: Satellite irradiance at the native interval for the fixed reference panel.
7. `tilted_irradiance`: Satellite GTI for every panel / tracker configuration.
8. `air_quality`: Air quality observations.
9. `nasa_power_hourly`: Hourly NASA POWER data.
10. `nasa_power`: Legacy daily NASA POWER data (files collected before the hourly switch).
11. `renewable_projects`: KAPSARC projects, linked to `regions`.
12. `data_quality_flags`: Rule violations found during transformation.

Foreign key relationships connect the processed data tables to `locations`, `raw_data`, `regions` and `panel_configurations`. These relationships maintain referential integrity and preserve data provenance.

The ER diagram is generated from the live database by `database/generate_erd.py` and is provided in `database/renewable_energy_erd.png` (Graphviz source: `database/renewable_energy_erd.dot`). The older `renewable_energy_erd.pgerd` files describe the previous seven-table schema.

The schema is defined in `database/schema.sql`; analytics views (matched-window MBE, bias correction, data quality summary) are defined in `database/analytics_views.sql`.

### 7. Automated Data Ingestion

The scheduler coordinates the collection and ingestion pipeline.

The workflow is:

1. Execute the API collector.
2. Identify the latest collected JSON files.
3. Launch the WebSocket producer.
4. Transmit dynamic API datasets and KAPSARC records.
5. Verify that the expected messages have been stored in the raw database table.
6. Execute the data processing script to validate and transform pending records.

The scheduler is configured with an hourly interval of 3600 seconds.

### 8. WebSocket Data Streaming

The project implements a WebSocket-based streaming pipeline.

The main components are:

- **Producer:** Reads collected JSON files and the packaged KAPSARC dataset.
- **WebSocket Server:** Receives messages from the producer and relays them to connected consumers.
- **Consumer:** Receives JSON messages and forwards them to the ingestion logic.
- **Ingestion Module:** Calculates payload hashes and inserts raw records into PostgreSQL while preventing duplicate ingestion.

For KAPSARC, the producer sends the 68 project records individually rather than transmitting the entire dataset as one message.

### 9. Conclusion

The project integrates multiple environmental and renewable energy data sources for Sakaka and Dumat Al-Jandal.

The implemented architecture includes API data collection, Docker containerization, WebSocket-based data streaming, PostgreSQL storage, automated hourly orchestration, and data transformation.

The KAPSARC dataset is packaged inside the Docker image and transmitted through the WebSocket pipeline as 68 individual project records.

#### End-to-End Execution Verification

An end-to-end execution test was successfully performed on December 12, 2026.

The test results confirmed that:

- All 8 dynamic API data files were collected successfully for the two study locations.
- All 68 KAPSARC project records were transmitted through the WebSocket pipeline.
- All 76 expected WebSocket messages were successfully verified in PostgreSQL.
- The ETL process successfully processed all 8 dynamic data files.
- A total of 494 rows were attempted during data processing.
- No processing failures were reported.

The database verification also confirmed that all 68 KAPSARC project records were stored in the renewable_projects table and linked to raw_data records.

All 68 KAPSARC raw records had a processing status of "processed".

These results demonstrate that the main data collection, streaming, database ingestion, and ETL workflow operates successfully in the tested execution.

The scheduler is configured to repeat the ingestion cycle every hour (3600 seconds).

### 10. Data Quality Assessment

A data quality assessment was performed to evaluate the validity, completeness, and consistency of the collected API data and the KAPSARC renewable energy dataset.

#### 10.1 API Data Quality Results

The latest eight collected JSON files were checked for valid JSON formatting and missing values.

The results are summarized below:

| Data Source | Records per Variable | JSON Validity | Missing Values |
|---|---:|---|---:|
| Open-Meteo Weather API | 48 | Valid | 0 |
| Open-Meteo Air Quality API | 48 | Valid | 0 |
| Open-Meteo Satellite Radiation API | 144 | Valid | 0 |
| NASA POWER API | Daily data | Valid | 0 |

The checks confirmed that:

- Weather data contains 48 records for each hourly variable per location.
- Air quality data contains 48 records for each hourly variable per location.
- Satellite radiation data contains 144 records for each variable per location at native temporal resolution.
- NASA POWER responses contain valid JSON structures with no missing values detected by the quality check.

All eight latest API collection files passed the initial JSON validity and missing-value checks.

#### 10.2 KAPSARC Data Quality Results

The KAPSARC dataset contains 68 renewable energy project records.

The latest data quality check identified 18 missing values across 8 records.

| Field | Missing Values |
|---|---:|
| location | 8 |
| city | 8 |
| project_name | 2 |
| **Total** | **18** |

The missing values were retained in the original dataset. No missing locations or project names were filled using assumptions.

#### 10.3 Duplicate Record Assessment

A duplicate-candidate check identified 18 possible duplicate groups based on project name, energy type, capacity, and installation status.

These groups were treated as potential duplicates rather than confirmed duplicates because some records differ by reporting source, year, or city spelling.

The cleaned dataset contains 68 records and 0 exact duplicate records.

Original records were preserved to maintain data provenance and traceability.

#### 10.4 Relevant Renewable Energy Projects

Two relevant installed renewable energy projects were identified in the KAPSARC dataset:

| Project | Type | Capacity | Status | Year |
|---|---|---:|---|---:|
| Sakaka (Skaka) | Solar | 300 MW | Installed | 2021 |
| Dumat Al-Jandal | Wind | 400 MW | Installed | 2021 |

Repeated records for these projects were not summed as additional capacity.

#### 10.5 Data Quality Conclusion

The latest API collection files passed the initial JSON validity and missing-value checks.

The KAPSARC dataset contains 18 missing metadata values and 18 possible duplicate groups. However, the cleaned dataset contains no exact duplicate records.

Missing values and possible duplicate records were documented and preserved without making unsupported assumptions or automatically deleting original records.

These quality checks help maintain data reliability, consistency, and traceability during database integration and downstream analysis.

### 11. Automated Data Collection and Scheduling

The project uses Docker Compose Scheduler for automated data collection and processing.

**Scheduler Configuration:**

- **Service Name:** `scheduler`
- **Execution Script:** `scheduler.py`
- **Execution Interval:** Every 3600 seconds (1 hour).
- **Restart Policy:** `unless-stopped`
- **Dependencies:** The scheduler starts after the WebSocket consumer becomes healthy.

**Automated Workflow:**

The Docker Scheduler coordinates the complete pipeline, including API data collection, WebSocket transmission, database ingestion verification, and ETL processing.

The scheduler remains active as a Docker Compose service and automatically starts the next collection cycle after the configured hourly interval.

Docker Desktop is configured to start when the user signs in to Windows.

**Execution Verification:**

On December 12, 2026, the automated scheduler successfully completed an ingestion cycle:

- 8 dynamic API files collected.
- 68 KAPSARC records transmitted.
- 76 out of 76 expected messages verified in PostgreSQL.
- 8 files processed successfully by ETL.
- 494 rows attempted.
- 0 processing failures.

The previously configured Windows Task Scheduler task was disabled to avoid running a separate collector alongside the Docker Scheduler.

### 12. Timestamped Data Storage

The collector saves each collection result in a separate JSON file using a timestamp in its filename.

Example:

`Sakaka_weather_20261127_234439_collected.json`

This approach preserves previous collection snapshots instead of overwriting them. It also allows the latest collected files to be identified using their timestamps.

The timestamped files are stored in the `data_sources` directory, which is shared with the Docker container through a volume mount.

### 13. Latest Automated Data Quality Verification

The updated data quality script was executed on December 12, 2026, to validate the latest collected API files and the KAPSARC dataset.

**API Data Results:**

Eight latest timestamped JSON files were checked, covering four data sources for both Sakaka and Dumat Al-Jandal.

| Data Source | Records per Variable | JSON Validity | Missing Values |
|---|---:|---|---:|
| Weather API | 48 hourly records | Valid | 0 |
| Air Quality API | 48 hourly records | Valid | 0 |
| Satellite Radiation API | 144 native-resolution records | Valid | 0 |
| NASA POWER API | Daily records | Valid | 0 |

All eight API files passed the JSON validity and initial missing-value checks.

**KAPSARC Data Results:**

- Total records: 68.
- Total missing values: 18.
- Missing `location` values: 8.
- Missing `city` values: 8.
- Missing `project_name` values: 2.
- Possible duplicate groups: 18.
- Exact duplicate records in the cleaned dataset: 0.

The possible duplicate groups were not automatically deleted because records may differ by reporting source, year, or location spelling.

Original records were preserved to maintain data provenance and traceability.

**Conclusion:**

The API files passed the initial format and missing-value checks. KAPSARC missing values and possible duplicate groups were documented, while original records were preserved without unsupported assumptions.

### 14. KAPSARC Dataset Scope and Limitations

The KAPSARC dataset used in this project is named **Saudi Arabia Planned and Installed Renewables by Project**.

It provides information about renewable energy projects, including:
- Project name
- Energy type (solar or wind)
- Capacity in MW
- Installed or planned status
- Year and source
- Location and city

**Important Limitation:**

This dataset reports installed and planned project capacity. It does not provide actual electricity generation measurements (such as energy generated in MWh).

For example:
- Sakaka Solar: 300 MW installed capacity.
- Dumat Al-Jandal Wind: 400 MW installed capacity.

These values represent the projects' capacity, not the actual amount of electricity generated.

**Data Quality Notes:**

The collected dataset contains missing values and possible duplicate records. These records were documented during data quality verification and were preserved without automatically deleting or filling them.

**Source Limitation:**

The KAPSARC portal indicates that this dataset was last updated on April 3, 2024, and is marked as discontinued. Therefore, it should be treated as a historical project-capacity reference rather than a continuously updated source.

**Conclusion:**

The KAPSARC dataset is useful for describing renewable energy project capacity and status in Sakaka and Dumat Al-Jandal. However, it should not be used as a source of actual electricity generation data.

### 15. WebSocket and End-to-End Pipeline Testing

The WebSocket pipeline was tested as part of an end-to-end execution on December 12, 2026.

**Test Results:**

- Successfully connected the WebSocket Producer to the WebSocket Server.
- Identified and transmitted all 8 latest dynamic API data files.
- Transmitted all 68 KAPSARC project records individually.
- Verified that all 76 expected messages were received and stored in PostgreSQL.
- Successfully processed all 8 dynamic data files through the ETL process.
- Attempted 494 data rows.
- Reported 0 processing failures.

**Conclusion:**

The test verified the complete data pipeline, from data collection and WebSocket transmission to PostgreSQL ingestion and ETL processing.

The scheduler completed the tested ingestion cycle successfully and was configured to repeat the process every hour (3600 seconds).