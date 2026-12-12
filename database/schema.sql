
BEGIN;

SET TIME ZONE 'UTC';

-- 0. Administrative Regions (lookup table, normalises KAPSARC regions)
CREATE TABLE IF NOT EXISTS regions (
    region_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    region_name VARCHAR(150) NOT NULL UNIQUE
);

-- 1. Monitoring Locations
CREATE TABLE IF NOT EXISTS locations (
    location_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    location_name VARCHAR(100) NOT NULL UNIQUE,
    region_id INTEGER REFERENCES regions(region_id),
    latitude NUMERIC(9,6) NOT NULL
        CHECK (latitude BETWEEN -90 AND 90),
    longitude NUMERIC(9,6) NOT NULL
        CHECK (longitude BETWEEN -180 AND 180),
    energy_type VARCHAR(20) NOT NULL
        CHECK (energy_type IN ('Solar', 'Wind'))
);

-- 2. PV Panel / Tracker Configurations used for global_tilted_irradiance.
-- Open-Meteo convention: azimuth 0 = South, -90 = East, 90 = West.
-- tilt = NULL  -> sent as tilt=nan    -> horizontal single-axis tracker (up-down)
-- azimuth NULL -> sent as azimuth=nan -> vertical single-axis tracker (east-west)
-- both NULL    -> bi-axial (dual-axis) tracker
CREATE TABLE IF NOT EXISTS panel_configurations (
    config_id SMALLINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    config_name VARCHAR(50) NOT NULL UNIQUE,
    tracking_mode VARCHAR(30) NOT NULL
        CHECK (tracking_mode IN (
            'fixed', 'horizontal_single_axis',
            'vertical_single_axis', 'dual_axis'
        )),
    tilt_deg NUMERIC(5,2)
        CHECK (tilt_deg BETWEEN 0 AND 90),
    azimuth_deg NUMERIC(6,2)
        CHECK (azimuth_deg BETWEEN -180 AND 180),
    CHECK (
        (tracking_mode = 'fixed'
            AND tilt_deg IS NOT NULL AND azimuth_deg IS NOT NULL)
        OR (tracking_mode = 'horizontal_single_axis'
            AND tilt_deg IS NULL AND azimuth_deg IS NOT NULL)
        OR (tracking_mode = 'vertical_single_axis'
            AND tilt_deg IS NOT NULL AND azimuth_deg IS NULL)
        OR (tracking_mode = 'dual_axis'
            AND tilt_deg IS NULL AND azimuth_deg IS NULL)
    )
);

-- 3. Raw Data Storage
CREATE TABLE IF NOT EXISTS raw_data (
    raw_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    location_id INTEGER REFERENCES locations(location_id),
    source VARCHAR(50) NOT NULL
        CHECK (source IN (
            'open_meteo_weather',
            'open_meteo_satellite',
            'open_meteo_air_quality',
            'nasa_power',
            'kapsarc'
        )),
    filename TEXT NOT NULL,
    payload JSONB NOT NULL,
    payload_hash VARCHAR(64) NOT NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    processed_at TIMESTAMPTZ,
    processing_status VARCHAR(20) NOT NULL DEFAULT 'pending'
        CHECK (processing_status IN (
            'pending', 'processed', 'failed'
        )),
    error_message TEXT,
    UNIQUE (filename, payload_hash),
    CHECK (
        (source = 'kapsarc' AND location_id IS NULL)
        OR
        (source <> 'kapsarc' AND location_id IS NOT NULL)
    )
);

