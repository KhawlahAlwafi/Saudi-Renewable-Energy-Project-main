
import math
from datetime import datetime, timezone, timedelta

from database.connection import get_connection


SUPPORTED_SOURCES = {
    "open_meteo_weather",
    "open_meteo_air_quality",
    "open_meteo_satellite",
    "nasa_power",
    "kapsarc",
}

SATELLITE_TILT = 25
SATELLITE_AZIMUTH = 0
SATELLITE_INTERVAL_MINUTES = 10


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


def parse_timestamp(value, timezone_name):
    """Convert API timestamps to timezone-aware datetimes."""
    dt = datetime.fromisoformat(value)

    if dt.tzinfo is not None:
        return dt

    if timezone_name == "Asia/Riyadh":
        return dt.replace(
            tzinfo=timezone(timedelta(hours=3))
        )

    if timezone_name in ("GMT", "UTC", "Etc/GMT"):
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

    lengths = {len(hourly[field]) for field in required_fields}

    if len(lengths) != 1:
        raise ValueError("Hourly arrays have different lengths")

    return hourly, lengths.pop()


def process_weather(cur, raw_id, location_id, payload):
    fields = [
        "time",
        "temperature_2m",
        "relative_humidity_2m",
        "wind_speed_10m",
        "shortwave_radiation",
    ]

    hourly, count = get_hourly_rows(payload, fields)
    timezone_name = payload.get("timezone", "UTC")

    for i in range(count):
        observation_time = parse_timestamp(
            hourly["time"][i], timezone_name
        )

        cur.execute(
            """
            INSERT INTO weather_data (
                location_id,
                raw_id,
                observation_time,
                temperature_2m_c,
                relative_humidity_2m_pct,
                wind_speed_10m_ms,
                shortwave_radiation_wm2
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (location_id, observation_time)
            DO UPDATE SET
                raw_id = EXCLUDED.raw_id,
                temperature_2m_c = EXCLUDED.temperature_2m_c,
                relative_humidity_2m_pct =
                    EXCLUDED.relative_humidity_2m_pct,
                wind_speed_10m_ms = EXCLUDED.wind_speed_10m_ms,
                shortwave_radiation_wm2 =
                    EXCLUDED.shortwave_radiation_wm2
            """,
            (
                location_id,
                raw_id,
                observation_time,
                clean_number(hourly["temperature_2m"][i]),
                clean_number(hourly["relative_humidity_2m"][i]),
                clean_number(hourly["wind_speed_10m"][i]),
                clean_number(hourly["shortwave_radiation"][i]),
            ),
        )

    return count


def process_air_quality(cur, raw_id, location_id, payload):
    fields = ["time", "pm10", "pm2_5", "dust"]

    hourly, count = get_hourly_rows(payload, fields)
    timezone_name = payload.get("timezone", "UTC")

    for i in range(count):
        observation_time = parse_timestamp(
            hourly["time"][i], timezone_name
        )

        cur.execute(
            """
            INSERT INTO air_quality (
                location_id,
                raw_id,
                observation_time,
                pm10_ugm3,
                pm2_5_ugm3,
                dust_ugm3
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
                location_id,
                raw_id,
                observation_time,
                clean_number(hourly["pm10"][i]),
                clean_number(hourly["pm2_5"][i]),
                clean_number(hourly["dust"][i]),
            ),
        )

    return count


def process_satellite(cur, raw_id, location_id, payload):
    fields = [
        "time",
        "shortwave_radiation",
        "direct_radiation",
        "diffuse_radiation",
        "direct_normal_irradiance",
        "global_tilted_irradiance",
        "shortwave_radiation_instant",
    ]

    hourly, count = get_hourly_rows(payload, fields)
    timezone_name = payload.get("timezone", "GMT")

    for i in range(count):
        observation_time = parse_timestamp(
            hourly["time"][i], timezone_name
        )

        cur.execute(
            """
            INSERT INTO satellite_radiation (
                location_id,
                raw_id,
                observation_time,
                shortwave_radiation_wm2,
                direct_radiation_wm2,
                diffuse_radiation_wm2,
                direct_normal_irradiance_wm2,
                global_tilted_irradiance_wm2,
                shortwave_radiation_instant_wm2,
                tilt_deg,
                azimuth_deg,
                interval_minutes
            )
            VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
            )
            ON CONFLICT (
                location_id,
                observation_time,
                tilt_deg,
                azimuth_deg,
                interval_minutes
            )
            DO UPDATE SET
                raw_id = EXCLUDED.raw_id,
                shortwave_radiation_wm2 =
                    EXCLUDED.shortwave_radiation_wm2,
                direct_radiation_wm2 =
                    EXCLUDED.direct_radiation_wm2,
                diffuse_radiation_wm2 =
                    EXCLUDED.diffuse_radiation_wm2,
                direct_normal_irradiance_wm2 =
                    EXCLUDED.direct_normal_irradiance_wm2,
                global_tilted_irradiance_wm2 =
                    EXCLUDED.global_tilted_irradiance_wm2,
                shortwave_radiation_instant_wm2 =
                    EXCLUDED.shortwave_radiation_instant_wm2
            """,
            (
                location_id,
                raw_id,
                observation_time,
                clean_number(hourly["shortwave_radiation"][i]),
                clean_number(hourly["direct_radiation"][i]),
                clean_number(hourly["diffuse_radiation"][i]),
                clean_number(
                    hourly["direct_normal_irradiance"][i]
                ),
                clean_number(
                    hourly["global_tilted_irradiance"][i]
                ),
                clean_number(
                    hourly["shortwave_radiation_instant"][i]
                ),
                SATELLITE_TILT,
                SATELLITE_AZIMUTH,
                SATELLITE_INTERVAL_MINUTES,
            ),
        )

    return count


def process_nasa_power(cur, raw_id, location_id, payload):
    properties = payload.get("properties", {})
    parameters = properties.get("parameter", {})

    variable_names = [
        "ALLSKY_SFC_SW_DWN",
        "T2M",
        "WS2M",
    ]

    for variable in variable_names:
        if not isinstance(parameters.get(variable), dict):
            raise ValueError(
                f"Missing NASA POWER variable: {variable}"
            )

    dates = set()

    for variable in variable_names:
        dates.update(parameters[variable].keys())

    count = 0

    for date_string in sorted(dates):
        observation_date = datetime.strptime(
            date_string, "%Y%m%d"
        ).date()

        cur.execute(
            """
            INSERT INTO nasa_power (
                location_id,
                raw_id,
                observation_date,
                allsky_sfc_sw_dwn_kwh_m2_day,
                t2m_c,
                ws2m_ms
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
                location_id,
                raw_id,
                observation_date,
                clean_number(
                    parameters["ALLSKY_SFC_SW_DWN"].get(date_string)
                ),
                clean_number(parameters["T2M"].get(date_string)),
                clean_number(parameters["WS2M"].get(date_string)),
            ),
        )

        count += 1

    return count


