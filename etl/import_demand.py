
import sys
import argparse
import hashlib
import json

from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from decimal import Decimal, ROUND_HALF_UP

import pandas as pd


# =====================================
# PROJECT CONFIGURATION
# =====================================

BASE_DIR = Path(__file__).resolve().parent.parent

sys.path.insert(0, str(BASE_DIR))

from backend.database import get_connection


EXCEL_FILE = (
    BASE_DIR
    / "data"
    / "Vietnam Master Data (2).xlsx"
)

COMMODITIES = {
    "Corn": "CORN",
    "Soybean Meal": "SBM",
    "Feed Wheat": "FW",
    "CGM": "CGM"
}


# =====================================
# HELPER FUNCTIONS
# =====================================

def clean(value):

    if pd.isna(value):
        return None

    value = str(value).strip()

    return value if value else None


def generate_customer_code(row):

    values = [
        clean(row["Customer Group"]),
        clean(row["Region"]),
        clean(row["Legal Entity"]),
        clean(row["Facility Name"])
    ]

    normalized = [
        value.casefold() if value else None
        for value in values
    ]

    raw = json.dumps(
        normalized,
        ensure_ascii=False
    )

    code = hashlib.sha256(
        raw.encode("utf-8")
    ).hexdigest()[:24].upper()

    return "VN-" + code


# =====================================
# READ MASTER DATA
# =====================================

def load_data():

    df = pd.read_excel(
        EXCEL_FILE,
        sheet_name="data",
        header=6
    )

    df.columns = df.columns.astype(str).str.strip()

    required_columns = [
        "Customer Group",
        "Region",
        "Legal Entity",
        "Facility Name",
        *COMMODITIES.keys()
    ]

    missing_columns = [
        col for col in required_columns
        if col not in df.columns
    ]

    if missing_columns:

        raise ValueError(
            f"Missing columns: {missing_columns}"
        )

    for col in [
        "Customer Group",
        "Region",
        "Legal Entity",
        "Facility Name"
    ]:

        df[col] = df[col].map(clean)

    print("Original rows:", len(df))

    df = df.dropna(
        subset=["Customer Group", "Region"]
    ).copy()

    df["CustomerCode"] = df.apply(
        generate_customer_code,
        axis=1
    )

    duplicates = df[
        df["CustomerCode"].duplicated(keep=False)
    ]

    if not duplicates.empty:

        print(duplicates[
            ["CustomerCode", "Customer Group",
             "Region", "Legal Entity", "Facility Name"]
        ])

        raise ValueError(
            "Duplicate CustomerCode found"
        )

    print("Customer rows:", len(df))

    return df


# =====================================
# VALIDATE DEMAND
# =====================================

def validate_demand(df, blank_zero):

    total_invalid = 0
    total_negative = 0
    total_missing = 0

    print("\n===== DEMAND VALIDATION =====")

    for col in COMMODITIES:

        original = df[col].replace(
            r"^\s*$",
            None,
            regex=True
        )

        numeric = pd.to_numeric(
            original,
            errors="coerce"
        )

        invalid = (
            original.notna()
            & numeric.isna()
        )

        negative = numeric.lt(0)

        missing = original.isna()

        total_invalid += int(invalid.sum())
        total_negative += int(negative.sum())
        total_missing += int(missing.sum())

        print("\nCommodity:", col)
        print("Invalid:", invalid.sum())
        print("Negative:", negative.sum())
        print("Missing:", missing.sum())
        print("Total Demand:", numeric.sum())

        if invalid.any():

            print("Invalid values:")

            print(df.loc[
                invalid,
                ["Customer Group", "Legal Entity", col]
            ].to_string(index=False))

        df[col] = numeric

    if total_invalid > 0:

        raise ValueError(
            "Non-numeric demand values found. Fix Excel first."
        )

    if total_negative > 0:

        raise ValueError(
            "Negative demand values found"
        )

    if total_missing > 0 and not blank_zero:

        raise ValueError(
            "Missing demand values found. "
            "Use --blank-zero only if blanks mean zero."
        )

    if blank_zero:

        for col in COMMODITIES:

            df[col] = df[col].fillna(0)

    return df


# =====================================
# TRANSFORM DATA
# =====================================

def transform_demand(df):

    demand = df.melt(

        id_vars=["CustomerCode"],

        value_vars=list(COMMODITIES.keys()),

        var_name="Commodity",

        value_name="DemandMT"
    )

    demand["CommodityCode"] = (
        demand["Commodity"].map(COMMODITIES)
    )

    current_month = datetime.now(
        ZoneInfo("Asia/Ho_Chi_Minh")
    ).date().replace(day=1)

    months = pd.date_range(
        start=current_month,
        periods=13,
        freq="MS"
    ).date.tolist()

    print("\n===== IMPORT SUMMARY =====")

    print("Customer count:", len(df))
    print("Commodity count:", len(COMMODITIES))
    print("Month count:", len(months))

    print("First month:", months[0])
    print("Last month:", months[-1])

    print(
        "Expected SQL records:",
        len(demand) * len(months)
    )

    print("\nMonthly demand by commodity:")

    print(
        demand.groupby("CommodityCode")[
            "DemandMT"
        ].sum()
    )

    return demand, months


# =====================================
# IMPORT TO SQL SERVER
# =====================================

