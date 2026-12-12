
import math
from datetime import datetime, timezone, timedelta

from database.connection import get_connection
from quality_rules import (
    FlagCollector,
    check_irradiance_consistency,
    enforce_table_schema,
    save_flags,
)


SUPPORTED_SOURCES = {
    "open_meteo_weather",
    "open_meteo_air_quality",
    "open_meteo_satellite",
    "nasa_power",
    "kapsarc",
}

# Used only for legacy payloads that did not record their panel settings.
LEGACY_FIXED_CONFIG = {"config_name": "fixed_25_south", "tilt": 25, "azimuth": 0}

# Conversion factors to m/s for Open-Meteo wind units.
WIND_TO_MS = {
    "m/s": 1.0,
    "km/h": 1 / 3.6,
    "mp/h": 0.44704,
    "mph": 0.44704,
    "kn": 0.514444,
}


def clean_number(value):
    """Convert missing or invalid API values to SQL NULL."""
    if value is None:
        return None

    try:
        number = float(value)
    except (TypeError, ValueError):
        return None

    if not math.isfinite(number) or number == -999:
        return None

    return number


def parse_timestamp(value, utc_offset_seconds=None, timezone_name=None):
    """Convert API timestamps to timezone-aware datetimes.

    Open-Meteo returns local wall-clock times plus utc_offset_seconds;
    that offset is the authoritative way to localise them.
    """
    dt = datetime.fromisoformat(value)

    if dt.tzinfo is not None:
        return dt

    if utc_offset_seconds is not None:
        return dt.replace(
            tzinfo=timezone(timedelta(seconds=int(utc_offset_seconds)))
        )

    if timezone_name == "Asia/Riyadh":
        return dt.replace(tzinfo=timezone(timedelta(hours=3)))

    if timezone_name in (None, "GMT", "UTC", "Etc/GMT"):
        return dt.replace(tzinfo=timezone.utc)

    raise ValueError(f"Unsupported timezone: {timezone_name}")


def get_hourly_rows(payload, required_fields):
    """Validate hourly arrays and return their shared length."""
    hourly = payload.get("hourly")

    if not isinstance(hourly, dict):
        raise ValueError("Missing or invalid 'hourly' object")

    for field in required_fields:
        if field not in hourly or not isinstance(hourly[field], list):
            raise ValueError(
                f"Missing or invalid hourly field: {field}"
            )

    lengths = {
        len(values) for values in hourly.values()
        if isinstance(values, list)
    }

    if len(lengths) != 1:
        raise ValueError("Hourly arrays have different lengths")

    return hourly, lengths.pop()


def hourly_value(hourly, field, i, factor=1.0):
    """Read an optional hourly array element and clean it."""
    values = hourly.get(field)

    if not isinstance(values, list):
        return None

    number = clean_number(values[i])

    return None if number is None else number * factor


