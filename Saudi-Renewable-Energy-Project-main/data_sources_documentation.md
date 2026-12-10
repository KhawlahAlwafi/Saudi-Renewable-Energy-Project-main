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
  - Wind speed at 10 meters (`wind_speed_10m`)
  - Shortwave radiation (`shortwave_radiation`)
- **Data Resolution:** Hourly.
- **Collection Period:** Two forecast days.
- **Timezone:** Asia/Riyadh.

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
- **Panel Tilt:** 25 degrees.
- **Panel Azimuth:** 0 degrees.
- **Timezone:** UTC.
- **Collection Period:** One day, two days before the current date.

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

- **API Name:** NASA POWER Daily Point API
- **Endpoint:** https://power.larc.nasa.gov/api/temporal/daily/point
- **Purpose:** Collect daily solar and meteorological data.
- **Collected Variables:**
  - All Sky Surface Shortwave Downward Irradiance (`ALLSKY_SFC_SW_DWN`)
  - Temperature at 2 meters (`T2M`)
  - Wind speed at 2 meters (`WS2M`)
- **Community:** Renewable Energy (`RE`).
- **Temporal Resolution:** Daily.
- **Collection Period:** Seven days, ending two days before the current date.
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

### 5. Data Update Mechanism

The Python Collector uses dynamic date parameters for Satellite Radiation and NASA POWER data.

- Weather and Air Quality APIs retrieve a rolling two-day forecast whenever the collector runs.
- Satellite Radiation data is requested for a date two days before the current date.
- NASA POWER retrieves a rolling seven-day period ending two days before the current date.
- KAPSARC data is currently stored as a collected JSON dataset and is not automatically refreshed by the collector.

**Note:** The collector currently runs when manually executed. Automatic hourly scheduling is a planned integration task and has not yet been configured.

### 6. Docker Containerization

Docker was used to package the Python Collector and its dependencies.

Project Docker files:

- `Dockerfile`
- `docker-compose.yml`
- `requirements.txt`

Docker Compose is used to build and run the Collector service.

A volume mapping connects the local `data_sources` directory to `/app/data_sources` inside the container, allowing collected JSON files to remain accessible on the host machine.

### 7. API Testing Results

All four API collection functions were tested successfully for both locations.

| API | Sakaka | Dumat Al-Jandal |
|---|---|---|
| Weather API | Successful | Successful |
| Satellite Radiation API | Successful | Successful |
| Air Quality API | Successful | Successful |
| NASA POWER API | Successful | Successful |

The tests confirmed that the APIs returned data successfully and the Collector saved the responses as JSON files.

Additional testing confirmed that:

- The Docker image builds successfully.
- The Collector runs successfully inside Docker.
- Docker Compose runs the Collector successfully.
- The WebSocket Producer file and its required library are included in the Docker image.

### 8. WebSocket Producer

A Python WebSocket Producer was developed to read the collected JSON files and send them to a WebSocket Server.

- **Protocol:** WebSocket
- **Proposed Server Address:** `ws://localhost:8765`
- **Message Format:** JSON
- **Producer File:** `websocket_producer.py`

The Producer code has been prepared and checked. Actual message transmission is pending the availability of the receiving WebSocket Server.

### 9. Conclusion

The data collection component has been implemented and tested for the selected locations. The project currently supports weather, satellite radiation, air quality, NASA POWER, and KAPSARC data collection.

Docker and Docker Compose have also been configured and tested. Further integration work includes connecting the WebSocket Producer to the receiving server and implementing automated data ingestion.

### 10. Data Quality Assessment

A data quality check was performed on the collected JSON files.

**API Data Quality Results**

- Weather API: Valid JSON files with 48 hourly records per variable for each location and no missing values.
- Air Quality API: Valid JSON files with 48 hourly records per variable for each location and no missing values.
- Satellite Radiation API: Valid JSON files with 144 native-resolution records per variable for each location and no missing values.
- NASA POWER API: Valid JSON files with no null values detected by the initial recursive check.