PROCESSORS = {
    "open_meteo_weather": process_weather,
    "open_meteo_air_quality": process_air_quality,
    "open_meteo_satellite": process_satellite,
    "nasa_power": process_nasa_power,
}



def process_kapsarc(cur, raw_id, location_id, payload):
    records = payload.get("results", [])

    if not isinstance(records, list):
        raise ValueError("KAPSARC payload must contain a results list")

    valid_types = {"Solar", "Wind", "Solar + Wind"}
    valid_statuses = {"Installed", "Planned"}

    for record in records:
        if not isinstance(record, dict):
            raise ValueError("Invalid KAPSARC record")

        # Clean text values without inventing missing information.
        def clean_text(value):
            if value is None:
                return None
            if not isinstance(value, str):
                raise ValueError("Expected a text value")
            value = value.strip()
            return value or None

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

        cur.execute(
            """
            INSERT INTO renewable_projects (
                raw_id, year, source, project_name, energy_type,
                capacity_mw, project_status, region, city
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (
                year, source, project_name, energy_type, capacity_mw,
                project_status, region, city
            )
            DO UPDATE SET raw_id = EXCLUDED.raw_id
            """,
            (
                raw_id,
                year,
                source,
                project_name,
                energy_type,
                capacity,
                status,
                region,
                city,
            ),
        )

    return len(records)


PROCESSORS["kapsarc"] = process_kapsarc


def process_pending_data():
    conn = get_connection()

    if conn is None:
        raise RuntimeError("Could not connect to the database")

    summary = {
        "processed": 0,
        "failed": 0,
        "rows_attempted": 0,
        "skipped": 0,
    }

    try:
        # Fetch pending supported records only.
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT raw_id, location_id, source, filename, payload
                FROM raw_data
                WHERE processing_status = 'pending'
                  AND source = ANY(%s)
                ORDER BY raw_id
                """,
                (list(SUPPORTED_SOURCES),),
            )
            records = cur.fetchall()

        for raw_id, location_id, source, filename, payload in records:
            try:

                if location_id is None and source != "kapsarc":
                    raise ValueError("Record has no location_id")

                if not isinstance(payload, dict):
                    raise ValueError("Raw payload is not a JSON object")

                processor = PROCESSORS[source]

                with conn.cursor() as cur:
                    rows_attempted = processor(
                        cur, raw_id, location_id, payload
                    )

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

                print(
                    f"[OK] {filename}: "
                    f"{rows_attempted} rows attempted"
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
                  AND source NOT IN (
                      'open_meteo_weather',
                      'open_meteo_air_quality',
                      'open_meteo_satellite',
                      'nasa_power',
                      'kapsarc'
                  )
                """
            )
            summary["skipped"] = cur.fetchone()[0]

    finally:
        conn.close()

    print("\n--- Processing summary ---")

    for key, value in summary.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    process_pending_data()