def import_to_sql(demand, months):

    conn = get_connection()
    conn.autocommit = False

    try:

        cursor = conn.cursor()

        cursor.execute("SET XACT_ABORT ON")

        # Load Customer mapping

        cursor.execute("""
            SELECT CustomerID, CustomerCode
            FROM dbo.DimCustomer
            WHERE IsActive = 1
        """)

        customer_map = {
            row.CustomerCode.strip(): row.CustomerID
            for row in cursor.fetchall()
        }

        # Load Commodity mapping

        cursor.execute("""
            SELECT CommodityID, CommodityCode
            FROM dbo.DimCommodity
            WHERE IsActive = 1
        """)

        commodity_map = {
            row.CommodityCode.strip(): row.CommodityID
            for row in cursor.fetchall()
        }

        # Validate customer mapping

        missing_customers = (
            set(demand["CustomerCode"])
            - set(customer_map)
        )

        if missing_customers:

            print(
                "Missing CustomerCodes:",
                sorted(missing_customers)[:20]
            )

            raise ValueError(
                f"{len(missing_customers)} customers "
                "not found in DimCustomer"
            )

        # Validate commodity mapping

        missing_commodities = (
            set(demand["CommodityCode"])
            - set(commodity_map)
        )

        if missing_commodities:

            raise ValueError(
                f"Missing commodities: {missing_commodities}"
            )

        # Validate months

        cursor.execute("""
            SELECT MonthDate
            FROM dbo.DimMonth
        """)

        existing_months = {
            row.MonthDate
            for row in cursor.fetchall()
        }

        missing_months = (
            set(months) - existing_months
        )

        if missing_months:

            raise ValueError(
                f"Missing months: {missing_months}"
            )

        # Prepare records

        records = []

        for row in demand.itertuples(index=False):

            customer_id = customer_map[
                row.CustomerCode
            ]

            commodity_id = commodity_map[
                row.CommodityCode
            ]

            demand_mt = Decimal(
                str(row.DemandMT)
            ).quantize(
                Decimal("0.001"),
                rounding=ROUND_HALF_UP
            )

            for month in months:

                records.append((
                    customer_id,
                    commodity_id,
                    month,
                    demand_mt
                ))

        print("\nPrepared records:", len(records))

        # Create temporary staging table

        cursor.execute("""
            CREATE TABLE #DemandStage (

                CustomerID INT NOT NULL,

                CommodityID INT NOT NULL,

                DeliveryMonth DATE NOT NULL,

                DemandMT DECIMAL(18,3) NOT NULL,

                PRIMARY KEY (
                    CustomerID,
                    CommodityID,
                    DeliveryMonth
                )
            )
        """)

        # Insert staging data in batches

        batch_size = 400

        for start in range(
            0, len(records), batch_size
        ):

            batch = records[
                start:start + batch_size
            ]

            placeholders = ",".join(
                ["(?, ?, ?, ?)"] * len(batch)
            )

            params = [
                value
                for record in batch
                for value in record
            ]

            sql = """
                INSERT INTO #DemandStage (
                    CustomerID,
                    CommodityID,
                    DeliveryMonth,
                    DemandMT
                )
                VALUES
            """ + placeholders

            cursor.execute(sql, *params)

            print(
                f"Staged {start + len(batch)}"
                f"/{len(records)}"
            )

        # Update existing demand

        cursor.execute("""
            UPDATE target

            SET target.DemandMT = source.DemandMT,

                target.UpdatedAt = SYSUTCDATETIME()

            FROM dbo.MasterDemand target

            JOIN #DemandStage source

                ON target.CustomerID = source.CustomerID

                AND target.CommodityID = source.CommodityID

                AND target.DeliveryMonth = source.DeliveryMonth

            WHERE target.DemandMT <> source.DemandMT
        """)

        updated = cursor.rowcount

        # Insert new demand

        cursor.execute("""
            INSERT INTO dbo.MasterDemand (

                CustomerID,

                CommodityID,

                DeliveryMonth,

                DemandMT,

                UpdatedAt
            )

            SELECT

                s.CustomerID,

                s.CommodityID,

                s.DeliveryMonth,

                s.DemandMT,

                SYSUTCDATETIME()

            FROM #DemandStage s

            WHERE NOT EXISTS (

                SELECT 1

                FROM dbo.MasterDemand d
                    WITH (UPDLOCK, HOLDLOCK)

                WHERE d.CustomerID = s.CustomerID

                  AND d.CommodityID = s.CommodityID

                  AND d.DeliveryMonth = s.DeliveryMonth
            )
        """)

        inserted = cursor.rowcount

        # Validate imported records

        cursor.execute("""
            SELECT COUNT(*)

            FROM dbo.MasterDemand d

            JOIN #DemandStage s

                ON d.CustomerID = s.CustomerID

                AND d.CommodityID = s.CommodityID

                AND d.DeliveryMonth = s.DeliveryMonth

                AND d.DemandMT = s.DemandMT
        """)

        verified = cursor.fetchone()[0]

        if verified != len(records):

            raise RuntimeError(
                f"Verification failed: "
                f"{verified}/{len(records)}"
            )

        conn.commit()

        print("\n===== IMPORT SUCCESS =====")

        print("Inserted:", inserted)

        print("Updated:", updated)

        print("Verified:", verified)

        print("Transaction committed.")

    except Exception as e:

        conn.rollback()

        print("\nIMPORT FAILED:", e)

        print("Transaction rolled back.")

        raise

    finally:

        conn.close()


# =====================================
# MAIN
# =====================================

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--apply",
        action="store_true"
    )

    parser.add_argument(
        "--blank-zero",
        action="store_true"
    )

    args = parser.parse_args()

    df = load_data()

    df = validate_demand(
        df,
        args.blank_zero
    )

    demand, months = transform_demand(df)

    if not args.apply:

        print("\nPREVIEW MODE")

        print("No data written to SQL Server.")

        return

    import_to_sql(demand, months)


if __name__ == "__main__":

    main()
