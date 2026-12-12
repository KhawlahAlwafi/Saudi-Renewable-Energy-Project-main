
from datetime import timezone

from database.connection import get_connection
from process_raw_data import process_weather, build_context

conn = get_connection()

try:
    with conn.cursor() as cur:
        # Use an existing forecast row and preserve its original values.
        cur.execute("""
            SELECT location_id, raw_id, forecast_model, lead_day,
                   forecast_issued_at, observation_time,
                   relative_humidity_2m_pct, wind_speed_10m_ms,
                   shortwave_radiation_wm2
            FROM weather_data
            ORDER BY weather_id
            LIMIT 1
        """)
        row = cur.fetchone()

        if row is None:
            raise RuntimeError("No weather record is available for testing")

        (location_id, raw_id, model, lead_day, issued_at, obs_time,
         old_humidity, old_wind, old_radiation) = row

        # Choose a visibly different temperature for the temporary test.
        test_temp = 55.5

        # Re-issue the same forecast (same issue time -> same lead_day).
        payload = {
            "collector_envelope_version": 2,
            "forecast_issued_at_utc": issued_at.isoformat(),
            "gti_config_name": "fixed_25_south",
            "models": {
                model: {
                    "utc_offset_seconds": 0,
                    "timezone": "GMT",
                    "hourly_units": {"wind_speed_10m": "m/s"},
                    "hourly": {
                        "time": [
                            obs_time.astimezone(timezone.utc)
                            .strftime("%Y-%m-%dT%H:%M")
                        ],
                        "temperature_2m": [test_temp],
                        "relative_humidity_2m": [old_humidity],
                        "wind_speed_10m": [old_wind],
                        "shortwave_radiation": [old_radiation],
                    },
                }
            },
        }

        try:
            count = process_weather(
                cur, build_context(cur, raw_id, location_id, payload)
            )

            cur.execute("""
                SELECT COUNT(*), MAX(temperature_2m_c)
                FROM weather_data
                WHERE location_id = %s AND forecast_model = %s
                  AND observation_time = %s AND lead_day = %s
            """, (location_id, model, obs_time, lead_day))

            rows, updated_temp = cur.fetchone()

            if count == 1 and rows == 1 and updated_temp == test_temp:
                print("PASS: Upsert updated the existing weather record.")
            else:
                print("FAIL: Upsert did not produce the expected result.")
                print("Rows attempted:", count, "matching rows:", rows)
                print("Observed temperature:", updated_temp)

        finally:
            # Undo the temporary change even if the check fails.
            conn.rollback()

    print("ROLLBACK completed; test changes were not committed.")

finally:
    conn.rollback()
    conn.close()
