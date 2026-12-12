
import argparse
import json
import logging
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

from database.connection import get_connection

from ingestion import (
    get_latest_files,
    calculate_payload_hash
)


PROJECT_ROOT = Path(__file__).resolve().parent

DEFAULT_INTERVAL = 3600
EXPECTED_DYNAMIC_FILES = 8
VERIFICATION_TIMEOUT = 120

KAPSARC_FILENAME = "kapsarc_renewables.json"


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

logger = logging.getLogger(__name__)


# Run an existing project script
def run_script(script_name, timeout):

    logger.info("Starting %s", script_name)

    subprocess.run(
        [sys.executable, "-u", str(PROJECT_ROOT / script_name)],
        cwd=PROJECT_ROOT,
        check=True,
        timeout=timeout
    )

    logger.info("Finished %s", script_name)


# Build the expected messages sent by the WebSocket producer
def get_expected_messages(files):

    expected_records = []

    for file_path in files:

        with file_path.open("r", encoding="utf-8") as file:
            data = json.load(file)

        if file_path.name == KAPSARC_FILENAME:

            records = data.get("results")

            if not isinstance(records, list):
                raise ValueError(
                    "KAPSARC dataset must contain a results list."
                )

            for index, record in enumerate(records, start=1):

                if not isinstance(record, dict):
                    raise ValueError(
                        f"Invalid KAPSARC record at position {index}."
                    )

                message_data = {
                    "total_count": len(records),
                    "results": [record]
                }

                expected_records.append((
                    KAPSARC_FILENAME,
                    calculate_payload_hash(message_data)
                ))

        else:

            expected_records.append((
                file_path.name,
                calculate_payload_hash(data)
            ))

    return expected_records


# Verify that all messages are stored in PostgreSQL
def verify_ingestion(files):

    expected_records = get_expected_messages(files)

    logger.info(
        "Expected WebSocket messages: %s",
        len(expected_records)
    )

    deadline = time.monotonic() + VERIFICATION_TIMEOUT

    while True:

        missing_records = []

        with closing(get_connection()) as connection:

            with connection.cursor() as cursor:

                for filename, payload_hash in expected_records:

                    cursor.execute("""
                        SELECT EXISTS (
                            SELECT 1
                            FROM raw_data
                            WHERE filename = %s
                            AND payload_hash = %s
                        );
                    """, (filename, payload_hash))

                    if not cursor.fetchone()[0]:
                        missing_records.append(
                            (filename, payload_hash)
                        )

        if not missing_records:

            logger.info(
                "Database verification successful: %s/%s messages",
                len(expected_records),
                len(expected_records)
            )

            return True

        if time.monotonic() >= deadline:

            logger.error(
                "Database verification failed: %s messages missing.",
                len(missing_records)
            )

            for filename, payload_hash in missing_records[:10]:
                logger.error(
                    "Missing message: %s | hash=%s",
                    filename,
                    payload_hash
                )

            return False

        logger.info(
            "Waiting for %s messages to reach PostgreSQL...",
            len(missing_records)
        )

        time.sleep(2)


# Execute one complete ingestion cycle
def run_cycle(replay_only=False):

    logger.info("=" * 50)
    logger.info("Starting scheduled ingestion cycle")

    try:

        previous_files = {
            path.name for path in get_latest_files()
        }

        if replay_only:

            logger.info(
                "Replay test mode: API collection skipped."
            )

        else:

            run_script("collector.py", timeout=600)

        latest_files = get_latest_files()

        dynamic_files = [
            path for path in latest_files
            if path.name != KAPSARC_FILENAME
        ]

        new_files = [
            path for path in dynamic_files
            if path.name not in previous_files
        ]

        logger.info(
            "Dynamic files available: %s",
            len(dynamic_files)
        )

        logger.info(
            "Newly collected files: %s",
            len(new_files)
        )

        complete_collection = (
            len(dynamic_files) == EXPECTED_DYNAMIC_FILES
            and (
                replay_only
                or len(new_files) == EXPECTED_DYNAMIC_FILES
            )
        )

        if not complete_collection:

            logger.warning(
                "Collection incomplete: some datasets may be missing or outdated."
            )

        # Send dynamic data and KAPSARC through WebSocket.
        run_script("websocket_producer.py", timeout=300)

        # Verify all expected raw messages.
        verified = verify_ingestion(latest_files)

        if not verified:

            logger.error(
                "Ingestion verification failed. ETL will not start."
            )

            return False

        # Transform raw data into relational tables.
        run_script("process_raw_data.py", timeout=600)

        if complete_collection:

            logger.info(
                "Ingestion and ETL cycle completed successfully."
            )

            return True

        logger.warning(
            "Cycle completed with collection issues."
        )

        return False

    except Exception:

        logger.exception(
            "Scheduled ingestion cycle failed."
        )

        return False


# Main scheduling loop
def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--interval-seconds",
        type=int,
        default=DEFAULT_INTERVAL
    )

    parser.add_argument(
        "--replay-only",
        action="store_true"
    )

    parser.add_argument(
        "--once",
        action="store_true"
    )

    args = parser.parse_args()

    if args.interval_seconds <= 0:

        parser.error(
            "Interval must be greater than zero."
        )

    logger.info(
        "Automated Ingestion Scheduler started."
    )

    logger.info(
        "Collection interval: %s seconds",
        args.interval_seconds
    )

    while True:

        started_at = time.monotonic()

        success = run_cycle(args.replay_only)

        if args.once:

            return 0 if success else 1

        elapsed = time.monotonic() - started_at

        wait_time = max(
            0,
            args.interval_seconds - elapsed
        )

        logger.info(
            "Next cycle in %.1f seconds.",
            wait_time
        )

        time.sleep(wait_time)


if __name__ == "__main__":

    try:

        raise SystemExit(main())

    except KeyboardInterrupt:

        logger.info(
            "Scheduler stopped by user."
        )
