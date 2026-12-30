
import sys
import hashlib
import json
from pathlib import Path
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from backend.database import get_connection

CSV_FILE = (
    BASE_DIR / "data" / "preview" / "customers_clean.csv"
)


# =====================================
# 1. CLEAN VALUE
# =====================================

def clean(value):

    if pd.isna(value):
        return None

    value = str(value).strip()

    return value if value else None


# =====================================
# 2. GENERATE CUSTOMER CODE
# =====================================

def generate_customer_code(row):

    parts = [
        clean(row["Customer Group"]),
        clean(row["Region"]),
        clean(row["Legal Entity"]),
        clean(row["Facility Name"])
    ]

    key = json.dumps(
        [
            value.casefold() if value else None
            for value in parts
        ],
        ensure_ascii=False
    )

    hash_value = hashlib.sha256(
        key.encode("utf-8")
    ).hexdigest()[:24].upper()

    return f"VN-{hash_value}"


# =====================================
# 3. LOAD CUSTOMER DATA
# =====================================

df = pd.read_csv(
    CSV_FILE,
    dtype=str,
    keep_default_na=False
)

df.columns = df.columns.str.strip()

df["CustomerCode"] = df.apply(
    generate_customer_code,
    axis=1
)

print("Total customer rows:", len(df))

# Check duplicate customer codes
duplicates = df[
    df.duplicated("CustomerCode", keep=False)
]

if not duplicates.empty:
    raise ValueError(
        f"Duplicate CustomerCode: {len(duplicates)} rows"
    )

# Check missing customer names
missing_name = df["Legal Entity"].apply(clean).isna()

print("Missing Legal Entity:", missing_name.sum())


# =====================================
# 4. PREVIEW
# =====================================

preview_columns = [
    "CustomerCode",
    "Customer Group",
    "Region",
    "Legal Entity",
    "Facility Name",
    "CustomerGOSID"
]

print("\n===== CUSTOMER PREVIEW =====")

print(
    df[preview_columns]
    .head(10)
    .to_string(index=False)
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

    # Get Customer Group + Region mapping

    cursor.execute("""
        SELECT
            g.GroupRegionID,
            g.CustomerGroup,
            r.RegionName
        FROM dbo.DimCustomerGroupRegion g
        JOIN dbo.DimRegion r
            ON g.RegionID = r.RegionID
    """)

    group_map = {
        (
            row.CustomerGroup.strip().casefold(),
            row.RegionName.strip().casefold()
        ): row.GroupRegionID
        for row in cursor.fetchall()
    }

    print("\nGroup mappings:", len(group_map))

    inserted = 0
    updated = 0

    # =====================================
    # 6. IMPORT CUSTOMER
    # =====================================

    for _, row in df.iterrows():

        customer_code = row["CustomerCode"]

        customer_group = clean(row["Customer Group"])
        region = clean(row["Region"])

        legal_entity = clean(row["Legal Entity"])
        facility = clean(row["Facility Name"])
        gosid = clean(row["CustomerGOSID"])

        country = clean(row.get("Country"))
        city = clean(row.get("City"))
        province = clean(row.get("Province"))
        location = clean(row.get("Location"))

        customer_type = clean(
            row.get("Customer Type")
        )

        customer_subtype = clean(
            row.get("Customer Sub Type")
        )

        purchase_preference = clean(
            row.get("Purchase Preference")
        )

        group_key = (
            customer_group.casefold(),
            region.casefold()
        )

        if group_key not in group_map:

            raise ValueError(
                f"Group Region not found: {group_key}"
            )

        group_region_id = group_map[group_key]

        # Fallback when Legal Entity is missing
        customer_name = (
            legal_entity
            or facility
            or customer_group
        )

        values = (
            customer_name,
            group_region_id,
            facility,
            gosid,
            country,
            city,
            province,
            location,
            customer_type,
            customer_subtype,
            purchase_preference
        )

        # Check existing customer

        cursor.execute("""
            SELECT CustomerID
            FROM dbo.DimCustomer
            WHERE CustomerCode = ?
        """, customer_code)

        existing = cursor.fetchone()

        if existing is None:

            cursor.execute("""
                INSERT INTO dbo.DimCustomer (
                    CustomerCode,
                    CustomerName,
                    GroupRegionID,
                    FacilityName,
                    CustomerGOSID,
                    Country,
                    City,
                    Province,
                    Location,
                    CustomerType,
                    CustomerSubType,
                    PurchasePreference
                )
                VALUES (
                    ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?
                )
            """, customer_code, *values)

            inserted += 1

        else:

            cursor.execute("""
                UPDATE dbo.DimCustomer
                SET
                    CustomerName = ?,
                    GroupRegionID = ?,
                    FacilityName = ?,
                    CustomerGOSID = ?,
                    Country = ?,
                    City = ?,
                    Province = ?,
                    Location = ?,
                    CustomerType = ?,
                    CustomerSubType = ?,
                    PurchasePreference = ?
                WHERE CustomerCode = ?
            """, *values, customer_code)

            updated += 1

        if (inserted + updated) % 50 == 0:

            print(
                "Processed:",
                inserted + updated,
                "/",
                len(df)
            )

    conn.commit()

    print("\n===== IMPORT RESULT =====")
    print("Inserted:", inserted)
    print("Updated:", updated)
    print("Total processed:", inserted + updated)
    print("Import successful!")

except Exception as e:

    conn.rollback()

    print("\nImport failed:", e)
    print("Transaction rolled back.")

    raise

finally:

    conn.close()
