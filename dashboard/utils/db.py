"""Read-only database access layer for the Streamlit dashboard.

All queries run against the team's PostgreSQL database (the same one the
ingestion / ETL stages write to). Results are cached for a short time so the
dashboard picks up newly arrived data automatically.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd
import psycopg2
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[2]  # dashboard/utils -> project root
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from database.connection import get_connection  # noqa: E402

CACHE_TTL = 30  # seconds: how long query results are reused
TZ = "Asia/Riyadh"

# Tables / columns the dashboard relies on (verified at startup).
EXPECTED_SCHEMA = {
    "locations": {"location_id", "location_name", "latitude", "longitude", "energy_type"},
    "raw_data": {"raw_id", "source", "received_at", "processing_status"},
    "weather_data": {
        "location_id", "observation_time", "temperature_2m_c",
        "relative_humidity_2m_pct", "wind_speed_10m_ms", "wind_speed_80m_ms",
        "wind_speed_180m_ms", "shortwave_radiation_wm2",
        "forecast_model", "forecast_issued_at", "lead_day",
    },
    "satellite_radiation": {
        "location_id", "observation_time", "shortwave_radiation_wm2",
        "direct_radiation_wm2", "diffuse_radiation_wm2",
        "direct_normal_irradiance_wm2", "global_tilted_irradiance_wm2",
        "tilt_deg", "azimuth_deg", "interval_minutes",
    },
    "air_quality": {"location_id", "observation_time", "pm10_ugm3", "pm2_5_ugm3", "dust_ugm3"},
    "v_nasa_power_daily": {
        "location_id", "observation_date", "allsky_sfc_sw_dwn_kwh_m2_day",
        "t2m_c", "ws10m_ms", "ws50m_ms",
    },
    "v_renewable_projects": {
        "year", "source", "project_name", "energy_type", "capacity_mw",
        "project_status", "region", "city",
    },
    "tilted_irradiance": {
        "location_id", "config_id", "observation_time", "global_tilted_irradiance_wm2",
    },
    "panel_configurations": {"config_id", "config_name", "tracking_mode", "tilt_deg", "azimuth_deg"},
    "v_ghi_forecast_vs_satellite": {
        "location_id", "forecast_model", "lead_day", "hour_end", "forecast_ghi_wm2",
        "sat_ghi_wm2", "error_wm2", "is_daytime", "window_complete",
    },
    "v_ghi_mbe": {"location_name", "forecast_model", "lead_day", "mbe_daytime_wm2", "mbe_all_hours_wm2"},
}

DEFAULT_MODEL = "ecmwf_ifs025"

# name -> (table, time column, columns to select)
TIMESERIES = {
    "weather": (
        "weather_data", "observation_time",
        ["temperature_2m_c", "relative_humidity_2m_pct",
         "wind_speed_10m_ms", "wind_speed_80m_ms", "wind_speed_180m_ms",
         "shortwave_radiation_wm2"],
    ),
    "satellite": (
        "satellite_radiation", "observation_time",
        ["shortwave_radiation_wm2", "direct_radiation_wm2", "diffuse_radiation_wm2",
         "direct_normal_irradiance_wm2", "global_tilted_irradiance_wm2",
         "tilt_deg", "azimuth_deg", "interval_minutes"],
    ),
    "air": (
        "air_quality", "observation_time",
        ["pm10_ugm3", "pm2_5_ugm3", "dust_ugm3"],
    ),
    "nasa": (
        "v_nasa_power_daily", "observation_date",
        ["allsky_sfc_sw_dwn_kwh_m2_day", "t2m_c", "ws10m_ms", "ws50m_ms"],
    ),
    "tilted": (
        "tilted_irradiance", "observation_time",
        ["config_id", "interval_minutes", "global_tilted_irradiance_wm2"],
    ),
}


@dataclass(frozen=True)
class TimeFilter:
    """Either a rolling window anchored on the latest data, or a custom range."""

    hours: int | None = None      # None -> all available data
    start: date | None = None     # custom range (Riyadh local dates, inclusive)
    end: date | None = None

    @property
    def is_custom(self) -> bool:
        return self.start is not None and self.end is not None


def run_query(sql: str, params: dict | tuple | None = None) -> pd.DataFrame:
    """Run a read-only query and return a DataFrame (a fresh connection each time)."""
    conn = get_connection()
    try:
        conn.set_session(readonly=True, autocommit=True)
        with conn.cursor() as cur:
            cur.execute(sql, params)
            columns = [d[0] for d in cur.description]
            rows = cur.fetchall()
    finally:
        conn.close()
    return pd.DataFrame(rows, columns=columns)


@st.cache_data(ttl=300, show_spinner=False)
def check_schema() -> list[str]:
    """Return a list of human-readable problems (empty list = all good)."""
    try:
        found = run_query(
            """SELECT table_name, column_name FROM information_schema.columns
               WHERE table_schema = 'public'"""
        )
    except KeyError as err:
        return [f"Missing environment variable {err}. Check your .env file."]
    except (psycopg2.Error, ValueError) as err:
        return [f"Cannot connect to the database: {str(err).strip()}"]

    have: dict[str, set[str]] = {}
    for table, column in found.itertuples(index=False):
        have.setdefault(table, set()).add(column)

    problems = []
    for table, columns in EXPECTED_SCHEMA.items():
        if table not in have:
            problems.append(f"Table `{table}` does not exist.")
            continue
        missing = sorted(columns - have[table])
        if missing:
            problems.append(f"Table `{table}` is missing columns: {', '.join(missing)}")
    return problems


@st.cache_data(ttl=CACHE_TTL, show_spinner=False)
def load_locations() -> pd.DataFrame:
    df = run_query(
        """SELECT location_id, location_name, latitude, longitude, energy_type
           FROM locations ORDER BY location_id"""
    )
    df["latitude"] = df["latitude"].astype(float)
    df["longitude"] = df["longitude"].astype(float)
    df["label"] = df["location_name"].str.replace("_", " ", regex=False)
    return df


def _time_clause(kind: str, tf: TimeFilter) -> tuple[str, dict]:
    table, col, _ = TIMESERIES[kind]
    is_date = col.endswith("date")

    if tf.is_custom:
        if is_date:
            return (f"{col} BETWEEN %(start)s AND %(end)s",
                    {"start": tf.start, "end": tf.end})
        return (
            f"{col} >= (%(start)s::date)::timestamp AT TIME ZONE '{TZ}' "
            f"AND {col} < ((%(end)s::date + 1))::timestamp AT TIME ZONE '{TZ}'",
            {"start": tf.start, "end": tf.end},
        )

    if tf.hours is None:
        return "TRUE", {}

    latest = f"(SELECT MAX({col}) FROM {table} WHERE location_id = ANY(%(locs)s))"
    if is_date:
        # NASA POWER is daily: always keep at least the last 7 days.
        days = max(7, -(-tf.hours // 24))
        return f"{col} >= {latest} - %(days)s", {"days": days}
    return f"{col} >= {latest} - make_interval(hours => %(hours)s)", {"hours": tf.hours}


@st.cache_data(ttl=CACHE_TTL, show_spinner=False)
def load_timeseries(kind: str, location_ids: tuple[int, ...], tf: TimeFilter,
                    model: str = DEFAULT_MODEL) -> pd.DataFrame:
    """Load one measurement table for the chosen locations and time filter.

    weather_data keeps one row per forecast model and lead day; for each hour
    the most recently issued forecast of the chosen model is used.
    """
    table, col, columns = TIMESERIES[kind]
    clause, extra = _time_clause(kind, tf)
    params = {"locs": [int(i) for i in location_ids], **extra}
    select_cols = ", ".join(columns)
    if kind == "weather":
        params["model"] = model
        sql = f"""SELECT * FROM (
                    SELECT DISTINCT ON (location_id, {col})
                           location_id, {col} AS observed_at, {select_cols}
                    FROM {table}
                    WHERE location_id = ANY(%(locs)s) AND forecast_model = %(model)s
                      AND {clause}
                    ORDER BY location_id, {col}, forecast_issued_at DESC
                  ) latest
                  ORDER BY observed_at"""
    else:
        sql = f"""SELECT location_id, {col} AS observed_at, {select_cols}
                  FROM {table}
                  WHERE location_id = ANY(%(locs)s) AND {clause}
                  ORDER BY {col}"""
    df = run_query(sql, params)
    if df.empty:
        return df
    if col.endswith("date"):
        df["observed_at"] = pd.to_datetime(df["observed_at"])
    else:
        df["observed_at"] = pd.to_datetime(df["observed_at"], utc=True)
    for c in ("tilt_deg", "azimuth_deg"):
        if c in df:
            df[c] = df[c].astype(float)
    return df


@st.cache_data(ttl=CACHE_TTL, show_spinner=False)
def load_projects_raw() -> pd.DataFrame:
    df = run_query(
        """SELECT year, source, project_name, energy_type, capacity_mw,
                  project_status, region, city
           FROM v_renewable_projects"""
    )
    df["capacity_mw"] = df["capacity_mw"].astype(float)
    return df


@st.cache_data(ttl=CACHE_TTL, show_spinner=False)
def load_time_bounds() -> dict:
    """Earliest / latest local dates per measurement table (for the date picker)."""
    out = {}
    for kind, (table, col, _) in TIMESERIES.items():
        row = run_query(f"SELECT MIN({col}) AS lo, MAX({col}) AS hi FROM {table}").iloc[0]
        if pd.isna(row["lo"]):
            continue
        lo, hi = pd.Timestamp(row["lo"]), pd.Timestamp(row["hi"])
        if lo.tzinfo is not None:
            lo, hi = lo.tz_convert(TZ), hi.tz_convert(TZ)
        out[kind] = (lo.date(), hi.date())
    return out


@st.cache_data(ttl=CACHE_TTL, show_spinner=False)
def load_status() -> dict:
    """Pipeline status: row counts, latest observation per table, raw queue."""
    counts = run_query(
        """SELECT
             (SELECT COUNT(*) FROM weather_data)         AS weather,
             (SELECT COUNT(*) FROM satellite_radiation)  AS satellite,
             (SELECT COUNT(*) FROM air_quality)          AS air,
             (SELECT COUNT(*) FROM nasa_power_hourly)    AS nasa,
             (SELECT COUNT(*) FROM renewable_projects)   AS projects,
             (SELECT COUNT(*) FROM raw_data WHERE processing_status = 'pending') AS pending,
             (SELECT COUNT(*) FROM raw_data WHERE processing_status = 'failed')  AS failed,
             (SELECT MAX(received_at) FROM raw_data)     AS last_received"""
    ).iloc[0].to_dict()
    return counts


@st.cache_data(ttl=CACHE_TTL, show_spinner=False)
def load_forecast_models(location_ids: tuple[int, ...] | None = None) -> list[str]:
    """Models with data (optionally only those available for the given locations)."""
    if location_ids:
        df = run_query("SELECT DISTINCT forecast_model FROM weather_data "
                       "WHERE location_id = ANY(%(locs)s) ORDER BY 1",
                       {"locs": [int(i) for i in location_ids]})
    else:
        df = run_query("SELECT DISTINCT forecast_model FROM weather_data ORDER BY 1")
    models = df["forecast_model"].tolist()
    # Put the real NWP models first; 'best_match' only exists in legacy rows.
    return sorted(models, key=lambda m: (m == "best_match", m))


@st.cache_data(ttl=CACHE_TTL, show_spinner=False)
def load_panel_configs() -> pd.DataFrame:
    df = run_query(
        """SELECT config_id, config_name, tracking_mode, tilt_deg, azimuth_deg
           FROM panel_configurations ORDER BY config_id"""
    )
    df["label"] = df["config_name"].str.replace("_", " ").str.capitalize()
    return df


@st.cache_data(ttl=CACHE_TTL, show_spinner=False)
def load_matched_ghi(location_ids: tuple[int, ...], models: tuple[str, ...],
                     lead_day: int) -> pd.DataFrame:
    """Forecast vs satellite GHI on matched hourly windows (complete windows only)."""
    df = run_query(
        """SELECT location_id, location_name, forecast_model, lead_day, hour_end,
                  forecast_ghi_wm2, sat_ghi_wm2, error_wm2, is_daytime,
                  solar_elevation_mid_deg
           FROM v_ghi_forecast_vs_satellite
           WHERE location_id = ANY(%(locs)s) AND forecast_model = ANY(%(models)s)
             AND lead_day = %(lead)s AND window_complete
           ORDER BY hour_end""",
        {"locs": [int(i) for i in location_ids], "models": list(models), "lead": int(lead_day)},
    )
    if not df.empty:
        df["hour_end"] = pd.to_datetime(df["hour_end"], utc=True)
    return df
