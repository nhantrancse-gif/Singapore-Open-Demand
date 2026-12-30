
import sys
from pathlib import Path
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from backend.database import get_connection

CSV_FILE = (
    BASE_DIR / "data" / "preview" / "customers_clean.csv"
)

COMMODITIES = ["CORN", "SBM", "FW", "CGM"]


# =====================================
# 1. LOAD MASTER DATA
# =====================================

df = pd.read_csv(
    CSV_FILE,
    dtype=str,
    keep_default_na=False
)

df.columns = df.columns.str.strip()


# =====================================
# 2. TRANSFORM TRADER 1 AND TRADER 2
# =====================================

assignments = df.melt(
    id_vars=["Customer Group", "Region"],
    value_vars=["Trader 1", "Trader 2"],
    var_name="TraderRole",
    value_name="TraderEmail"
)

assignments["TraderEmail"] = (
    assignments["TraderEmail"]
    .str.strip()
    .str.lower()
)

assignments = assignments[
    assignments["TraderEmail"] != ""
]

assignments = assignments[
    ["Customer Group", "Region", "TraderEmail"]
].drop_duplicates()

base_count = len(assignments)


# =====================================
# 3. ASSIGN ALL 4 COMMODITIES
# =====================================

commodity_df = pd.DataFrame({
    "CommodityCode": COMMODITIES
})

assignments = assignments.merge(
    commodity_df,
    how="cross"
)

assignments = assignments.drop_duplicates()


# =====================================
# 4. PREVIEW
# =====================================

print("\n===== ASSIGNMENT SUMMARY =====")

print(
    "Total Traders:",
    assignments["TraderEmail"].nunique()
)

print(
    "Trader + Customer Group + Region:",
    base_count
)

print("Commodities per assignment:", len(COMMODITIES))

print("Total assignments:", len(assignments))

print("\n===== PREVIEW =====")

print(
    assignments.head(20).to_string(index=False)
)

print("\n===== ASSIGNMENTS BY COMMODITY =====")

print(
    assignments.groupby("CommodityCode")
    .size()
    .to_string()
)

if "--apply" not in sys.argv:

    print("\nPreview only.")
    print("No data written to SQL Server.")

    sys.exit(0)


# =====================================
# 5. CONNECT DATABASE
# =====================================

conn = get_connection()
conn.autocommit = False

try:

    cursor = conn.cursor()

    # Load TraderID mapping

    cursor.execute("""
        SELECT TraderID, Email
        FROM dbo.DimTrader
        WHERE IsActive = 1
    """)

    trader_map = {
        row.Email.strip().lower(): row.TraderID
        for row in cursor.fetchall()
    }


    # Load CommodityID mapping

    cursor.execute("""
        SELECT CommodityID, CommodityCode
        FROM dbo.DimCommodity
        WHERE IsActive = 1
    """)

    commodity_map = {
        row.CommodityCode.strip().upper():
        row.CommodityID
        for row in cursor.fetchall()
    }


    # Load Customer Group + Region mapping

    cursor.execute("""
        SELECT
            g.GroupRegionID,
            g.CustomerGroup,
            r.RegionName
        FROM dbo.DimCustomerGroupRegion g
        JOIN dbo.DimRegion r
            ON g.RegionID = r.RegionID
        WHERE g.IsActive = 1
          AND r.IsActive = 1
    """)

    group_map = {
        (
            row.CustomerGroup.strip().casefold(),
            row.RegionName.strip().casefold()
        ): row.GroupRegionID
        for row in cursor.fetchall()
    }


    # =====================================
    # 6. VALIDATE MAPPING
    # =====================================

    missing_traders = (
        set(assignments["TraderEmail"])
        - set(trader_map)
    )

    if missing_traders:

        raise ValueError(
            f"Traders not found in DimTrader: "
            f"{missing_traders}"
        )

    missing_commodities = (
        set(COMMODITIES) - set(commodity_map)
    )

    if missing_commodities:

        raise ValueError(
            f"Missing commodities: "
            f"{missing_commodities}"
        )


    # =====================================
    # 7. IMPORT ASSIGNMENTS
    # =====================================

    inserted = 0
    reactivated = 0
    skipped = 0

    for _, row in assignments.iterrows():

        trader_id = trader_map[
            row["TraderEmail"]
        ]

        commodity_id = commodity_map[
            row["CommodityCode"]
        ]

        group_key = (
            row["Customer Group"].strip().casefold(),
            row["Region"].strip().casefold()
        )

        if group_key not in group_map:

            raise ValueError(
                f"Group Region not found: {group_key}"
            )

        group_region_id = group_map[group_key]

        cursor.execute("""
            SELECT AssignmentID, IsActive
            FROM dbo.TraderAssignment
            WHERE TraderID = ?
              AND GroupRegionID = ?
              AND CommodityID = ?
        """,
            trader_id,
            group_region_id,
            commodity_id
        )

        existing = cursor.fetchone()

        if existing is None:

            cursor.execute("""
                INSERT INTO dbo.TraderAssignment (
                    TraderID,
                    GroupRegionID,
                    CommodityID,
                    IsActive
                )
                VALUES (?, ?, ?, 1)
            """,
                trader_id,
                group_region_id,
                commodity_id
            )

            inserted += 1

        elif not existing.IsActive:

            cursor.execute("""
                UPDATE dbo.TraderAssignment
                SET IsActive = 1
                WHERE AssignmentID = ?
            """, existing.AssignmentID)

            reactivated += 1

        else:

            skipped += 1

        processed = inserted + reactivated + skipped

        if processed % 100 == 0:

            print(
                "Processed:",
                processed,
                "/",
                len(assignments)
            )

    conn.commit()

    print("\n===== IMPORT RESULT =====")
    print("Inserted:", inserted)
    print("Reactivated:", reactivated)
    print("Already exists:", skipped)
    print("Total processed:", len(assignments))
    print("Import successful!")

except Exception as e:

    conn.rollback()

    print("\nImport failed:", e)
    print("Transaction rolled back.")

    raise

finally:

    conn.close()
