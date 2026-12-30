
import sys
from pathlib import Path
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from backend.database import get_connection

CSV_FILE = (
    BASE_DIR / "data" / "preview" / "customers_clean.csv"
)

df = pd.read_csv(
    CSV_FILE,
    dtype=str,
    keep_default_na=False
)

# Combine Trader 1 and Trader 2
trader_values = pd.concat([
    df["Trader 1"],
    df["Trader 2"]
])

trader_values = trader_values.str.strip()

# Remove empty values and duplicates
traders = {}

for value in trader_values:

    if value:
        traders.setdefault(value.casefold(), value)

print("Total unique trader values:", len(traders))

# Validate email format
invalid = [
    value for value in traders.values()
    if not pd.Series([value]).str.fullmatch(
        r"[^@\s]+@[^@\s]+\.[^@\s]+"
    ).iloc[0]
]

print("Non-email trader values:", len(invalid))

if "--apply" not in sys.argv:

    print("\nPreview only.")
    print("No data written to SQL Server.")

    sys.exit(0)

# Do not invent email addresses
if invalid:

    raise ValueError(
        "Trader values contain names or invalid emails. "
        "An approved TraderName-to-Email mapping is required."
    )

conn = get_connection()
conn.autocommit = False

try:

    cursor = conn.cursor()

    inserted = 0
    skipped = 0

    for value in traders.values():

        email = value.lower()

        # Temporary display name from email
        trader_name = (
            email.split("@")[0]
            .replace(".", " ")
            .replace("_", " ")
            .title()
        )

        cursor.execute("""
            SELECT TraderID
            FROM dbo.DimTrader
            WHERE Email = ?
        """, email)

        existing = cursor.fetchone()

        if existing is None:

            cursor.execute("""
                INSERT INTO dbo.DimTrader (
                    TraderName,
                    Email
                )
                VALUES (?, ?)
            """, trader_name, email)

            inserted += 1

        else:

            skipped += 1

    conn.commit()

    print("\n===== IMPORT RESULT =====")
    print("Inserted:", inserted)
    print("Already exists:", skipped)
    print("Import successful!")

except Exception as e:

    conn.rollback()

    print("Import failed:", e)

    raise

finally:

    conn.close()
