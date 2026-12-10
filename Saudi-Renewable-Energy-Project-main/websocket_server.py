
import asyncio
import os
import logging
import websockets
from websockets.exceptions import ConnectionClosed

HOST = os.getenv("WEBSOCKET_HOST", "localhost")
PORT = int(os.getenv("WEBSOCKET_PORT", "8765"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

logger = logging.getLogger(__name__)

consumers = set()


async def handle_connection(websocket):
    consumers.add(websocket)

    logger.info("Client connected.")

    try:
        async for message in websocket:
            logger.info("Message received from producer.")

            disconnected = set()

            for consumer in tuple(consumers):
                if consumer is websocket:
                    continue

                try:
                    await consumer.send(message)
                    logger.info("Message forwarded to consumer.")

                except ConnectionClosed:
                    disconnected.add(consumer)

            consumers.difference_update(disconnected)

    except ConnectionClosed:
        logger.info("Client disconnected.")

    finally:
        consumers.discard(websocket)


async def main():
    async with websockets.serve(
        handle_connection,
        HOST,
        PORT,
        max_size=10 * 1024 * 1024
    ):
        logger.info(
            "WebSocket Server running at ws://%s:%s",
            HOST,
            PORT
        )

        await asyncio.Future()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("WebSocket Server stopped.")
