
from database.connection import get_connection
from process_raw_data import process_kapsarc, build_context

conn = get_connection()

if conn is None:
    raise RuntimeError("Could not connect to the database")

try:
    with conn.cursor() as cur:

        # Retrieve an existing KAPSARC record.
        cur.execute("""
            SELECT raw_id, year, source, project_name,
                   energy_type, capacity_mw, project_status,
                   region, city
            FROM v_renewable_projects
            LIMIT 1
        """)

        row = cur.fetchone()

        if row is None:
            raise RuntimeError(
                "No KAPSARC record is available for testing"
            )

        (
            raw_id, year, source, project_name,
            energy_type, capacity, status, region, city
        ) = row

        # Add surrounding whitespace to test text cleaning.
        payload = {
            "results": [{
                "year": year,
                "source": f" {source} ",
                "project_name": (
                    f" {project_name} "
                    if project_name is not None else None
                ),
                "type_solar_wind": f" {energy_type} ",
                "capacity": capacity,
                "installed_planned": f" {status} ",
                "location": (
                    f" {region} " if region is not None else None
                ),
                "city": f" {city} " if city is not None else None,
            }]
        }

        try:
            rows_attempted = process_kapsarc(
                cur, build_context(cur, raw_id, None, payload)
            )

            # Verify that the original record was updated,
            # not duplicated.
            cur.execute("""
                SELECT COUNT(*)
                FROM v_renewable_projects
                WHERE year = %s
                  AND source = %s
                  AND project_name IS NOT DISTINCT FROM %s
                  AND energy_type = %s
                  AND capacity_mw = %s
                  AND project_status = %s
                  AND region IS NOT DISTINCT FROM %s
                  AND city IS NOT DISTINCT FROM %s
            """, (
                year, source, project_name, energy_type,
                capacity, status, region, city
            ))

            matching_records = cur.fetchone()[0]

            if rows_attempted == 1 and matching_records == 1:
                print("PASS: KAPSARC upsert worked correctly.")
                print("PASS: Text cleaning worked correctly.")
                print("PASS: No duplicate record was created.")
            else:
                print("FAIL: Unexpected KAPSARC upsert result.")
                print("Rows attempted:", rows_attempted)
                print("Matching records:", matching_records)

        finally:
            conn.rollback()

    print("ROLLBACK completed; test changes were not committed.")

finally:
    conn.rollback()
    conn.close()
