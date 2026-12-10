
BEGIN;

SET TIME ZONE 'UTC';

-- 1. Monitoring Locations
CREATE TABLE IF NOT EXISTS locations (
    location_id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    location_name VARCHAR(100) NOT NULL UNIQUE,
    latitude NUMERIC(9,6) NOT NULL
        CHECK (latitude BETWEEN -90 AND 90),
    longitude NUMERIC(9,6) NOT NULL
        CHECK (longitude BETWEEN -180 AND 180),
    energy_type VARCHAR(20) NOT NULL
        CHECK (energy_type IN ('Solar', 'Wind'))
);

-- 2. Raw Data Storage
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

-- 3. Weather Forecast Data
CREATE TABLE IF NOT EXISTS weather_data (
    weather_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    location_id INTEGER NOT NULL REFERENCES locations(location_id),
    raw_id BIGINT NOT NULL REFERENCES raw_data(raw_id),
    observation_time TIMESTAMPTZ NOT NULL,
    temperature_2m_c DOUBLE PRECISION,
    relative_humidity_2m_pct DOUBLE PRECISION
        CHECK (relative_humidity_2m_pct BETWEEN 0 AND 100),
    wind_speed_10m_ms DOUBLE PRECISION
        CHECK (wind_speed_10m_ms >= 0),
    shortwave_radiation_wm2 DOUBLE PRECISION
        CHECK (shortwave_radiation_wm2 >= 0),
    UNIQUE (location_id, observation_time)
);

-- 4. Satellite Radiation Data
CREATE TABLE IF NOT EXISTS satellite_radiation (
    radiation_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    location_id INTEGER NOT NULL REFERENCES locations(location_id),
    raw_id BIGINT NOT NULL REFERENCES raw_data(raw_id),
    observation_time TIMESTAMPTZ NOT NULL,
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
    tilt_deg NUMERIC(5,2) NOT NULL
        CHECK (tilt_deg BETWEEN 0 AND 90),
    azimuth_deg NUMERIC(6,2) NOT NULL
        CHECK (azimuth_deg BETWEEN -180 AND 180),
    interval_minutes SMALLINT NOT NULL
        CHECK (interval_minutes > 0),
    UNIQUE (
        location_id,
        observation_time,
        tilt_deg,
        azimuth_deg,
        interval_minutes
    )
);

-- 5. Air Quality Data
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

-- 6. NASA POWER Daily Data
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

-- 7. Renewable Energy Projects
CREATE TABLE IF NOT EXISTS renewable_projects (
    project_record_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    raw_id BIGINT NOT NULL REFERENCES raw_data(raw_id),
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
    region VARCHAR(150),
    city VARCHAR(150),
    UNIQUE NULLS NOT DISTINCT (
        year,
        source,
        project_name,
        energy_type,
        capacity_mw,
        project_status,
        region,
        city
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

CREATE INDEX IF NOT EXISTS idx_air_quality_raw_id
    ON air_quality (raw_id);

CREATE INDEX IF NOT EXISTS idx_nasa_raw_id
    ON nasa_power (raw_id);

CREATE INDEX IF NOT EXISTS idx_projects_raw_id
    ON renewable_projects (raw_id);

-- Initial Monitoring Locations
INSERT INTO locations (
    location_name,
    latitude,
    longitude,
    energy_type
)
VALUES
    ('Sakaka', 29.969700, 40.206400, 'Solar'),
    ('Dumat_Al_Jandal', 29.954878, 39.909946, 'Wind')
ON CONFLICT (location_name) DO NOTHING;

COMMIT;
