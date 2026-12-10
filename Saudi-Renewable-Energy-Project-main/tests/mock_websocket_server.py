
import asyncio
import json
from pathlib import Path

import websockets


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_FOLDER = PROJECT_ROOT / "data_sources"


async def send_test_data(websocket):

    files = sorted(
        DATA_FOLDER.glob(
            "Sakaka_weather_????????_??????_collected.json"
        )
    )

    if not files:
        print("No test data file found.")
        return

    file_path = files[-1]

    with file_path.open("r", encoding="utf-8") as file:
        data = json.load(file)

    message = {
        "filename": file_path.name,
        "data": data
    }

    print("Consumer connected.")

    for attempt in range(2):

        await websocket.send(json.dumps(message))

        print(
            f"Test message {attempt + 1} sent: "
            f"{file_path.name}"
        )

        await asyncio.sleep(2)

    await websocket.wait_closed()


async def main():

    async with websockets.serve(
        send_test_data,
        "127.0.0.1",
        8765
    ):

        print("Mock WebSocket server running.")
        print("ws://localhost:8765")
        print("Waiting for consumer...")

        await asyncio.Future()


if __name__ == "__main__":

    try:
        asyncio.run(main())

    except KeyboardInterrupt:
        print("Mock server stopped.")
