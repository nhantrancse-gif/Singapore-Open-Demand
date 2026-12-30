
import sys
from pathlib import Path
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from backend.database import get_connection

CSV_FILE = (
    BASE_DIR / "data" / "preview" / "customers_clean.csv"
)

# Read customer data
df = pd.read_csv(CSV_FILE)

# Get unique Customer Group + Region
groups = (
    df[["Customer Group", "Region"]]
    .dropna()
    .drop_duplicates()
    .sort_values(["Customer Group", "Region"])
)

print("Total Customer Groups:", groups["Customer Group"].nunique())
print("Total Group + Region:", len(groups))

# Preview
print("\n===== PREVIEW =====")
print(groups.head(10).to_string(index=False))

if "--apply" not in sys.argv:
    print("\nPreview only. No data written.")
    sys.exit(0)

# Connect SQL Server
conn = get_connection()

try:

    cursor = conn.cursor()

    # Get RegionID mapping
    cursor.execute("""
        SELECT RegionID, RegionName
        FROM dbo.DimRegion
    """)

    region_map = {
        row.RegionName: row.RegionID
        for row in cursor.fetchall()
    }

    inserted = 0
    skipped = 0

    for _, row in groups.iterrows():

        customer_group = str(row["Customer Group"]).strip()
        region_name = str(row["Region"]).strip()

        if region_name not in region_map:
            raise ValueError(
                f"Region not found: {region_name}"
            )

        region_id = region_map[region_name]

        # Check existing Customer Group + Region
        cursor.execute("""
            SELECT GroupRegionID
            FROM dbo.DimCustomerGroupRegion
            WHERE CustomerGroup = ?
              AND RegionID = ?
        """, customer_group, region_id)

        existing = cursor.fetchone()

        if existing is None:

            cursor.execute("""
                INSERT INTO dbo.DimCustomerGroupRegion (
                    CustomerGroup,
                    RegionID
                )
                VALUES (?, ?)
            """, customer_group, region_id)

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