-- 4. Weather Forecast Data (Open-Meteo Forecast API, one row per model)
-- lead_day = local forecast date - local issue date (0 = same day, 1 = day-ahead).
-- The upsert keeps the newest issue for each (model, hour, lead_day), so a
-- day-ahead forecast is never overwritten by a later same-day forecast.
CREATE TABLE IF NOT EXISTS weather_data (
    weather_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    location_id INTEGER NOT NULL REFERENCES locations(location_id),
    raw_id BIGINT NOT NULL REFERENCES raw_data(raw_id),
    gti_config_id SMALLINT REFERENCES panel_configurations(config_id),
    forecast_model VARCHAR(40) NOT NULL,
    observation_time TIMESTAMPTZ NOT NULL,
    radiation_period_start TIMESTAMPTZ NOT NULL,
    forecast_issued_at TIMESTAMPTZ NOT NULL,
    lead_day SMALLINT NOT NULL
        CHECK (lead_day BETWEEN -7 AND 16),
    temperature_2m_c DOUBLE PRECISION,
    relative_humidity_2m_pct DOUBLE PRECISION
        CHECK (relative_humidity_2m_pct BETWEEN 0 AND 100),
    wind_speed_10m_ms DOUBLE PRECISION
        CHECK (wind_speed_10m_ms >= 0),
    wind_speed_80m_ms DOUBLE PRECISION
        CHECK (wind_speed_80m_ms >= 0),
    wind_speed_180m_ms DOUBLE PRECISION
        CHECK (wind_speed_180m_ms >= 0),
    shortwave_radiation_wm2 DOUBLE PRECISION
        CHECK (shortwave_radiation_wm2 >= 0),
    shortwave_radiation_instant_wm2 DOUBLE PRECISION
        CHECK (shortwave_radiation_instant_wm2 >= 0),
    direct_radiation_wm2 DOUBLE PRECISION
        CHECK (direct_radiation_wm2 >= 0),
    diffuse_radiation_wm2 DOUBLE PRECISION
        CHECK (diffuse_radiation_wm2 >= 0),
    direct_normal_irradiance_wm2 DOUBLE PRECISION
        CHECK (direct_normal_irradiance_wm2 >= 0),
    global_tilted_irradiance_wm2 DOUBLE PRECISION
        CHECK (global_tilted_irradiance_wm2 >= 0),
    UNIQUE (location_id, forecast_model, observation_time, lead_day)
);

COMMENT ON COLUMN weather_data.shortwave_radiation_wm2 IS
    'GHI, backward average over the preceding hour (radiation_period_start, observation_time].';
COMMENT ON COLUMN weather_data.shortwave_radiation_instant_wm2 IS
    'GHI, instantaneous zenith-adjusted value at observation_time.';

-- 5. Satellite Radiation Data (Open-Meteo Satellite Radiation API)
-- Holds the fixed reference panel; tracker GTI is in tilted_irradiance.
CREATE TABLE IF NOT EXISTS satellite_radiation (
    radiation_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    location_id INTEGER NOT NULL REFERENCES locations(location_id),
    raw_id BIGINT NOT NULL REFERENCES raw_data(raw_id),
    observation_time TIMESTAMPTZ NOT NULL,
    avg_period_start TIMESTAMPTZ NOT NULL,
    shortwave_radiation_wm2 DOUBLE PRECISION
        CHECK (shortwave_radiation_wm2 >= 0),
    direct_radiation_wm2 DOUBLE PRECISION
        CHECK (direct_radiation_wm2 >= 0),
    diffuse_radiation_wm2 DOUBLE PRECISION
        CHECK (diffuse_radiation_wm2 >= 0),
    direct_normal_irradiance_wm2 DOUBLE PRECISION
        CHECK (direct_normal_irradiance_wm2 >= 0),
    global_tilted_irradiance_wm2 DOUBLE PRECISION
        CHECK (global_tilted_irradiance_wm2 >= 0),
    shortwave_radiation_instant_wm2 DOUBLE PRECISION
        CHECK (shortwave_radiation_instant_wm2 >= 0),
    tilt_deg NUMERIC(5,2)
        CHECK (tilt_deg BETWEEN 0 AND 90),
    azimuth_deg NUMERIC(6,2)
        CHECK (azimuth_deg BETWEEN -180 AND 180),
    interval_minutes SMALLINT NOT NULL
        CHECK (interval_minutes > 0),
    UNIQUE NULLS NOT DISTINCT (
        location_id,
        observation_time,
        tilt_deg,
        azimuth_deg,
        interval_minutes
    )
);

COMMENT ON COLUMN satellite_radiation.shortwave_radiation_wm2 IS
    'GHI, backward average over the native interval (avg_period_start, observation_time].';
COMMENT ON COLUMN satellite_radiation.shortwave_radiation_instant_wm2 IS
    'GHI, instantaneous zenith-adjusted value at observation_time.';

