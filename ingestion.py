
import json
import hashlib
import re
from pathlib import Path

from psycopg2.extras import Json
from database.connection import get_connection


PROJECT_ROOT = Path(__file__).resolve().parent
DATA_FOLDER = PROJECT_ROOT / "data_sources"

SOURCE_MAP = {
    "weather": "open_meteo_weather",
    "satellite": "open_meteo_satellite",
    "air_quality": "open_meteo_air_quality",
    "nasa_power": "nasa_power"
}

FILE_PATTERN = re.compile(
    r"^(?P<location>Sakaka|Dumat_Al_Jandal)_"
    r"(?P<dataset>weather|satellite|air_quality|nasa_power)"
    r"_(?P<timestamp>\d{8}_\d{6})_collected\.json$"
)


# Identify the data source and location
def identify_dataset(filename):

    if filename == "kapsarc_renewables.json":
        return "kapsarc", None

    match = FILE_PATTERN.fullmatch(filename)

    if match is None:
        raise ValueError(
            f"Unsupported filename: {filename}"
        )

    location_name = match.group("location")
    dataset = match.group("dataset")

    return SOURCE_MAP[dataset], location_name


# Generate a hash for duplicate detection
def calculate_payload_hash(data):

    canonical_json = json.dumps(
        data,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False
    )

    return hashlib.sha256(
        canonical_json.encode("utf-8")
    ).hexdigest()


# Store the original data in PostgreSQL
def ingest_message(message):

    if not isinstance(message, dict):
        raise ValueError(
            "Message must be a JSON object."
        )

    if "filename" not in message or "data" not in message:
        raise ValueError(
            "Message requires filename and data."
        )

    filename = message["filename"]
    data = message["data"]

    if not isinstance(filename, str):
        raise ValueError(
            "Filename must be a string."
        )

    if not isinstance(data, dict):
        raise ValueError(
            "Data must be a JSON object."
        )

    source, location_name = identify_dataset(filename)

    payload_hash = calculate_payload_hash(data)

    connection = get_connection()

    try:
        with connection:
            with connection.cursor() as cursor:

                location_id = None

                if location_name is not None:

                    cursor.execute("""
                        SELECT location_id
                        FROM locations
                        WHERE location_name = %s;
                    """, (location_name,))

                    result = cursor.fetchone()

                    if result is None:
                        raise ValueError(
                            f"Location not found: {location_name}"
                        )

                    location_id = result[0]

                cursor.execute("""
                    INSERT INTO raw_data (
                        location_id,
                        source,
                        filename,
                        payload,
                        payload_hash
                    )
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (filename, payload_hash)
                    DO NOTHING
                    RETURNING raw_id;
                """, (
                    location_id,
                    source,
                    filename,
                    Json(data),
                    payload_hash
                ))

                result = cursor.fetchone()

                if result is None:
                    status = "duplicate"
                    raw_id = None

                else:
                    status = "inserted"
                    raw_id = result[0]

        return status, raw_id

    finally:
        connection.close()



# Select the latest collected file for each dataset
def get_latest_files():

    latest_files = {}

    for file_path in DATA_FOLDER.glob("*.json"):

        if not file_path.is_file():
            continue

        match = FILE_PATTERN.fullmatch(file_path.name)

        if match is None:
            continue

        key = (
            match.group("location"),
            match.group("dataset")
        )

        modified_time = file_path.stat().st_mtime_ns

        selection_key = (
            modified_time,
            file_path.name
        )

        if (
            key not in latest_files
            or selection_key > latest_files[key][0]
        ):
            latest_files[key] = (
                selection_key,
                file_path
            )

    selected_files = [
        item[1]
        for item in latest_files.values()
    ]

    static_kapsarc_file = (
        PROJECT_ROOT
        / "static_data"
        / "kapsarc_renewables.json"
    )

    local_kapsarc_file = (
        DATA_FOLDER
        / "kapsarc_renewables.json"
    )

    kapsarc_file = (
        static_kapsarc_file
        if static_kapsarc_file.is_file()
        else local_kapsarc_file
    )

    if kapsarc_file.is_file():
        selected_files.append(kapsarc_file)

    return sorted(selected_files)



# Test ingestion using existing JSON files
def ingest_local_files():

    files = get_latest_files()

    if not files:
        print("No supported JSON files found.")
        return False

    inserted = 0
    duplicates = 0
    failed = 0

    print("Renewable Energy Data Ingestion")
    print(f"Files selected: {len(files)}")
    print("-" * 50)

    for file_path in files:

        try:
            with file_path.open(
                "r",
                encoding="utf-8"
            ) as file:

                data = json.load(file)

            message = {
                "filename": file_path.name,
                "data": data
            }

            status, raw_id = ingest_message(message)

            if status == "inserted":

                inserted += 1

                print(
                    f"[INSERTED] {file_path.name} "
                    f"(raw_id={raw_id})"
                )

            else:

                duplicates += 1

                print(
                    f"[DUPLICATE] {file_path.name}"
                )

        except Exception as error:

            failed += 1

            print(
                f"[FAILED] {file_path.name}: {error}"
            )

    print("-" * 50)
    print("Ingestion Summary")
    print(f"Total files: {len(files)}")
    print(f"Inserted: {inserted}")
    print(f"Duplicates skipped: {duplicates}")
    print(f"Failed: {failed}")

    return failed == 0


if __name__ == "__main__":

    raise SystemExit(
        0 if ingest_local_files() else 1
    )
