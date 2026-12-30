
import os
import logging
from time import perf_counter
import pyodbc
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")

# ODBC driver manager pooling (must be set before the first connection).
pyodbc.pooling = True
logger = logging.getLogger("uvicorn.error")


def get_connection():

    password = os.environ["DB_PASSWORD"].replace("}", "}}")

    connection_string = (
        f"DRIVER={{{os.environ['DB_DRIVER']}}};"
        f"SERVER={os.environ['DB_SERVER']},"
        f"{os.environ['DB_PORT']};"
        f"DATABASE={os.environ['DB_NAME']};"
        f"UID={os.environ['DB_USER']};"
        f"PWD={{{password}}};"
        "Encrypt=yes;"
        "TrustServerCertificate=yes;"
        "Connection Timeout=10;"
    )

    started = perf_counter()
    conn = pyodbc.connect(connection_string, timeout=10)
    elapsed = (perf_counter() - started) * 1000
    if elapsed >= 500:
        logger.info("DB connection: %.0f ms", elapsed)
    return conn


if __name__ == "__main__":

    conn = None

    try:
        conn = get_connection()
        cursor = conn.cursor()

        cursor.execute("SELECT DB_NAME()")
        result = cursor.fetchone()

        print("Connection successful!")
        print("Database:", result[0])

    except Exception as e:
        print("Connection failed:")
        print(e)

    finally:
        if conn is not None:
            conn.close()