-- 6. Tilted Irradiance per Panel / Tracker Configuration (satellite)
CREATE TABLE IF NOT EXISTS tilted_irradiance (
    tilted_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    location_id INTEGER NOT NULL REFERENCES locations(location_id),
    raw_id BIGINT NOT NULL REFERENCES raw_data(raw_id),
    config_id SMALLINT NOT NULL REFERENCES panel_configurations(config_id),
    observation_time TIMESTAMPTZ NOT NULL,
    avg_period_start TIMESTAMPTZ NOT NULL,
    interval_minutes SMALLINT NOT NULL
        CHECK (interval_minutes > 0),
    global_tilted_irradiance_wm2 DOUBLE PRECISION
        CHECK (global_tilted_irradiance_wm2 >= 0),
    global_tilted_irradiance_instant_wm2 DOUBLE PRECISION
        CHECK (global_tilted_irradiance_instant_wm2 >= 0),
    UNIQUE (location_id, config_id, observation_time, interval_minutes)
);

-- 7. Air Quality Data
CREATE TABLE IF NOT EXISTS air_quality (
    air_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    location_id INTEGER NOT NULL REFERENCES locations(location_id),
    raw_id BIGINT NOT NULL REFERENCES raw_data(raw_id),
    observation_time TIMESTAMPTZ NOT NULL,
    pm10_ugm3 DOUBLE PRECISION
        CHECK (pm10_ugm3 >= 0),
    pm2_5_ugm3 DOUBLE PRECISION
        CHECK (pm2_5_ugm3 >= 0),
    dust_ugm3 DOUBLE PRECISION
        CHECK (dust_ugm3 >= 0),
    UNIQUE (location_id, observation_time)
);

-- 8. NASA POWER Daily Data (legacy payloads collected before the hourly switch)
CREATE TABLE IF NOT EXISTS nasa_power (
    nasa_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    location_id INTEGER NOT NULL REFERENCES locations(location_id),
    raw_id BIGINT NOT NULL REFERENCES raw_data(raw_id),
    observation_date DATE NOT NULL,
    allsky_sfc_sw_dwn_kwh_m2_day DOUBLE PRECISION
        CHECK (allsky_sfc_sw_dwn_kwh_m2_day >= 0),
    t2m_c DOUBLE PRECISION,
    ws2m_ms DOUBLE PRECISION
        CHECK (ws2m_ms >= 0),
    UNIQUE (location_id, observation_date)
);

-- 9. NASA POWER Hourly Data (temporal/hourly/point, community=RE, UTC)
-- Hourly ALLSKY_SFC_SW_* are reported in Wh/m^2 per hour = mean W/m^2.
CREATE TABLE IF NOT EXISTS nasa_power_hourly (
    nasa_hourly_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    location_id INTEGER NOT NULL REFERENCES locations(location_id),
    raw_id BIGINT NOT NULL REFERENCES raw_data(raw_id),
    observation_time TIMESTAMPTZ NOT NULL,
    allsky_sfc_sw_dwn_wm2 DOUBLE PRECISION
        CHECK (allsky_sfc_sw_dwn_wm2 >= 0),
    allsky_sfc_sw_dni_wm2 DOUBLE PRECISION
        CHECK (allsky_sfc_sw_dni_wm2 >= 0),
    allsky_sfc_sw_diff_wm2 DOUBLE PRECISION
        CHECK (allsky_sfc_sw_diff_wm2 >= 0),
    t2m_c DOUBLE PRECISION,
    ws10m_ms DOUBLE PRECISION
        CHECK (ws10m_ms >= 0),
    ws50m_ms DOUBLE PRECISION
        CHECK (ws50m_ms >= 0),
    UNIQUE (location_id, observation_time)
);

-- 10. Renewable Energy Projects (KAPSARC)
-- Natural key excludes capacity, so a revised capacity UPDATES the row.
CREATE TABLE IF NOT EXISTS renewable_projects (
    project_record_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    raw_id BIGINT NOT NULL REFERENCES raw_data(raw_id),
    region_id INTEGER REFERENCES regions(region_id),
    year SMALLINT NOT NULL
        CHECK (year BETWEEN 1900 AND 2100),
    source VARCHAR(200) NOT NULL,
    project_name VARCHAR(200),
    energy_type VARCHAR(30) NOT NULL
        CHECK (energy_type IN ('Solar', 'Wind', 'Solar + Wind')),
    capacity_mw NUMERIC(15,3) NOT NULL
        CHECK (capacity_mw >= 0),
    project_status VARCHAR(20) NOT NULL
        CHECK (project_status IN ('Installed', 'Planned')),
    city VARCHAR(150),
    UNIQUE NULLS NOT DISTINCT (
        year,
        source,
        project_name,
        energy_type,
        project_status,
        region_id,
        city
    )
);

