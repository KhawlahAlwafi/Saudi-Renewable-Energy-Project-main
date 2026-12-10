
from database.connection import get_connection
from process_raw_data import process_nasa_power

conn = get_connection()

if conn is None:
    raise RuntimeError("Could not connect to the database")

try:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT location_id, raw_id, observation_date,
                   allsky_sfc_sw_dwn_kwh_m2_day,
                   t2m_c, ws2m_ms
            FROM nasa_power
            ORDER BY observation_date
            LIMIT 1
        """)
        row = cur.fetchone()

        if row is None:
            raise RuntimeError("No NASA POWER record is available")

        location_id, raw_id, obs_date, old_radiation, old_temp, old_wind = row

        date_string = obs_date.strftime("%Y%m%d")
        test_radiation = 123.456

        payload = {
            "properties": {
                "parameter": {
                    "ALLSKY_SFC_SW_DWN": {
                        date_string: test_radiation
                    },
                    "T2M": {
                        date_string: old_temp
                    },
                    "WS2M": {
                        date_string: old_wind
                    },
                }
            }
        }

        try:
            count = process_nasa_power(
                cur, raw_id, location_id, payload
            )

            cur.execute("""
                SELECT allsky_sfc_sw_dwn_kwh_m2_day
                FROM nasa_power
                WHERE location_id = %s
                  AND observation_date = %s
            """, (location_id, obs_date))

            result = cur.fetchone()
            updated_radiation = result[0] if result else None

            if count == 1 and updated_radiation == test_radiation:
                print("PASS: NASA POWER Upsert updated the existing record.")
            else:
                print("FAIL: NASA POWER Upsert did not update as expected.")
                print("Rows attempted:", count)
                print("Observed radiation:", updated_radiation)

        finally:
            conn.rollback()

    print("ROLLBACK completed; test changes were not committed.")

finally:
    conn.rollback()
    conn.close()