def detect_interval_minutes(times, fallback=60):
    """Derive the native time step from consecutive timestamps."""
    if len(times) < 2:
        return fallback

    first = datetime.fromisoformat(times[0])
    second = datetime.fromisoformat(times[1])
    minutes = int((second - first).total_seconds() // 60)

    if minutes <= 0:
        raise ValueError("Timestamps are not strictly increasing")

    return minutes


def wind_factor(payload, field):
    unit = (payload.get("hourly_units") or {}).get(field, "km/h")

    if unit not in WIND_TO_MS:
        raise ValueError(f"Unsupported wind unit for {field}: {unit}")

    return WIND_TO_MS[unit]


def get_config_id(cur, config_name):
    cur.execute(
        "SELECT config_id FROM panel_configurations WHERE config_name = %s",
        (config_name,),
    )
    row = cur.fetchone()

    if row is None:
        raise ValueError(f"Unknown panel configuration: {config_name}")

    return row[0]


def clear_old_flags(cur, target_table, location_id, start, end):
    """Remove flags for the re-processed window so they are recomputed."""
    cur.execute(
        """
        DELETE FROM data_quality_flags
        WHERE target_table = %s
          AND location_id IS NOT DISTINCT FROM %s
          AND observation_time BETWEEN %s AND %s
        """,
        (target_table, location_id, start, end),
    )


# --------------------------------------------------------------------------
# Open-Meteo Forecast
# --------------------------------------------------------------------------

def process_weather(cur, ctx):
    payload = ctx["payload"]

    if "models" in payload:
        issued_at = datetime.fromisoformat(payload["forecast_issued_at_utc"])
        gti_config_id = get_config_id(cur, payload["gti_config_name"])
        model_payloads = payload["models"]
    else:
        # Legacy single-model file (before the review fixes). It has no
        # issue time; Open-Meteo forecasts start at local midnight of the
        # issue day, so that first timestamp is used as a lower bound.
        first_time = payload.get("hourly", {}).get("time", [None])[0]
        issued_at = (
            parse_timestamp(first_time, payload.get("utc_offset_seconds"),
                            payload.get("timezone"))
            if first_time else ctx["received_at"]
        )
        gti_config_id = None
        model_payloads = {"best_match": payload}

    total = 0

    for model, model_payload in model_payloads.items():
        total += process_weather_model(
            cur, ctx, model, model_payload, issued_at, gti_config_id
        )

    return total


def process_weather_model(cur, ctx, model, payload, issued_at, gti_config_id):
    hourly, count = get_hourly_rows(payload, ["time", "shortwave_radiation"])

    offset = payload.get("utc_offset_seconds")
    tz_name = payload.get("timezone")
    local_tz = timezone(timedelta(seconds=int(offset or 0)))
    issued_local_date = issued_at.astimezone(local_tz).date()

    wind = {
        field: wind_factor(payload, field)
        for field in ("wind_speed_10m", "wind_speed_80m", "wind_speed_180m")
        if field in hourly
    }

    flags = FlagCollector(ctx["raw_id"], ctx["location_id"], "weather_data")
    times = []
    rows = []

    for i in range(count):
        t = parse_timestamp(hourly["time"][i], offset, tz_name)
        times.append(t)
        period_start = t - timedelta(hours=1)
        lead_day = (t.astimezone(local_tz).date() - issued_local_date).days

        def rng(field, kind, factor=1.0):
            return flags.check_range(
                hourly_value(hourly, field, i, factor),
                kind, field, t, model
            )

        ghi = rng("shortwave_radiation", "ghi")
        direct = rng("direct_radiation", "direct")
        diffuse = rng("diffuse_radiation", "diffuse")

        row = {
            "location_id": ctx["location_id"],
            "raw_id": ctx["raw_id"],
            "gti_config_id": gti_config_id,
            "forecast_model": model,
            "observation_time": t,
            "radiation_period_start": period_start,
            "forecast_issued_at": issued_at,
            "lead_day": lead_day,
            "temperature_2m_c": rng("temperature_2m", "temperature_c"),
            "relative_humidity_2m_pct":
                rng("relative_humidity_2m", "relative_humidity_pct"),
            "wind_speed_10m_ms":
                rng("wind_speed_10m", "wind_ms", wind.get("wind_speed_10m", 1)),
            "wind_speed_80m_ms":
                rng("wind_speed_80m", "wind_ms", wind.get("wind_speed_80m", 1)),
            "wind_speed_180m_ms":
                rng("wind_speed_180m", "wind_ms",
                    wind.get("wind_speed_180m", 1)),
            "shortwave_radiation_wm2": ghi,
            "shortwave_radiation_instant_wm2":
                rng("shortwave_radiation_instant", "ghi"),
            "direct_radiation_wm2": direct,
            "diffuse_radiation_wm2": diffuse,
            "direct_normal_irradiance_wm2":
                rng("direct_normal_irradiance", "dni"),
            "global_tilted_irradiance_wm2":
                rng("global_tilted_irradiance", "gti"),
        }

        check_irradiance_consistency(
            flags, t, ghi, direct, diffuse,
            ctx["latitude"], ctx["longitude"], period_start, model
        )
        rows.append(row)

        cur.execute(
            """
            INSERT INTO weather_data (
                location_id, raw_id, gti_config_id, forecast_model,
                observation_time, radiation_period_start,
                forecast_issued_at, lead_day,
                temperature_2m_c, relative_humidity_2m_pct,
                wind_speed_10m_ms, wind_speed_80m_ms, wind_speed_180m_ms,
                shortwave_radiation_wm2, shortwave_radiation_instant_wm2,
                direct_radiation_wm2, diffuse_radiation_wm2,
                direct_normal_irradiance_wm2, global_tilted_irradiance_wm2
            )
            VALUES (
                %(location_id)s, %(raw_id)s, %(gti_config_id)s,
                %(forecast_model)s, %(observation_time)s,
                %(radiation_period_start)s, %(forecast_issued_at)s,
                %(lead_day)s, %(temperature_2m_c)s,
                %(relative_humidity_2m_pct)s, %(wind_speed_10m_ms)s,
                %(wind_speed_80m_ms)s, %(wind_speed_180m_ms)s,
                %(shortwave_radiation_wm2)s,
                %(shortwave_radiation_instant_wm2)s,
                %(direct_radiation_wm2)s, %(diffuse_radiation_wm2)s,
                %(direct_normal_irradiance_wm2)s,
                %(global_tilted_irradiance_wm2)s
            )
            ON CONFLICT (location_id, forecast_model, observation_time, lead_day)
            DO UPDATE SET
                raw_id = EXCLUDED.raw_id,
                gti_config_id = EXCLUDED.gti_config_id,
                radiation_period_start = EXCLUDED.radiation_period_start,
                forecast_issued_at = EXCLUDED.forecast_issued_at,
                temperature_2m_c = EXCLUDED.temperature_2m_c,
                relative_humidity_2m_pct = EXCLUDED.relative_humidity_2m_pct,
                wind_speed_10m_ms = EXCLUDED.wind_speed_10m_ms,
                wind_speed_80m_ms = EXCLUDED.wind_speed_80m_ms,
                wind_speed_180m_ms = EXCLUDED.wind_speed_180m_ms,
                shortwave_radiation_wm2 = EXCLUDED.shortwave_radiation_wm2,
                shortwave_radiation_instant_wm2 =
                    EXCLUDED.shortwave_radiation_instant_wm2,
                direct_radiation_wm2 = EXCLUDED.direct_radiation_wm2,
                diffuse_radiation_wm2 = EXCLUDED.diffuse_radiation_wm2,
                direct_normal_irradiance_wm2 =
                    EXCLUDED.direct_normal_irradiance_wm2,
                global_tilted_irradiance_wm2 =
                    EXCLUDED.global_tilted_irradiance_wm2
            -- Only replace with a newer (or equal) issue of the forecast.
            WHERE weather_data.forecast_issued_at <= EXCLUDED.forecast_issued_at
            """,
            row,
        )

    if times:
        cur.execute(
            """
            DELETE FROM data_quality_flags
            WHERE target_table = 'weather_data'
              AND location_id = %s AND variant = %s
              AND observation_time BETWEEN %s AND %s
            """,
            (ctx["location_id"], model, min(times), max(times)),
        )

    # Pandera contract: raises (and rolls back the payload) on bad rows.
    enforce_table_schema("weather_data", rows)
    save_flags(cur, flags)

    return count


# --------------------------------------------------------------------------
# Open-Meteo Air Quality
# --------------------------------------------------------------------------

def process_air_quality(cur, ctx):
    payload = ctx["payload"]
    hourly, count = get_hourly_rows(payload, ["time", "pm10", "pm2_5", "dust"])
    offset = payload.get("utc_offset_seconds")
    tz_name = payload.get("timezone")

    flags = FlagCollector(ctx["raw_id"], ctx["location_id"], "air_quality")
    times = []
    rows = []

    for i in range(count):
        t = parse_timestamp(hourly["time"][i], offset, tz_name)
        times.append(t)

        values = {
            field: flags.check_range(
                hourly_value(hourly, field, i), "pm_ugm3", field, t
            )
            for field in ("pm10", "pm2_5", "dust")
        }

        if (values["pm10"] is not None and values["pm2_5"] is not None
                and values["pm2_5"] > values["pm10"] + 1):
            flags.add(
                t, "pm2_5_exceeds_pm10", "warning", "pm2_5",
                values["pm2_5"], f"pm10={values['pm10']}"
            )

        cur.execute(
            """
            INSERT INTO air_quality (
                location_id, raw_id, observation_time,
                pm10_ugm3, pm2_5_ugm3, dust_ugm3
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (location_id, observation_time)
            DO UPDATE SET
                raw_id = EXCLUDED.raw_id,
                pm10_ugm3 = EXCLUDED.pm10_ugm3,
                pm2_5_ugm3 = EXCLUDED.pm2_5_ugm3,
                dust_ugm3 = EXCLUDED.dust_ugm3
            """,
            (
                ctx["location_id"], ctx["raw_id"], t,
                values["pm10"], values["pm2_5"], values["dust"],
            ),
        )
        rows.append({
            "location_id": ctx["location_id"], "raw_id": ctx["raw_id"],
            "observation_time": t, "pm10_ugm3": values["pm10"],
            "pm2_5_ugm3": values["pm2_5"], "dust_ugm3": values["dust"],
        })

    if times:
        clear_old_flags(cur, "air_quality", ctx["location_id"],
                        min(times), max(times))
    enforce_table_schema("air_quality", rows)
    save_flags(cur, flags)

    return count


# --------------------------------------------------------------------------
# Open-Meteo Satellite Radiation
# --------------------------------------------------------------------------

def process_satellite(cur, ctx):
    payload = ctx["payload"]

    if "satellite" in payload:
        satellite = payload["satellite"]
        fixed_config = payload["fixed_config"]
        gti_configurations = payload.get("gti_configurations", [])
    else:
        # Legacy file: plain API response with tilt=25, azimuth=0.
        satellite = payload
        fixed_config = LEGACY_FIXED_CONFIG
        gti_configurations = [{
            **LEGACY_FIXED_CONFIG,
            "hourly": {
                "time": payload["hourly"]["time"],
                "global_tilted_irradiance":
                    payload["hourly"]["global_tilted_irradiance"],
            },
        }]

    fields = [
        "time",
        "shortwave_radiation",
        "direct_radiation",
        "diffuse_radiation",
        "direct_normal_irradiance",
        "global_tilted_irradiance",
        "shortwave_radiation_instant",
    ]

    hourly, count = get_hourly_rows(satellite, fields)
    offset = satellite.get("utc_offset_seconds")
    tz_name = satellite.get("timezone", "GMT")
    interval = detect_interval_minutes(
        hourly["time"], payload.get("native_interval_minutes", 60)
    )

    flags = FlagCollector(
        ctx["raw_id"], ctx["location_id"], "satellite_radiation"
    )
    times = []
    sat_rows = []

    for i in range(count):
        t = parse_timestamp(hourly["time"][i], offset, tz_name)
        times.append(t)
        period_start = t - timedelta(minutes=interval)

        def rng(field, kind):
            return flags.check_range(
                hourly_value(hourly, field, i), kind, field, t
            )

        ghi = rng("shortwave_radiation", "ghi")
        direct = rng("direct_radiation", "direct")
        diffuse = rng("diffuse_radiation", "diffuse")

        check_irradiance_consistency(
            flags, t, ghi, direct, diffuse,
            ctx["latitude"], ctx["longitude"], period_start
        )

        dni = rng("direct_normal_irradiance", "dni")
        gti = rng("global_tilted_irradiance", "gti")
        ghi_instant = rng("shortwave_radiation_instant", "ghi")

        sat_rows.append({
            "location_id": ctx["location_id"], "raw_id": ctx["raw_id"],
            "observation_time": t, "avg_period_start": period_start,
            "shortwave_radiation_wm2": ghi, "direct_radiation_wm2": direct,
            "diffuse_radiation_wm2": diffuse,
            "direct_normal_irradiance_wm2": dni,
            "global_tilted_irradiance_wm2": gti,
            "shortwave_radiation_instant_wm2": ghi_instant,
            "tilt_deg": fixed_config["tilt"],
            "azimuth_deg": fixed_config["azimuth"],
            "interval_minutes": interval,
        })

        cur.execute(
            """
            INSERT INTO satellite_radiation (
                location_id, raw_id, observation_time, avg_period_start,
                shortwave_radiation_wm2, direct_radiation_wm2,
                diffuse_radiation_wm2, direct_normal_irradiance_wm2,
                global_tilted_irradiance_wm2,
                shortwave_radiation_instant_wm2,
                tilt_deg, azimuth_deg, interval_minutes
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (
                location_id, observation_time,
                tilt_deg, azimuth_deg, interval_minutes
            )
            DO UPDATE SET
                raw_id = EXCLUDED.raw_id,
                avg_period_start = EXCLUDED.avg_period_start,
                -- Keep an existing value if a later download has a gap.
                shortwave_radiation_wm2 = COALESCE(
                    EXCLUDED.shortwave_radiation_wm2,
                    satellite_radiation.shortwave_radiation_wm2),
                direct_radiation_wm2 = COALESCE(
                    EXCLUDED.direct_radiation_wm2,
                    satellite_radiation.direct_radiation_wm2),
                diffuse_radiation_wm2 = COALESCE(
                    EXCLUDED.diffuse_radiation_wm2,
                    satellite_radiation.diffuse_radiation_wm2),
                direct_normal_irradiance_wm2 = COALESCE(
                    EXCLUDED.direct_normal_irradiance_wm2,
                    satellite_radiation.direct_normal_irradiance_wm2),
                global_tilted_irradiance_wm2 = COALESCE(
                    EXCLUDED.global_tilted_irradiance_wm2,
                    satellite_radiation.global_tilted_irradiance_wm2),
                shortwave_radiation_instant_wm2 = COALESCE(
                    EXCLUDED.shortwave_radiation_instant_wm2,
                    satellite_radiation.shortwave_radiation_instant_wm2)
            """,
            (
                ctx["location_id"], ctx["raw_id"], t, period_start,
                ghi, direct, diffuse, dni, gti, ghi_instant,
                fixed_config["tilt"], fixed_config["azimuth"], interval,
            ),
        )

    rows = count
    rows += process_tilted_configs(cur, ctx, gti_configurations,
                                   offset, tz_name, flags)

    if times:
        clear_old_flags(cur, "satellite_radiation", ctx["location_id"],
                        min(times), max(times))
    enforce_table_schema("satellite_radiation", sat_rows)
    save_flags(cur, flags)

    return rows


def process_tilted_configs(cur, ctx, configurations, offset, tz_name, flags):
    payload = ctx["payload"]
    rows = 0
    tilted_rows = []

    for config in configurations:
        config_id = get_config_id(cur, config["config_name"])
        hourly = config["hourly"]
        times = hourly.get("time", [])
        gti_values = hourly.get("global_tilted_irradiance", [])

        if len(times) != len(gti_values):
            raise ValueError(
                f"GTI arrays differ in length for {config['config_name']}"
            )

        interval = detect_interval_minutes(
            times, payload.get("native_interval_minutes", 60)
        )

        for i, time_text in enumerate(times):
            t = parse_timestamp(time_text, offset, tz_name)

            gti = flags.check_range(
                hourly_value(hourly, "global_tilted_irradiance", i),
                "gti", "global_tilted_irradiance", t, config["config_name"]
            )
            gti_instant = flags.check_range(
                hourly_value(hourly, "global_tilted_irradiance_instant", i),
                "gti", "global_tilted_irradiance_instant", t,
                config["config_name"]
            )

            cur.execute(
                """
                INSERT INTO tilted_irradiance (
                    location_id, raw_id, config_id, observation_time,
                    avg_period_start, interval_minutes,
                    global_tilted_irradiance_wm2,
                    global_tilted_irradiance_instant_wm2
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (
                    location_id, config_id, observation_time, interval_minutes
                )
                DO UPDATE SET
                    raw_id = EXCLUDED.raw_id,
                    global_tilted_irradiance_wm2 = COALESCE(
                        EXCLUDED.global_tilted_irradiance_wm2,
                        tilted_irradiance.global_tilted_irradiance_wm2),
                    global_tilted_irradiance_instant_wm2 = COALESCE(
                        EXCLUDED.global_tilted_irradiance_instant_wm2,
                        tilted_irradiance.global_tilted_irradiance_instant_wm2)
                """,
                (
                    ctx["location_id"], ctx["raw_id"], config_id, t,
                    t - timedelta(minutes=interval), interval,
                    gti, gti_instant,
                ),
            )
            tilted_rows.append({
                "location_id": ctx["location_id"], "raw_id": ctx["raw_id"],
                "config_id": config_id, "observation_time": t,
                "avg_period_start": t - timedelta(minutes=interval),
                "interval_minutes": interval,
                "global_tilted_irradiance_wm2": gti,
                "global_tilted_irradiance_instant_wm2": gti_instant,
            })
            rows += 1

    enforce_table_schema("tilted_irradiance", tilted_rows)

    return rows


# --------------------------------------------------------------------------
# NASA POWER
# --------------------------------------------------------------------------

def process_nasa_power(cur, ctx):
    payload = ctx["payload"]
    parameters = payload.get("properties", {}).get("parameter", {})

    if not isinstance(parameters, dict) or not parameters:
        raise ValueError("Missing NASA POWER parameter block")

    sample_keys = next(iter(parameters.values())).keys()
    key_length = len(next(iter(sample_keys), ""))

    if key_length == 10:
        return process_nasa_power_hourly(cur, ctx, parameters)

    if key_length == 8:
        return process_nasa_power_daily(cur, ctx, parameters)

    raise ValueError("Unrecognised NASA POWER time key format")


def nasa_value(flags, parameters, name, key, kind, when):
    raw = parameters.get(name, {}).get(key)

    if raw is not None and clean_number(raw) is None:
        flags.add(when, "nasa_fill_value", "rejected", name,
                  None, f"raw value {raw} (not yet published / missing)")
        return None

    return flags.check_range(clean_number(raw), kind, name, when)


def process_nasa_power_hourly(cur, ctx, parameters):
    required = ["ALLSKY_SFC_SW_DWN", "T2M"]

    for name in required:
        if not isinstance(parameters.get(name), dict):
            raise ValueError(f"Missing NASA POWER variable: {name}")

    flags = FlagCollector(ctx["raw_id"], ctx["location_id"], "nasa_power_hourly")
    keys = sorted(set().union(*(v.keys() for v in parameters.values())))
    times = []
    rows = []

    for key in keys:
        t = datetime.strptime(key, "%Y%m%d%H").replace(tzinfo=timezone.utc)
        times.append(t)

        row = {
            "location_id": ctx["location_id"],
            "raw_id": ctx["raw_id"],
            "observation_time": t,
            "allsky_sfc_sw_dwn_wm2": nasa_value(
                flags, parameters, "ALLSKY_SFC_SW_DWN", key, "ghi", t),
            "allsky_sfc_sw_dni_wm2": nasa_value(
                flags, parameters, "ALLSKY_SFC_SW_DNI", key, "dni", t),
            "allsky_sfc_sw_diff_wm2": nasa_value(
                flags, parameters, "ALLSKY_SFC_SW_DIFF", key, "diffuse", t),
            "t2m_c": nasa_value(
                flags, parameters, "T2M", key, "temperature_c", t),
            "ws10m_ms": nasa_value(
                flags, parameters, "WS10M", key, "wind_ms", t),
            "ws50m_ms": nasa_value(
                flags, parameters, "WS50M", key, "wind_ms", t),
        }
        rows.append(row)

        cur.execute(
            """
            INSERT INTO nasa_power_hourly (
                location_id, raw_id, observation_time,
                allsky_sfc_sw_dwn_wm2, allsky_sfc_sw_dni_wm2,
                allsky_sfc_sw_diff_wm2, t2m_c, ws10m_ms, ws50m_ms
            )
            VALUES (
                %(location_id)s, %(raw_id)s, %(observation_time)s,
                %(allsky_sfc_sw_dwn_wm2)s, %(allsky_sfc_sw_dni_wm2)s,
                %(allsky_sfc_sw_diff_wm2)s, %(t2m_c)s, %(ws10m_ms)s,
                %(ws50m_ms)s
            )
            ON CONFLICT (location_id, observation_time)
            DO UPDATE SET
                raw_id = EXCLUDED.raw_id,
                allsky_sfc_sw_dwn_wm2 = EXCLUDED.allsky_sfc_sw_dwn_wm2,
                allsky_sfc_sw_dni_wm2 = EXCLUDED.allsky_sfc_sw_dni_wm2,
                allsky_sfc_sw_diff_wm2 = EXCLUDED.allsky_sfc_sw_diff_wm2,
                t2m_c = EXCLUDED.t2m_c,
                ws10m_ms = EXCLUDED.ws10m_ms,
                ws50m_ms = EXCLUDED.ws50m_ms
            """,
            row,
        )

    if times:
        clear_old_flags(cur, "nasa_power_hourly", ctx["location_id"],
                        min(times), max(times))
    enforce_table_schema("nasa_power_hourly", rows)
    save_flags(cur, flags)

    return len(keys)


def process_nasa_power_daily(cur, ctx, parameters):
    """Legacy daily payloads collected before the switch to hourly."""
    variable_names = ["ALLSKY_SFC_SW_DWN", "T2M", "WS2M"]

    for variable in variable_names:
        if not isinstance(parameters.get(variable), dict):
            raise ValueError(f"Missing NASA POWER variable: {variable}")

    flags = FlagCollector(ctx["raw_id"], ctx["location_id"], "nasa_power")
    dates = sorted(set().union(*(parameters[v].keys() for v in variable_names)))

    for date_string in dates:
        observation_date = datetime.strptime(date_string, "%Y%m%d").date()
        when = datetime.combine(observation_date, datetime.min.time(),
                                tzinfo=timezone.utc)

        values = {}
        for name in variable_names:
            raw = parameters[name].get(date_string)
            if raw is not None and clean_number(raw) is None:
                flags.add(when, "nasa_fill_value", "rejected", name, None,
                          f"raw value {raw} (not yet published / missing)")
            values[name] = clean_number(raw)

        cur.execute(
            """
            INSERT INTO nasa_power (
                location_id, raw_id, observation_date,
                allsky_sfc_sw_dwn_kwh_m2_day, t2m_c, ws2m_ms
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (location_id, observation_date)
            DO UPDATE SET
                raw_id = EXCLUDED.raw_id,
                allsky_sfc_sw_dwn_kwh_m2_day =
                    EXCLUDED.allsky_sfc_sw_dwn_kwh_m2_day,
                t2m_c = EXCLUDED.t2m_c,
                ws2m_ms = EXCLUDED.ws2m_ms
            """,
            (
                ctx["location_id"], ctx["raw_id"], observation_date,
                values["ALLSKY_SFC_SW_DWN"], values["T2M"], values["WS2M"],
            ),
        )

    save_flags(cur, flags)

    return len(dates)


# --------------------------------------------------------------------------
# KAPSARC
# --------------------------------------------------------------------------

def clean_text(value):
    """Clean text values without inventing missing information."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Expected a text value")
    value = value.strip()
    return value or None


def get_region_id(cur, region_name):
    """Foreign-key normalisation: map a region name to regions.region_id."""
    if region_name is None:
        return None

    cur.execute(
        """
        INSERT INTO regions (region_name) VALUES (%s)
        ON CONFLICT (region_name) DO NOTHING
        """,
        (region_name,),
    )
    cur.execute(
        "SELECT region_id FROM regions WHERE region_name = %s",
        (region_name,),
    )
    return cur.fetchone()[0]


def process_kapsarc(cur, ctx):
    records = ctx["payload"].get("results", [])

    if not isinstance(records, list):
        raise ValueError("KAPSARC payload must contain a results list")

    valid_types = {"Solar", "Wind", "Solar + Wind"}
    valid_statuses = {"Installed", "Planned"}
    rows = []

    for record in records:
        if not isinstance(record, dict):
            raise ValueError("Invalid KAPSARC record")

        # Validate year strictly.
        year_value = record.get("year")

        if isinstance(year_value, bool):
            raise ValueError(f"Invalid KAPSARC year: {year_value}")

        try:
            year_text = str(year_value).strip()
            year = int(year_text)

            if year_text != str(year):
                raise ValueError

        except (TypeError, ValueError):
            raise ValueError(f"Invalid KAPSARC year: {year_value}")

        if not 1900 <= year <= 2100:
            raise ValueError(f"Invalid KAPSARC year: {year_value}")

        source = clean_text(record.get("source"))
        project_name = clean_text(record.get("project_name"))
        energy_type = clean_text(record.get("type_solar_wind"))
        status = clean_text(record.get("installed_planned"))
        region = clean_text(record.get("location"))
        city = clean_text(record.get("city"))

        capacity = clean_number(record.get("capacity"))

        if not source:
            raise ValueError("Missing KAPSARC source")

        if energy_type not in valid_types:
            raise ValueError(f"Invalid KAPSARC energy type: {energy_type}")

        if status not in valid_statuses:
            raise ValueError(f"Invalid KAPSARC status: {status}")

        if capacity is None or capacity <= 0:
            raise ValueError(f"Invalid KAPSARC capacity: {capacity}")

        region_id = get_region_id(cur, region)

        cur.execute(
            """
            INSERT INTO renewable_projects (
                raw_id, region_id, year, source, project_name, energy_type,
                capacity_mw, project_status, city
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (
                year, source, project_name, energy_type,
                project_status, region_id, city
            )
            DO UPDATE SET
                raw_id = EXCLUDED.raw_id,
                capacity_mw = EXCLUDED.capacity_mw
            """,
            (
                ctx["raw_id"], region_id, year, source, project_name,
                energy_type, capacity, status, city,
            ),
        )
        rows.append({
            "raw_id": ctx["raw_id"], "region_id": region_id, "year": year,
            "source": source, "project_name": project_name,
            "energy_type": energy_type, "capacity_mw": capacity,
            "project_status": status, "city": city,
        })

    enforce_table_schema("renewable_projects", rows)

    return len(records)


def build_context(cur, raw_id, location_id, payload, received_at=None):
    """Build the processor context (used by the stand-alone test scripts)."""
    latitude = longitude = None

    if location_id is not None:
        cur.execute(
            "SELECT latitude::float8, longitude::float8 "
            "FROM locations WHERE location_id = %s",
            (location_id,),
        )
        row = cur.fetchone()
        if row is not None:
            latitude, longitude = row

    return {
        "raw_id": raw_id,
        "location_id": location_id,
        "payload": payload,
        "received_at": received_at or datetime.now(timezone.utc),
        "latitude": latitude,
        "longitude": longitude,
    }


PROCESSORS = {
    "open_meteo_weather": process_weather,
    "open_meteo_air_quality": process_air_quality,
    "open_meteo_satellite": process_satellite,
    "nasa_power": process_nasa_power,
    "kapsarc": process_kapsarc,
}


def process_pending_data():
    conn = get_connection()

    if conn is None:
        raise RuntimeError("Could not connect to the database")

    summary = {
        "processed": 0,
        "failed": 0,
        "rows_attempted": 0,
        "quality_flags": 0,
        "skipped": 0,
    }

    try:
        # Fetch pending supported records only.
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT r.raw_id, r.location_id, r.source, r.filename,
                       r.payload, r.received_at,
                       l.latitude::float8, l.longitude::float8
                FROM raw_data r
                LEFT JOIN locations l ON l.location_id = r.location_id
                WHERE r.processing_status = 'pending'
                  AND r.source = ANY(%s)
                ORDER BY r.raw_id
                """,
                (list(SUPPORTED_SOURCES),),
            )
            records = cur.fetchall()

        for (raw_id, location_id, source, filename, payload,
             received_at, latitude, longitude) in records:
            try:

                if location_id is None and source != "kapsarc":
                    raise ValueError("Record has no location_id")

                if not isinstance(payload, dict):
                    raise ValueError("Raw payload is not a JSON object")

                ctx = {
                    "raw_id": raw_id,
                    "location_id": location_id,
                    "payload": payload,
                    "received_at": received_at,
                    "latitude": latitude,
                    "longitude": longitude,
                }

                with conn.cursor() as cur:
                    rows_attempted = PROCESSORS[source](cur, ctx)

                    cur.execute(
                        "SELECT COUNT(*) FROM data_quality_flags "
                        "WHERE raw_id = %s",
                        (raw_id,),
                    )
                    flag_count = cur.fetchone()[0]

                    cur.execute(
                        """
                        UPDATE raw_data
                        SET processing_status = 'processed',
                            processed_at = CURRENT_TIMESTAMP,
                            error_message = NULL
                        WHERE raw_id = %s
                        """,
                        (raw_id,),
                    )

                conn.commit()
                summary["processed"] += 1
                summary["rows_attempted"] += rows_attempted
                summary["quality_flags"] += flag_count

                print(
                    f"[OK] {filename}: "
                    f"{rows_attempted} rows attempted, "
                    f"{flag_count} quality flags"
                )

            except Exception as exc:
                conn.rollback()

                # Record the failure separately so it survives rollback.
                try:
                    with conn.cursor() as cur:
                        cur.execute(
                            """
                            UPDATE raw_data
                            SET processing_status = 'failed',
                                error_message = %s
                            WHERE raw_id = %s
                            """,
                            (str(exc)[:2000], raw_id),
                        )

                    conn.commit()

                except Exception:
                    conn.rollback()
                    print(
                        f"[DB ERROR] Could not record failure "
                        f"for raw_id={raw_id}"
                    )

                summary["failed"] += 1
                print(f"[FAILED] {filename}: {exc}")

        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*)
                FROM raw_data
                WHERE processing_status = 'pending'
                  AND NOT (source = ANY(%s))
                """,
                (list(SUPPORTED_SOURCES),),
            )
            summary["skipped"] = cur.fetchone()[0]

    finally:
        conn.close()

    print("\n--- Processing summary ---")

    for key, value in summary.items():
        print(f"{key}: {value}")

    return summary["failed"] == 0


if __name__ == "__main__":
    # Failed payloads are recorded in raw_data (status 'failed'), so the
    # scheduler cycle itself is not aborted.
    process_pending_data()
