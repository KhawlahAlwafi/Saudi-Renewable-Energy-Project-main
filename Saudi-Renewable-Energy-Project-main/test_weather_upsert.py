
from database.connection import get_connection
from process_raw_data import process_weather

conn = get_connection()

try:
    with conn.cursor() as cur:
        # Use an existing weather record and preserve its original values.
        cur.execute("""
            SELECT location_id, raw_id, observation_time,
                   temperature_2m_c, relative_humidity_2m_pct,
                   wind_speed_10m_ms, shortwave_radiation_wm2
            FROM weather_data
            ORDER BY weather_id
            LIMIT 1
        """)
        row = cur.fetchone()

        if row is None:
            raise RuntimeError("No weather record is available for testing")

        location_id, raw_id, obs_time, old_temp, old_humidity, old_wind, old_radiation = row

        # Choose a visibly different temperature for the temporary test.
        test_temp = 123.456

        payload = {
            "timezone": "UTC",
            "hourly": {
                "time": [obs_time.strftime("%Y-%m-%dT%H:%M")],
                "temperature_2m": [test_temp],
                "relative_humidity_2m": [old_humidity],
                "wind_speed_10m": [old_wind],
                "shortwave_radiation": [old_radiation],
            },
        }

        try:
            count = process_weather(cur, raw_id, location_id, payload)

            cur.execute("""
                SELECT temperature_2m_c
                FROM weather_data
                WHERE location_id = %s AND observation_time = %s
            """, (location_id, obs_time))

            updated_temp = cur.fetchone()[0]

            if count == 1 and updated_temp == test_temp:
                print("PASS: Upsert updated the existing weather record.")
            else:
                print("FAIL: Upsert did not produce the expected result.")
                print("Rows attempted:", count)
                print("Observed temperature:", updated_temp)

        finally:
            # Undo the temporary change even if the check fails.
            conn.rollback()

    print("ROLLBACK completed; test changes were not committed.")

finally:
    conn.rollback()
    conn.close()
