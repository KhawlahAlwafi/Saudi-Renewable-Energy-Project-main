
import csv
import json
import math
from pathlib import Path
from collections import Counter

BASE = Path(__file__).resolve().parent
DATA = BASE / "data_sources"

SOURCE = DATA / "kapsarc_renewables.json"
CSV_OUT = DATA / "kapsarc_renewables_cleaned.csv"
JSON_OUT = DATA / "kapsarc_renewables_cleaned.json"
DB_CSV_OUT = DATA / "kapsarc_renewables_db_ready.csv"
REPORT = BASE / "etl_cleaning_report.txt"

REQUIRED = [
    "year",
    "source",
    "project_name",
    "type_solar_wind",
    "capacity",
    "installed_planned",
    "location",
    "city",
]

VALID_TYPES = {"Solar", "Wind", "Solar + Wind"}
VALID_STATUSES = {"Installed", "Planned"}

DB_COLUMN_MAPPING = {
    "type_solar_wind": "energy_type",
    "capacity": "capacity_mw",
    "installed_planned": "project_status",
    "location": "region",
}


def missing(value):
    return value is None or (
        isinstance(value, str) and not value.strip()
    )


def main():
    if not SOURCE.exists():
        raise FileNotFoundError(f"Source file not found: {SOURCE}")

    with SOURCE.open("r", encoding="utf-8") as f:
        original = json.load(f)

    records = original.get("results", [])

    if not isinstance(records, list):
        raise ValueError("'results' must be a list.")

    cleaned = []
    issues = []
    missing_counts = Counter()
    seen = set()
    duplicate_candidates = []

    for number, record in enumerate(records, start=1):
        if not isinstance(record, dict):
            issues.append(
                f"Record {number}: invalid record format"
            )
            continue

        # 1. Clean surrounding whitespace in text fields
        row = {
            key: value.strip() if isinstance(value, str) else value
            for key, value in record.items()
        }

        # 2. Check missing required values
        for field in REQUIRED:
            if missing(row.get(field)):
                missing_counts[field] += 1
                issues.append(
                    f"Record {number}: missing {field}"
                )

        # 3. Validate and convert capacity
        try:
            value = row.get("capacity")

            if isinstance(value, bool):
                raise ValueError

            value = float(value)

            if not math.isfinite(value) or value <= 0:
                raise ValueError

            row["capacity"] = value

        except (TypeError, ValueError):
            issues.append(
                f"Record {number}: invalid capacity"
            )

        # 4. Validate and convert year
        try:
            value = row.get("year")

            if isinstance(value, bool):
                raise ValueError

            year = int(value)

            if str(value).strip() != str(year):
                raise ValueError

            if not 1900 <= year <= 2100:
                raise ValueError

            row["year"] = year

        except (TypeError, ValueError):
            issues.append(
                f"Record {number}: invalid year"
            )

        # 5. Validate energy type
        energy_type = row.get("type_solar_wind")

        if not missing(energy_type):
            if energy_type not in VALID_TYPES:
                issues.append(
                    f"Record {number}: invalid energy type"
                )

        # 6. Validate project status
        status = row.get("installed_planned")

        if not missing(status):
            if status not in VALID_STATUSES:
                issues.append(
                    f"Record {number}: invalid project status"
                )

        # 7. Flag exact duplicate candidates without deleting
        key_fields = (
            "year",
            "source",
            "project_name",
            "type_solar_wind",
            "capacity",
            "installed_planned",
            "location",
            "city",
        )

        key = tuple(
            str(row.get(field, "")).strip().casefold()
            if row.get(field) is not None
            else None
            for field in key_fields
        )

        if key in seen:
            duplicate_candidates.append(number)
            issues.append(
                f"Record {number}: possible exact duplicate"
            )

        seen.add(key)
        cleaned.append(row)

    # 8. Save cleaned CSV using original column names
    fields = list(dict.fromkeys(
        key for row in cleaned for key in row
    ))

    with CSV_OUT.open(
        "w", encoding="utf-8-sig", newline=""
    ) as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(cleaned)

    # 9. Save cleaned JSON while preserving original metadata
    output = original.copy()
    output["results"] = cleaned

    with JSON_OUT.open("w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
        f.write("\n")

    # 10. Transform column names for renewable_projects
    db_records = [
        {
            DB_COLUMN_MAPPING.get(key, key): value
            for key, value in row.items()
        }
        for row in cleaned
    ]

    db_fields = list(dict.fromkeys(
        key for row in db_records for key in row
    ))

    with DB_CSV_OUT.open(
        "w", encoding="utf-8-sig", newline=""
    ) as f:
        writer = csv.DictWriter(f, fieldnames=db_fields)
        writer.writeheader()
        writer.writerows(db_records)

    # 11. Create data quality report
    report = [
        "ETL & DATA QUALITY REPORT",
        "=========================",
        f"Input records: {len(records)}",
        f"Output records: {len(cleaned)}",
        "Original file changed: No",
        "Records automatically deleted: 0",
        f"Validation issues: {len(issues)}",
        f"Possible exact duplicates: {len(duplicate_candidates)}",
        "",
        "Missing values by field:",
    ]

    report.extend(
        f"{field}: {missing_counts[field]}"
        for field in REQUIRED
    )

    report.extend(["", "Validation details:"])
    report.extend(issues or ["No validation issues found."])

    report.extend([
        "",
        "Possible exact duplicates (record numbers):",
        str(duplicate_candidates),
        "",
        f"Cleaned CSV: {CSV_OUT.name}",
        f"Cleaned JSON: {JSON_OUT.name}",
        f"Database-ready CSV: {DB_CSV_OUT.name}",
    ])

    REPORT.write_text(
        "\n".join(report) + "\n",
        encoding="utf-8",
    )

    # 12. Print results
    print("ETL and validation completed.")
    print("Input records:", len(records))
    print("Output records:", len(cleaned))
    print("Validation issues:", len(issues))
    print("Possible exact duplicates:", len(duplicate_candidates))
    print("Cleaned CSV:", CSV_OUT)
    print("Cleaned JSON:", JSON_OUT)
    print("Database-ready CSV:", DB_CSV_OUT)
    print("Report:", REPORT)


if __name__ == "__main__":
    main()
