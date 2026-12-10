
import asyncio
import json
import os
import logging
import tempfile
from pathlib import Path

import psycopg2
import websockets
from websockets.exceptions import ConnectionClosed

from dotenv import load_dotenv
from ingestion import ingest_message


PROJECT_ROOT = Path(__file__).resolve().parent

load_dotenv(PROJECT_ROOT / ".env")

WEBSOCKET_URL = os.getenv(
    "WEBSOCKET_URL",
    "ws://localhost:8765"
)

RECONNECT_DELAY = 5
READY_FILE = Path(tempfile.gettempdir()) / "consumer.ready"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

logger = logging.getLogger(__name__)


# Process incoming WebSocket messages
async def process_message(raw_message):
    try:
        message = json.loads(raw_message)

        status, raw_id = await asyncio.to_thread(
            ingest_message,
            message
        )

        filename = message["filename"]

        if status == "inserted":
            logger.info(
                "INSERTED | %s | raw_id=%s",
                filename,
                raw_id
            )

        elif status == "duplicate":
            logger.info(
                "DUPLICATE SKIPPED | %s",
                filename
            )

    except (ValueError, TypeError) as error:
        logger.warning(
            "Invalid message: %s",
            error
        )

    except psycopg2.Error as error:
        logger.error(
            "Database ingestion failed: %s",
            error
        )


# Connect to the server and receive data continuously
async def consume_data():

    READY_FILE.unlink(missing_ok=True)

    while True:
        try:
            logger.info(
                "Connecting to %s",
                WEBSOCKET_URL
            )

            async with websockets.connect(
                WEBSOCKET_URL,
                open_timeout=10,
                ping_interval=20,
                ping_timeout=20,
                max_size=10 * 1024 * 1024
            ) as websocket:

                logger.info(
                    "Connected to WebSocket server."
                )

                READY_FILE.touch()

                logger.info(
                    "Waiting for incoming data..."
                )

                async for raw_message in websocket:
                    await process_message(raw_message)

                logger.warning(
                    "Server closed the connection."
                )

        except (
            OSError,
            asyncio.TimeoutError,
            ConnectionClosed
        ) as error:

            logger.warning(
                "Connection unavailable: %s",
                error
            )

        finally:
            READY_FILE.unlink(missing_ok=True)

        logger.info(
            "Reconnecting in %s seconds...",
            RECONNECT_DELAY
        )

        await asyncio.sleep(RECONNECT_DELAY)


if __name__ == "__main__":

    try:
        asyncio.run(consume_data())

    except KeyboardInterrupt:
        logger.info("WebSocket consumer stopped.")
