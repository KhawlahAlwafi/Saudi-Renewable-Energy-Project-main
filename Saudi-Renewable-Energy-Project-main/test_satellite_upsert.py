
from database.connection import get_connection
from process_raw_data import process_satellite

conn = get_connection()

if conn is None:
    raise RuntimeError("Could not connect to the database")

try:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT
                location_id,
                raw_id,
                observation_time,
                tilt_deg,
                azimuth_deg,
                interval_minutes,
                shortwave_radiation_wm2,
                shortwave_radiation_instant_wm2,
                direct_radiation_wm2,
                diffuse_radiation_wm2,
                direct_normal_irradiance_wm2,
                global_tilted_irradiance_wm2
            FROM satellite_radiation
            ORDER BY observation_time
            LIMIT 1
        """)

        row = cur.fetchone()

        if row is None:
            raise RuntimeError(
                "No satellite record is available"
            )

        (
            location_id,
            raw_id,
            obs_time,
            tilt,
            azimuth,
            interval,
            old_ghi,
            old_instant,
            old_direct,
            old_diffuse,
            old_dni,
            old_gti,
        ) = row

        test_ghi = 123.456

        payload = {
            "timezone": "UTC",
            "hourly": {
                "time": [
                    obs_time.strftime("%Y-%m-%dT%H:%M")
                ],
                "shortwave_radiation": [test_ghi],
                "shortwave_radiation_instant": [old_instant],
                "direct_radiation": [old_direct],
                "diffuse_radiation": [old_diffuse],
                "direct_normal_irradiance": [old_dni],
                "global_tilted_irradiance": [old_gti],
            },
        }

        try:
            count = process_satellite(
                cur, raw_id, location_id, payload
            )

            cur.execute("""
                SELECT shortwave_radiation_wm2
                FROM satellite_radiation
                WHERE location_id = %s
                  AND observation_time = %s
                  AND tilt_deg = %s
                  AND azimuth_deg = %s
                  AND interval_minutes = %s
            """, (
                location_id,
                obs_time,
                tilt,
                azimuth,
                interval,
            ))

            result = cur.fetchone()
            updated_ghi = result[0] if result else None

            if count == 1 and updated_ghi == test_ghi:
                print(
                    "PASS: Satellite Upsert updated "
                    "the existing record."
                )
            else:
                print(
                    "FAIL: Satellite Upsert did not "
                    "update as expected."
                )
                print("Rows attempted:", count)
                print("Observed GHI:", updated_ghi)

        finally:
            conn.rollback()

    print(
        "ROLLBACK completed; "
        "test changes were not committed."
    )

finally:
    conn.rollback()
    conn.close()
