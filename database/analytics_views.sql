-- Analytics views: matched-window GHI comparison and day-ahead MBE.
-- Re-runnable (CREATE OR REPLACE). Applied after schema.sql.

BEGIN;

SET TIME ZONE 'UTC';

-- Solar elevation angle in degrees (NOAA general solar position equations).
CREATE OR REPLACE FUNCTION solar_elevation_deg(
    lat DOUBLE PRECISION,
    lon DOUBLE PRECISION,
    ts TIMESTAMPTZ
) RETURNS DOUBLE PRECISION
LANGUAGE sql IMMUTABLE AS $$
    WITH t AS (
        SELECT
            EXTRACT(DOY FROM ts AT TIME ZONE 'UTC') AS doy,
            EXTRACT(EPOCH FROM (ts AT TIME ZONE 'UTC')
                - date_trunc('day', ts AT TIME ZONE 'UTC')) / 3600.0 AS hr
    ), g AS (
        SELECT hr, 2 * pi() / 365 * (doy - 1 + (hr - 12) / 24) AS gamma FROM t
    ), s AS (
        SELECT
            hr,
            229.18 * (0.000075 + 0.001868 * cos(gamma) - 0.032077 * sin(gamma)
                - 0.014615 * cos(2 * gamma) - 0.040849 * sin(2 * gamma)) AS eqtime,
            0.006918 - 0.399912 * cos(gamma) + 0.070257 * sin(gamma)
                - 0.006758 * cos(2 * gamma) + 0.000907 * sin(2 * gamma)
                - 0.002697 * cos(3 * gamma) + 0.00148 * sin(3 * gamma) AS decl
        FROM g
    )
    SELECT 90 - degrees(acos(greatest(-1.0, least(1.0,
        sin(radians(lat)) * sin(decl)
        + cos(radians(lat)) * cos(decl)
          * cos(radians((hr * 60 + eqtime + 4 * lon) / 4 - 180))
    ))))
    FROM s;
$$;

-- 1. Satellite GHI re-aggregated to the forecast's hourly window.
-- Forecast shortwave_radiation at hour H is the mean over (H-1h, H].
-- A satellite sample labelled T is the mean over (T-interval, T], so the
-- samples labelled in (H-1h, H] cover exactly the same window.
CREATE OR REPLACE VIEW v_satellite_ghi_hourly AS
SELECT
    s.location_id,
    date_trunc('hour', s.observation_time - INTERVAL '1 microsecond')
        + INTERVAL '1 hour' AS hour_end,
    AVG(s.shortwave_radiation_wm2) AS sat_ghi_wm2,
    COUNT(s.shortwave_radiation_wm2) AS n_samples,
    MAX(s.interval_minutes) AS interval_minutes,
    COUNT(s.shortwave_radiation_wm2)
        = 60 / MAX(s.interval_minutes) AS window_complete
FROM satellite_radiation s
GROUP BY 1, 2;

-- 2. Forecast vs satellite on matched hourly windows, with a daytime flag
--    computed from solar geometry at the middle of the window.
CREATE OR REPLACE VIEW v_ghi_forecast_vs_satellite AS
SELECT
    w.location_id,
    l.location_name,
    w.forecast_model,
    w.lead_day,
    w.forecast_issued_at,
    w.observation_time AS hour_end,
    w.shortwave_radiation_wm2 AS forecast_ghi_wm2,
    sat.sat_ghi_wm2,
    w.shortwave_radiation_wm2 - sat.sat_ghi_wm2 AS error_wm2,
    solar_elevation_deg(
        l.latitude::float8, l.longitude::float8,
        w.observation_time - INTERVAL '30 minutes'
    ) AS solar_elevation_mid_deg,
    solar_elevation_deg(
        l.latitude::float8, l.longitude::float8,
        w.observation_time - INTERVAL '30 minutes'
    ) > 0 AS is_daytime,
    sat.window_complete
FROM weather_data w
JOIN locations l ON l.location_id = w.location_id
JOIN v_satellite_ghi_hourly sat
    ON sat.location_id = w.location_id
   AND sat.hour_end = w.observation_time
WHERE w.shortwave_radiation_wm2 IS NOT NULL
  AND sat.sat_ghi_wm2 IS NOT NULL;

