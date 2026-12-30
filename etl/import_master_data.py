
from pathlib import Path
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent

EXCEL_FILE = BASE_DIR / "data" / "Vietnam Master Data (2).xlsx"

COMMODITIES = {
    "Corn": "CORN",
    "Soybean Meal": "SBM",
    "Feed Wheat": "FW",
    "CGM": "CGM",
}


def load_master_data():

    df = pd.read_excel(
        EXCEL_FILE,
        sheet_name="data",
        header=6,
        dtype={"CustomerGOSID": str}
    )

    df.columns = df.columns.str.strip()

    print("Original rows:", len(df))

    # Clean text columns
    text_columns = [
        "Customer Group",
        "Legal Entity",
        "CustomerGOSID",
        "Facility Name",
        "Region",
        "Country",
        "Trader 1",
        "Trader 2"
    ]

    for col in text_columns:
        df[col] = df[col].astype("string").str.strip()
        df[col] = df[col].replace("", pd.NA)

    # Remove rows without customer group
    df = df.dropna(
        subset=["Customer Group", "Region"]
    ).copy()

    print("Customer rows:", len(df))

    # Convert commodity quantities to numeric
    for col in COMMODITIES:

        original = df[col].copy()

        df[col] = pd.to_numeric(
            df[col], errors="coerce"
        )

        invalid = original.notna() & df[col].isna()

        if invalid.any():
            print(
                f"WARNING: {col} has "
                f"{invalid.sum()} non-numeric values"
            )

    return df


def validate_master_data(df):

    print("\n===== DATA VALIDATION =====")

    for col in [
        "Legal Entity",
        "CustomerGOSID",
        "Facility Name",
        "Trader 1",
        "Trader 2"
    ]:
        print(f"Missing {col}: {df[col].isna().sum()}")

    factory_key = [
        "Customer Group",
        "Region",
        "Legal Entity",
        "Facility Name"
    ]

    duplicates = df[
        df.duplicated(factory_key, keep=False)
    ]

    print("Potential duplicate rows:", len(duplicates))

    print("\n===== COMMODITY VALIDATION =====")

    for col in COMMODITIES:

        print(f"\nCommodity: {col}")
        print("Missing:", df[col].isna().sum())
        print("Negative:", df[col].lt(0).sum())
        print("Total:", df[col].sum())

    return duplicates


def transform_demand(df):

    demand = df.melt(
        id_vars=[
            "Customer Group",
            "Region",
            "Legal Entity",
            "CustomerGOSID",
            "Facility Name"
        ],
        value_vars=list(COMMODITIES.keys()),
        var_name="Commodity",
        value_name="DemandMT"
    )

    demand["CommodityCode"] = (
        demand["Commodity"].map(COMMODITIES)
    )

    return demand


def main():

    df = load_master_data()

    duplicates = validate_master_data(df)

    demand = transform_demand(df)

    print("\n===== SUMMARY =====")
    print("Customer rows:", len(df))
    print("Demand rows:", len(demand))
    print("Regions:", df["Region"].nunique())
    print("Groups:", df["Customer Group"].nunique())

    output = BASE_DIR / "data" / "preview"
    output.mkdir(exist_ok=True)

    df.to_csv(
        output / "customers_clean.csv",
        index=False,
        encoding="utf-8-sig"
    )

    demand.to_csv(
        output / "demand_long.csv",
        index=False,
        encoding="utf-8-sig"
    )

    duplicates.to_csv(
        output / "duplicate_customers.csv",
        index=False,
        encoding="utf-8-sig"
    )

    print("\nPreview files generated.")
    print("No data written to SQL Server.")


if __name__ == "__main__":
    main()
