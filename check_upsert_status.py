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
                SELECT COUNT(*), COUNT(DISTINCT (
                    location_id, forecast_model, observation_time, lead_day
                ))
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
            "nasa_power (legacy daily)": """
                SELECT COUNT(*), COUNT(DISTINCT (location_id, observation_date))
                FROM nasa_power
            """,
            "nasa_power_hourly": """
                SELECT COUNT(*), COUNT(DISTINCT (location_id, observation_time))
                FROM nasa_power_hourly
            """,
            "tilted_irradiance": """
                SELECT COUNT(*), COUNT(DISTINCT (
                    location_id, config_id, observation_time, interval_minutes
                ))
                FROM tilted_irradiance
            """,
            "renewable_projects": """
                SELECT COUNT(*), COUNT(DISTINCT project_record_id)
                FROM renewable_projects
            """,
            "data_quality_flags": """
                SELECT COUNT(*), COUNT(DISTINCT flag_id)
                FROM data_quality_flags
            """,
        }

        print("\n=== Target table counts ===")
        for table, query in queries.items():
            cur.execute(query)
            total, unique_keys = cur.fetchone()
            print(f"{table}: total={total}, unique_keys={unique_keys}")

finally:
    conn.close()
