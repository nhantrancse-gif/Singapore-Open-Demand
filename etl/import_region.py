
import sys
from pathlib import Path
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from backend.database import get_connection

# Read cleaned customer data
CSV_FILE = (
    BASE_DIR / "data" / "preview" / "customers_clean.csv"
)

df = pd.read_csv(CSV_FILE)

# Get unique regions
regions = (
    df["Region"]
    .dropna()
    .astype(str)
    .str.strip()
)

regions = sorted(set(r for r in regions if r))

print("Total regions:", len(regions))

for region in regions:
    print("-", region)

# Preview mode
if "--apply" not in sys.argv:
    print("\nPreview only. No data written.")
    sys.exit(0)

# Connect to SQL Server
conn = get_connection()

try:
    cursor = conn.cursor()

    for region in regions:

        cursor.execute(
            """
            IF NOT EXISTS (
                SELECT 1
                FROM dbo.DimRegion
                WHERE RegionName = ?
            )
            BEGIN
                INSERT INTO dbo.DimRegion (RegionName)
                VALUES (?)
            END
            """,
            region,
            region
        )

        print("Processed:", region)

    conn.commit()

    print("\nImport successful!")

except Exception as e:

    conn.rollback()

    print("Import failed:", e)
    raise

finally:

    conn.close()
