
from datetime import timezone

from database.connection import get_connection
from process_raw_data import process_nasa_power, build_context

conn = get_connection()

if conn is None:
    raise RuntimeError("Could not connect to the database")

try:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT location_id, raw_id, observation_time, t2m_c
            FROM nasa_power_hourly
            ORDER BY observation_time
            LIMIT 1
        """)
        row = cur.fetchone()

        if row is None:
            raise RuntimeError("No hourly NASA POWER record is available")

        location_id, raw_id, obs_time, old_temp = row

        key = obs_time.astimezone(timezone.utc).strftime("%Y%m%d%H")
        test_radiation = 123.456

        payload = {
            "properties": {
                "parameter": {
                    "ALLSKY_SFC_SW_DWN": {key: test_radiation},
                    "T2M": {key: old_temp},
                }
            }
        }

        try:
            count = process_nasa_power(
                cur, build_context(cur, raw_id, location_id, payload)
            )

            cur.execute("""
                SELECT allsky_sfc_sw_dwn_wm2
                FROM nasa_power_hourly
                WHERE location_id = %s
                  AND observation_time = %s
            """, (location_id, obs_time))

            result = cur.fetchone()
            updated_radiation = result[0] if result else None

            if count == 1 and updated_radiation == test_radiation:
                print("PASS: NASA POWER hourly upsert updated the existing record.")
            else:
                print("FAIL: NASA POWER upsert did not update as expected.")
                print("Rows attempted:", count)
                print("Observed radiation:", updated_radiation)

        finally:
            conn.rollback()

    print("ROLLBACK completed; test changes were not committed.")

finally:
    conn.rollback()
    conn.close()