**KAPSARC Data Quality Results**

The KAPSARC dataset contains 68 records. The quality check identified 18 missing values across 8 records:

| Field | Missing Values |
|---|---:|
| location | 9 |
| city | 9 |
| project_name | 2 |
| Total | 18 |

The missing values were retained in the original dataset. No missing locations or project names were filled using assumptions.

**Duplicate Record Assessment**

A duplicate-candidate check identified 18 groups of records sharing the same project name, energy type, capacity, and installation status.

Several projects appear multiple times because they are reported by different sources, including the Ministry of Energy, GASTAT, SEC, Vision2030, and the Ministry of Investment of Saudi Arabia.

These records are treated as potential duplicates rather than automatically deleted records. Original source and year information are retained to support traceability.

**Relevant Project Records**

Two relevant installed renewable energy projects were identified:

| Project | Type | Capacity | Status | Year |
|---|---|---:|---|---:|
| Sakaka (Skaka) | Solar | 300 MW | Installed | 2021 |
| Dumat Al-Jandal | Wind | 400 MW | Installed | 2021 |

Repeated records for these projects are not summed as additional capacity.

**Data Quality Conclusion**

The API-collected files passed the initial JSON validity and null-value checks. The KAPSARC dataset contains missing metadata and potential duplicate records that must be considered during downstream analysis and database integration.

### 11. Automated Data Collection and Scheduling

The data collection process was automated using Windows Task Scheduler.

**Task Configuration:**
- Task Name: Renewable Energy Hourly Collector
- Execution Frequency: Every hour
- Execution Command: `docker compose run --rm collector`
- Working Directory: `C:\Users\Itskhokh\Desktop\Renewable_Energy_Project`
- Docker Executable: Docker Desktop CLI

**Execution Verification:**

The scheduled task was tested manually through Task Scheduler. The execution history confirmed that the task started, executed its action, and completed successfully.

The recorded ResultCode was `0`, indicating successful execution.

### 12. Timestamped Data Storage

The collector saves each collection result in a separate JSON file using a timestamp in its filename.

Example:

`Sakaka_weather_20261127_234439_collected.json`

This approach preserves previous collection snapshots instead of overwriting them. It also allows the latest collected files to be identified using their timestamps.

The timestamped files are stored in the `data_sources` directory, which is shared with the Docker container through a volume mount.

### 13. Latest Automated Data Quality Verification

The updated data quality script was executed to validate the latest timestamped collection files.

**API Data Results:**

Eight latest files were identified and checked, covering four data sources for both Sakaka and Dumat Al-Jandal.

- Weather: 48 records per hourly variable for each location.
- Satellite Radiation: 144 native-resolution records per variable for each location.
- Air Quality: 48 records per hourly variable for each location.
- NASA POWER: Valid JSON structure with no detected null values.

All eight files had valid JSON formatting and zero detected null values.

**KAPSARC Data Results:**

- Total records: 68.
- Total missing values: 18.
- Missing fields: location (9), city (9), and project_name (2).
- Eighteen possible duplicate groups were identified based on project name, energy type, capacity, and project status.

These groups were treated as possible duplicates rather than confirmed duplicates. Original records were preserved because some entries differ by year, reporting source, or city spelling.

**Conclusion:**

The latest API collection files passed the JSON format and null-value checks. KAPSARC missing values and possible duplicate records were documented for further review without modifying the original source data.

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

### WebSocket Producer Testing

The WebSocket Producer was tested successfully with the WebSocket Server.

Test Results:
- Successfully connected to the WebSocket Server.
- Identified 8 latest timestamped data files.
- Sent all 8 files successfully.
- The server confirmed receiving 8 messages.
- The connection closed normally after transmission.

Conclusion:
The WebSocket Producer successfully transmitted the collected data files to the WebSocket Server. Database ingestion was not included in this test.