-- 3. Mean Bias Error per location / model / lead day.
-- mbe_daytime_wm2 uses daytime hours only; mbe_all_hours_wm2 is shown only
-- to demonstrate how night-time zeros dilute the error.
CREATE OR REPLACE VIEW v_ghi_mbe AS
SELECT
    location_name,
    forecast_model,
    lead_day,
    MIN(hour_end) AS first_hour,
    MAX(hour_end) AS last_hour,
    COUNT(*) FILTER (WHERE is_daytime) AS n_daytime_hours,
    ROUND(AVG(error_wm2) FILTER (WHERE is_daytime)::numeric, 2)
        AS mbe_daytime_wm2,
    ROUND((100 * AVG(error_wm2) FILTER (WHERE is_daytime)
        / NULLIF(AVG(sat_ghi_wm2) FILTER (WHERE is_daytime), 0))::numeric, 2)
        AS rel_mbe_daytime_pct,
    ROUND(SQRT(AVG(error_wm2 ^ 2) FILTER (WHERE is_daytime))::numeric, 2)
        AS rmse_daytime_wm2,
    COUNT(*) AS n_all_hours,
    ROUND(AVG(error_wm2)::numeric, 2) AS mbe_all_hours_wm2
FROM v_ghi_forecast_vs_satellite
WHERE window_complete
GROUP BY location_name, forecast_model, lead_day;

-- 4. Day-ahead (lead_day = 1) GHI forecast corrected with the trailing
--    7-day daytime MBE that was known before the forecast was issued
--    (no look-ahead). Night hours are left unchanged (0).
CREATE OR REPLACE VIEW v_ghi_day_ahead_bias_corrected AS
SELECT
    w.location_id,
    l.location_name,
    w.forecast_model,
    w.observation_time AS hour_end,
    w.forecast_issued_at,
    w.shortwave_radiation_wm2 AS forecast_ghi_wm2,
    b.trailing_mbe_wm2,
    b.n_hours AS trailing_n_hours,
    CASE
        WHEN b.trailing_mbe_wm2 IS NULL
             OR w.shortwave_radiation_wm2 IS NULL
             OR w.shortwave_radiation_wm2 = 0
            THEN w.shortwave_radiation_wm2
        ELSE GREATEST(w.shortwave_radiation_wm2 - b.trailing_mbe_wm2, 0)
    END AS corrected_ghi_wm2
FROM weather_data w
JOIN locations l ON l.location_id = w.location_id
LEFT JOIN LATERAL (
    SELECT AVG(m.error_wm2) AS trailing_mbe_wm2, COUNT(*) AS n_hours
    FROM v_ghi_forecast_vs_satellite m
    WHERE m.location_id = w.location_id
      AND m.forecast_model = w.forecast_model
      AND m.lead_day = 1
      AND m.is_daytime
      AND m.window_complete
      AND m.hour_end < w.forecast_issued_at
      AND m.hour_end >= w.forecast_issued_at - INTERVAL '7 days'
) b ON TRUE
WHERE w.lead_day = 1;

-- 5. Projects with their normalised region name (for dashboards).
CREATE OR REPLACE VIEW v_renewable_projects AS
SELECT
    p.project_record_id,
    p.year,
    p.source,
    p.project_name,
    p.energy_type,
    p.capacity_mw,
    p.project_status,
    r.region_name AS region,
    p.city,
    p.raw_id
FROM renewable_projects p
LEFT JOIN regions r ON r.region_id = p.region_id;

-- 6. Data quality summary.
CREATE OR REPLACE VIEW v_data_quality_summary AS
SELECT
    target_table,
    rule_name,
    severity,
    COUNT(*) AS n_flags,
    MIN(observation_time) AS first_time,
    MAX(observation_time) AS last_time
FROM data_quality_flags
GROUP BY target_table, rule_name, severity
ORDER BY n_flags DESC;

-- 7. NASA POWER hourly aggregated to UTC days (for dashboards).
-- Hourly values are W/m^2 means, so sum / 1000 = kWh/m^2/day.
-- Irradiance is only reported for complete days (24 valid hours).
CREATE OR REPLACE VIEW v_nasa_power_daily AS
SELECT
    location_id,
    (observation_time AT TIME ZONE 'UTC')::date AS observation_date,
    CASE WHEN COUNT(allsky_sfc_sw_dwn_wm2) = 24
         THEN SUM(allsky_sfc_sw_dwn_wm2) / 1000 END
        AS allsky_sfc_sw_dwn_kwh_m2_day,
    AVG(t2m_c) AS t2m_c,
    AVG(ws10m_ms) AS ws10m_ms,
    AVG(ws50m_ms) AS ws50m_ms,
    COUNT(allsky_sfc_sw_dwn_wm2) AS n_valid_hours
FROM nasa_power_hourly
GROUP BY 1, 2;

COMMIT;
