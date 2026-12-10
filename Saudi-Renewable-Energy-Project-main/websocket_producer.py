
import asyncio
import json
import os
from pathlib import Path

import websockets

from ingestion import get_latest_files


PROJECT_ROOT = Path(__file__).resolve().parent

WEBSOCKET_URL = os.getenv(
    "WEBSOCKET_URL",
    "ws://localhost:8765"
)

# Prefer the dataset packaged inside the Docker image.
# Fall back to data_sources when running locally.
STATIC_KAPSARC_FILE = (
    PROJECT_ROOT / "static_data" / "kapsarc_renewables.json"
)

LOCAL_KAPSARC_FILE = (
    PROJECT_ROOT / "data_sources" / "kapsarc_renewables.json"
)


def get_kapsarc_file():
    if STATIC_KAPSARC_FILE.is_file():
        return STATIC_KAPSARC_FILE

    if LOCAL_KAPSARC_FILE.is_file():
        return LOCAL_KAPSARC_FILE

    raise FileNotFoundError(
        "KAPSARC dataset was not found."
    )


async def send_data():

    # Select the latest dynamic API files.
    files = [
        file_path
        for file_path in get_latest_files()
        if file_path.name != "kapsarc_renewables.json"
    ]

    if not files:
        raise RuntimeError(
            "No collected dynamic data files found."
        )

    kapsarc_file = get_kapsarc_file()

    with kapsarc_file.open("r", encoding="utf-8") as file:
        kapsarc_data = json.load(file)

    records = kapsarc_data.get("results")

    if not isinstance(records, list):
        raise ValueError(
            "KAPSARC dataset must contain a results list."
        )

    print(f"Found {len(files)} dynamic data files.")
    print(f"Found {len(records)} KAPSARC records.")

    print("Connecting to WebSocket Server...")

    async with websockets.connect(
        WEBSOCKET_URL,
        max_size=10 * 1024 * 1024
    ) as websocket:

        print("Connected successfully!")

        # Send dynamic API datasets.
        for file_path in files:

            with file_path.open(
                "r",
                encoding="utf-8"
            ) as file:
                data = json.load(file)

            message = {
                "filename": file_path.name,
                "data": data
            }

            await websocket.send(
                json.dumps(message, ensure_ascii=False)
            )

            print(f"Sent dynamic data: {file_path.name}")

        # Stream KAPSARC one project per message.
        for index, record in enumerate(records, start=1):

            if not isinstance(record, dict):
                raise ValueError(
                    f"Invalid KAPSARC record at position {index}."
                )

            message = {
                "filename": "kapsarc_renewables.json",
                "data": {
                    "total_count": len(records),
                    "results": [record]
                }
            }

            await websocket.send(
                json.dumps(message, ensure_ascii=False)
            )

            print(
                f"Sent KAPSARC record {index}/{len(records)}"
            )

    print("All dynamic files and KAPSARC records sent successfully!")


if __name__ == "__main__":
    asyncio.run(send_data())
