
import os
from pathlib import Path

import psycopg2
from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parent.parent

load_dotenv(PROJECT_ROOT / ".env")


def get_connection():
    return psycopg2.connect(
        host=os.environ["POSTGRES_HOST"],
        port=int(os.environ["POSTGRES_PORT"]),
        database=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        connect_timeout=10,
        options="-c timezone=UTC"
    )


def test_connection():
    connection = None

    try:
        connection = get_connection()

        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT
                    current_database(),
                    current_user,
                    current_setting('server_version'),
                    current_setting('TimeZone'),
                    inet_server_port();
            """)

            result = cursor.fetchone()

            print("Database connection successful!")
            print(f"Database: {result[0]}")
            print(f"Username: {result[1]}")
            print(f"PostgreSQL version: {result[2]}")
            print(f"Time zone: {result[3]}")
            print(f"Internal server port: {result[4]}")

            cursor.execute("""
                SELECT COUNT(*)
                FROM information_schema.tables
                WHERE table_schema = 'public'
                AND table_type = 'BASE TABLE';
            """)

            table_count = cursor.fetchone()[0]
            print(f"Number of tables: {table_count}")

        return True

    except (psycopg2.Error, KeyError, ValueError) as error:
        print(f"Database connection test failed: {error}")
        return False

    finally:
        if connection is not None:
            connection.close()
            print("Database connection closed.")


if __name__ == "__main__":
    raise SystemExit(0 if test_connection() else 1)
