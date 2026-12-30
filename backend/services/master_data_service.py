
from datetime import date

from backend.database import get_connection


# ==========================================
# MASTER DATA SERVICE
# ==========================================

def get_master_data(
    as_of_month: date,
    search: str | None = None,
    region_id: int | None = None,
    group_region_id: int | None = None,
    trader_id: int | None = None,
    include_inactive: bool = False,
    page: int = 1,
    page_size: int = 100
):

    conn = get_connection()

    try:

        cursor = conn.cursor()

        # ==================================
        # 1. BUILD FILTERS
        # ==================================

        conditions = ["1 = 1"]
        params = []

        if not include_inactive:

            conditions.extend([
                "c.IsActive = 1",
                "g.IsActive = 1",
                "r.IsActive = 1"
            ])

        if region_id is not None:

            conditions.append(
                "r.RegionID = ?"
            )

            params.append(region_id)

        if group_region_id is not None:

            conditions.append(
                "g.GroupRegionID = ?"
            )

            params.append(group_region_id)

        if search and search.strip():

            keyword = f"%{search.strip()}%"

            conditions.append("""
                (
                    c.CustomerName LIKE ?
                    OR c.FacilityName LIKE ?
                    OR g.CustomerGroup LIKE ?
                    OR c.CustomerCode LIKE ?
                    OR c.CustomerGOSID LIKE ?
                )
            """)

            params.extend([keyword] * 5)

        if trader_id is not None:

            conditions.append("""
                EXISTS (
                    SELECT 1

                    FROM dbo.TraderAssignment a

                    JOIN dbo.DimTrader t
                        ON a.TraderID = t.TraderID

                    JOIN dbo.DimCommodity co
                        ON a.CommodityID = co.CommodityID

                    WHERE a.GroupRegionID =
                          c.GroupRegionID

                      AND a.TraderID = ?

                      AND a.IsActive = 1
                      AND t.IsActive = 1
                      AND co.IsActive = 1
                )
            """)

            params.append(trader_id)

        where_clause = " AND ".join(
            conditions
        )

        # ==================================
        # 2. COUNT TOTAL CUSTOMERS
        # ==================================

        count_sql = f"""
            SELECT COUNT_BIG(*)

            FROM dbo.DimCustomer c

            JOIN dbo.DimCustomerGroupRegion g
                ON c.GroupRegionID =
                   g.GroupRegionID

            JOIN dbo.DimRegion r
                ON g.RegionID = r.RegionID

            WHERE {where_clause}
        """

        offset = (page - 1) * page_size

        # ==================================
        # 3. GET CUSTOMER INFORMATION
        # ==================================

        customer_sql = f"""
            SELECT
                c.CustomerID,
                c.CustomerCode,

                c.CustomerName AS LegalEntity,

                c.FacilityName,
                c.CustomerGOSID,

                g.GroupRegionID,
                g.CustomerGroup,

                r.RegionID,
                r.RegionName,

                c.Country,
                c.City,
                c.Province,
                c.Location,

                c.CustomerType,
                c.CustomerSubType,
                c.PurchasePreference,

                c.CapacityProduction,
                c.ActualProduction,

                c.IsActive

            FROM dbo.DimCustomer c

            JOIN dbo.DimCustomerGroupRegion g
                ON c.GroupRegionID =
                   g.GroupRegionID

            JOIN dbo.DimRegion r
                ON g.RegionID = r.RegionID

            WHERE {where_clause}

            ORDER BY
                g.CustomerGroup,
                r.RegionName,
                c.CustomerName,
                c.CustomerID

            OFFSET ? ROWS
            FETCH NEXT ? ROWS ONLY
        """

        cursor.execute(
            "SET NOCOUNT ON;" + count_sql + ";" + customer_sql,
            *params,
            *params,
            offset,
            page_size
        )

        total_records = int(cursor.fetchone()[0])
        cursor.nextset()

        columns = [
            column[0]
            for column in cursor.description
        ]

        customers = [
            dict(zip(columns, row))
            for row in cursor.fetchall()
        ]

        result = {
            "as_of_month":
                as_of_month.isoformat(),

            "page": page,

            "page_size": page_size,

            "total_records": total_records,

            "total_pages": (
                total_records + page_size - 1
            ) // page_size,

            "records": customers
        }

        if not customers:
            return result

        # ==================================
        # 4. PREPARE CUSTOMER MAPPING
        # ==================================

        customer_ids = [
            customer["CustomerID"]
            for customer in customers
        ]

        customer_map = {}

        for customer in customers:

            customer["Demand"] = {
                "CORN": None,
                "SBM": None,
                "FW": None,
                "CGM": None
            }

            customer["DemandPolicy"] = {}

            customer["Traders"] = []

            customer_map[
                customer["CustomerID"]
            ] = customer

        placeholders = ",".join(
            ["?"] * len(customer_ids)
        )

        # ==================================
        # 5. GET EFFECTIVE DEMAND POLICY
        # ==================================

        demand_sql = f"""
            SELECT
                c.CustomerID,

                co.CommodityID,
                co.CommodityCode,

                p.PolicyID,
                p.EffectiveFrom,
                p.MonthlyDemandMT,

                CONVERT(
                    VARCHAR(18),
                    p.RowVersion,
                    1
                ) AS PolicyRowVersion

            FROM dbo.DimCustomer c

            CROSS JOIN dbo.DimCommodity co

            OUTER APPLY (

                SELECT TOP 1

                    PolicyID,
                    EffectiveFrom,
                    MonthlyDemandMT,
                    RowVersion

                FROM dbo.MasterDemandPolicy p

                WHERE p.CustomerID =
                      c.CustomerID

                  AND p.CommodityID =
                      co.CommodityID

                  AND p.EffectiveFrom <= ?

                ORDER BY
                    p.EffectiveFrom DESC

            ) p

            WHERE c.CustomerID IN (
                {placeholders}
            )

              AND co.IsActive = 1
        """

        cursor.execute(
            demand_sql,
            as_of_month,
            *customer_ids
        )

        for row in cursor.fetchall():

            customer = customer_map[
                row.CustomerID
            ]

            code = row.CommodityCode.strip()

            customer["Demand"][code] = (
                row.MonthlyDemandMT
            )

            customer["DemandPolicy"][code] = {

                "policy_id":
                    row.PolicyID,

                "commodity_id":
                    row.CommodityID,

                "effective_from": (
                    row.EffectiveFrom.isoformat()
                    if row.EffectiveFrom
                    else None
                ),

                "monthly_demand_mt":
                    row.MonthlyDemandMT,

                "row_version":
                    row.PolicyRowVersion
            }

        # ==================================
        # 6. GET TRADER ASSIGNMENTS
        # ==================================

        group_ids = sorted({
            customer["GroupRegionID"]
            for customer in customers
        })

        group_placeholders = ",".join(
            ["?"] * len(group_ids)
        )

        trader_sql = f"""
            SELECT
                a.GroupRegionID,

                t.TraderID,
                t.TraderName,
                t.Email,

                co.CommodityCode

            FROM dbo.TraderAssignment a

            JOIN dbo.DimTrader t
                ON a.TraderID = t.TraderID

            JOIN dbo.DimCommodity co
                ON a.CommodityID =
                   co.CommodityID

            WHERE a.GroupRegionID IN (
                {group_placeholders}
            )

              AND a.IsActive = 1
              AND t.IsActive = 1
              AND co.IsActive = 1

            ORDER BY
                a.GroupRegionID,
                t.TraderID,
                co.CommodityCode
        """

        cursor.execute(
            trader_sql,
            *group_ids
        )

        trader_map = {}

        for row in cursor.fetchall():

            group_traders = (
                trader_map.setdefault(
                    row.GroupRegionID,
                    {}
                )
            )

            trader = group_traders.setdefault(
                row.TraderID,
                {
                    "trader_id":
                        row.TraderID,

                    "trader_name":
                        row.TraderName,

                    "email":
                        row.Email,

                    "commodities": []
                }
            )

            trader["commodities"].append(
                row.CommodityCode.strip()
            )

        # ==================================
        # 7. COMBINE ALL INFORMATION
        # ==================================

        for customer in customers:

            group_traders = trader_map.get(
                customer["GroupRegionID"],
                {}
            )

            customer["Traders"] = list(
                group_traders.values()
            )

        # ==================================
        # 8. RETURN RESPONSE
        # ==================================

        return result

    finally:

        conn.close()
