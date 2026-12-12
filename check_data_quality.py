
import json
import os
import re

DATA_FOLDER = "data_sources"

# Match timestamped collector files
FILE_PATTERN = re.compile(
    r"^(?P<dataset>.+)_(?P<timestamp>\d{8}_\d{6})_collected\.json$"
)


def count_null_values(data):
    if isinstance(data, dict):
        return sum(count_null_values(v) for v in data.values())

    if isinstance(data, list):
        return sum(count_null_values(v) for v in data)

    # NASA POWER uses -999 as its fill value for missing / unpublished data.
    return 1 if data is None or data == -999 else 0


def find_null_paths(data, path="root"):
    paths = []

    if isinstance(data, dict):
        for key, value in data.items():
            paths.extend(find_null_paths(value, f"{path}.{key}"))

    elif isinstance(data, list):
        for index, value in enumerate(data):
            paths.extend(find_null_paths(value, f"{path}[{index}]"))

    elif data is None or data == -999:
        paths.append(path)

    return paths



def get_latest_files():
    latest_files = {}

    for filename in os.listdir(DATA_FOLDER):
        match = FILE_PATTERN.match(filename)

        if not match:
            continue

        dataset = match.group("dataset")
        timestamp = match.group("timestamp")

        # Extract location from the dataset name
        if dataset.startswith("Dumat_Al_Jandal_"):
            location = "Dumat_Al_Jandal"
            dataset_name = dataset[len("Dumat_Al_Jandal_"):]

        elif dataset.startswith("Sakaka_"):
            location = "Sakaka"
            dataset_name = dataset[len("Sakaka_"):]

        else:
            continue

        # Keep the latest file for each location and dataset
        key = (location, dataset_name)

        if (
            key not in latest_files
            or timestamp > latest_files[key][0]
        ):
            latest_files[key] = (timestamp, filename)

    return [
        filename
        for timestamp, filename in sorted(latest_files.values())
    ]



def check_file(filename):
    file_path = os.path.join(DATA_FOLDER, filename)

    print(f"\nChecking: {filename}")

    try:
        with open(file_path, "r", encoding="utf-8") as file:
            data = json.load(file)

        null_count = count_null_values(data)

        print("JSON format: Valid")
        print(f"Missing values (null or -999 fill): {null_count}")

        if isinstance(data, dict):
            print(f"Top-level keys: {list(data.keys())}")

            if isinstance(data.get("hourly"), dict):
                print("Hourly variables:")

                for key, values in data["hourly"].items():
                    if isinstance(values, list):
                        print(f"  {key}: {len(values)} records")

            elif "properties" in data:
                print("NASA POWER data structure detected.")

        elif isinstance(data, list):
            print(f"Number of records: {len(data)}")

        if null_count > 0:
            print("Missing value locations:")

            for path in find_null_paths(data):
                print(f"  {path}")

            print("Result: Null values detected.")
        else:
            print("Result: No null values found.")

    except json.JSONDecodeError:
        print("ERROR: Invalid JSON format.")

    except Exception as error:
        print(f"ERROR: {error}")


print("LATEST DATA QUALITY CHECK")
print("=" * 50)

latest_files = get_latest_files()

if not latest_files:
    print("No timestamped collected files found.")

else:
    print(f"Latest files found: {len(latest_files)}")

    for filename in latest_files:
        check_file(filename)

print("\nKAPSARC DATA QUALITY CHECK")
print("=" * 50)

kapsarc_path = os.path.join(
    DATA_FOLDER,
    "kapsarc_renewables.json"
)

if os.path.exists(kapsarc_path):
    try:
        with open(kapsarc_path, "r", encoding="utf-8") as file:
            kapsarc_data = json.load(file)

        records = kapsarc_data.get("results", [])

        print(f"KAPSARC records: {len(records)}")
        print(f"Missing values: {count_null_values(records)}")

        print("\nKAPSARC MISSING DATA DETAILS")

        for index, record in enumerate(records):
            if (
                record.get("location") is None
                or record.get("city") is None
                or record.get("project_name") is None
            ):
                print(f"\nRecord number: {index}")
                print(json.dumps(
                    record,
                    indent=4,
                    ensure_ascii=False
                ))

        print("\nKAPSARC DUPLICATE CANDIDATE CHECK")

        seen = {}

        for record in records:
            key = (
                record.get("project_name"),
                record.get("type_solar_wind"),
                record.get("capacity"),
                record.get("installed_planned")
            )

            seen.setdefault(key, []).append(record)

        for key, matching_records in seen.items():
            if len(matching_records) > 1:
                print(f"\nPossible duplicate: {key}")
                print(f"Number of records: {len(matching_records)}")

                for record in matching_records:
                    print(
                        f"Year: {record.get('year')} | "
                        f"Source: {record.get('source')} | "
                        f"City: {record.get('city')}"
                    )

    except (json.JSONDecodeError, OSError) as error:
        print(f"KAPSARC ERROR: {error}")

else:
    print("KAPSARC file not found.")

print("\nCLEANED KAPSARC DATA QUALITY CHECK")
print("=" * 50)

cleaned_path = os.path.join(
    DATA_FOLDER,
    "kapsarc_renewables_cleaned.json"
)

if os.path.exists(cleaned_path):
    try:
        with open(cleaned_path, "r", encoding="utf-8") as file:
            cleaned_data = json.load(file)

        records = (
            cleaned_data
            if isinstance(cleaned_data, list)
            else cleaned_data.get("results", [])
            if isinstance(cleaned_data, dict)
            else []
        )

        print(f"Cleaned records: {len(records)}")
        print(f"Missing values: {count_null_values(records)}")

        if isinstance(records, list):
            print(
                "Exact duplicate records:",
                len(records) - len({
                    json.dumps(r, sort_keys=True, ensure_ascii=False)
                    for r in records
                })
            )

        print("Cleaned data check completed.")

    except (json.JSONDecodeError, OSError) as error:
        print(f"Cleaned data ERROR: {error}")

else:
    print("Cleaned KAPSARC file not found.")

print("\nData quality check completed!")