-- 11. Data Quality Flags (physical-range and consistency rule violations)
-- severity 'rejected' = value was set to NULL before loading;
-- severity 'warning'  = value kept but suspicious.
CREATE TABLE IF NOT EXISTS data_quality_flags (
    flag_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    raw_id BIGINT NOT NULL REFERENCES raw_data(raw_id),
    location_id INTEGER REFERENCES locations(location_id),
    target_table VARCHAR(50) NOT NULL,
    observation_time TIMESTAMPTZ,
    variant VARCHAR(50) NOT NULL DEFAULT '',
    rule_name VARCHAR(80) NOT NULL,
    severity VARCHAR(10) NOT NULL
        CHECK (severity IN ('warning', 'rejected')),
    field_name VARCHAR(80) NOT NULL DEFAULT '',
    observed_value DOUBLE PRECISION,
    details TEXT,
    flagged_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE NULLS NOT DISTINCT (
        target_table, location_id, observation_time,
        variant, rule_name, field_name
    )
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_raw_data_status
    ON raw_data (processing_status, received_at);
CREATE INDEX IF NOT EXISTS idx_raw_data_location
    ON raw_data (location_id);
CREATE INDEX IF NOT EXISTS idx_weather_raw_id
    ON weather_data (raw_id);
CREATE INDEX IF NOT EXISTS idx_satellite_raw_id
    ON satellite_radiation (raw_id);
CREATE INDEX IF NOT EXISTS idx_satellite_loc_time
    ON satellite_radiation (location_id, observation_time);
CREATE INDEX IF NOT EXISTS idx_tilted_raw_id
    ON tilted_irradiance (raw_id);
CREATE INDEX IF NOT EXISTS idx_air_quality_raw_id
    ON air_quality (raw_id);
CREATE INDEX IF NOT EXISTS idx_nasa_raw_id
    ON nasa_power (raw_id);
CREATE INDEX IF NOT EXISTS idx_nasa_hourly_raw_id
    ON nasa_power_hourly (raw_id);
CREATE INDEX IF NOT EXISTS idx_projects_raw_id
    ON renewable_projects (raw_id);
CREATE INDEX IF NOT EXISTS idx_projects_region
    ON renewable_projects (region_id);
CREATE INDEX IF NOT EXISTS idx_dq_flags_raw_id
    ON data_quality_flags (raw_id);

-- Seed data
INSERT INTO regions (region_name)
VALUES
    ('Al-Jawf Province'), ('Riyadh Province'), ('Makkah Province'),
    ('Madinah Province'), ('Northern Borders Province'),
    ('Al-Qassim Province'), ('Hail Province'), ('Tabuk Province'),
    ('Eastern Province')
ON CONFLICT (region_name) DO NOTHING;

INSERT INTO locations (
    location_name, region_id, latitude, longitude, energy_type
)
SELECT v.location_name, r.region_id, v.latitude, v.longitude, v.energy_type
FROM (VALUES
    ('Sakaka', 29.969700, 40.206400, 'Solar'),
    ('Dumat_Al_Jandal', 29.954878, 39.909946, 'Wind')
) AS v(location_name, latitude, longitude, energy_type)
JOIN regions r ON r.region_name = 'Al-Jawf Province'
ON CONFLICT (location_name) DO NOTHING;

INSERT INTO panel_configurations (
    config_name, tracking_mode, tilt_deg, azimuth_deg
)
VALUES
    ('fixed_25_south', 'fixed', 25, 0),
    ('horizontal_single_axis', 'horizontal_single_axis', NULL, 0),
    ('vertical_single_axis', 'vertical_single_axis', 25, NULL),
    ('dual_axis', 'dual_axis', NULL, NULL)
ON CONFLICT (config_name) DO NOTHING;

COMMIT;
