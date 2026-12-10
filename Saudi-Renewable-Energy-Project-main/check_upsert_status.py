from database.connection import get_connection

conn = get_connection()

try:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT source, processing_status, COUNT(*)
            FROM raw_data
            GROUP BY source, processing_status
            ORDER BY source, processing_status
        """)

        print("=== Raw data status ===")
        for row in cur.fetchall():
            print(row)

        queries = {
            "weather_data": """
                SELECT COUNT(*), COUNT(DISTINCT (location_id, observation_time))
                FROM weather_data
            """,
            "air_quality": """
                SELECT COUNT(*), COUNT(DISTINCT (location_id, observation_time))
                FROM air_quality
            """,
            "satellite_radiation": """
                SELECT COUNT(*), COUNT(DISTINCT (
                    location_id, observation_time,
                    tilt_deg, azimuth_deg, interval_minutes
                ))
                FROM satellite_radiation
            """,
            "nasa_power": """
                SELECT COUNT(*), COUNT(DISTINCT (location_id, observation_date))
                FROM nasa_power
            """,
        }

        print("\n=== Target table counts ===")
        for table, query in queries.items():
            cur.execute(query)
            total, unique_keys = cur.fetchone()
            print(f"{table}: total={total}, unique_keys={unique_keys}")

finally:
    conn.close()
