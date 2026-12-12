
from database.connection import get_connection
from process_raw_data import process_air_quality, build_context

conn = get_connection()

if conn is None:
    raise RuntimeError("Could not connect to the database")

try:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT location_id, raw_id, observation_time,
                   pm10_ugm3, pm2_5_ugm3, dust_ugm3
            FROM air_quality
            ORDER BY observation_time
            LIMIT 1
        """)
        row = cur.fetchone()

        if row is None:
            raise RuntimeError("No air quality record is available")

        location_id, raw_id, obs_time, old_pm10, old_pm25, old_dust = row

        test_pm10 = 123.456

        payload = {
            "timezone": "UTC",
            "hourly": {
                "time": [obs_time.strftime("%Y-%m-%dT%H:%M")],
                "pm10": [test_pm10],
                "pm2_5": [old_pm25],
                "dust": [old_dust],
            },
        }

        try:
            count = process_air_quality(
                cur, build_context(cur, raw_id, location_id, payload)
            )

            cur.execute("""
                SELECT pm10_ugm3
                FROM air_quality
                WHERE location_id = %s
                  AND observation_time = %s
            """, (location_id, obs_time))

            result = cur.fetchone()
            updated_pm10 = result[0] if result else None

            if count == 1 and updated_pm10 == test_pm10:
                print("PASS: Air quality Upsert updated the existing record.")
            else:
                print("FAIL: Air quality Upsert did not update as expected.")
                print("Rows attempted:", count)
                print("Observed PM10:", updated_pm10)

        finally:
            conn.rollback()

    print("ROLLBACK completed; test changes were not committed.")

finally:
    conn.rollback()
    conn.close()
