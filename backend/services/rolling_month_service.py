
from backend.database import get_connection

from backend.services.demand_service import (
    get_current_month,
    add_months
)


def ensure_rolling_months():

    current_month = get_current_month()

    planning_end = add_months(
        current_month,
        12
    )

    conn = get_connection()

    try:

        conn.autocommit = False

        cursor = conn.cursor()

        cursor.execute("SET XACT_ABORT ON;")
        cursor.execute("SET LOCK_TIMEOUT 10000;")

        # =================================
        # 1. CHECK DIM MONTH
        # =================================

        cursor.execute(
            """
            SELECT COUNT(*)
            FROM dbo.DimMonth
            WHERE MonthDate BETWEEN ? AND ?
            """,
            current_month,
            planning_end
        )

        month_count = cursor.fetchone()[0]

        if month_count != 13:

            raise ValueError(
                "DimMonth does not contain "
                "all 13 planning months"
            )

        # =================================
        # 2. INSERT MISSING DEMAND
        # =================================

        cursor.execute(
            """
            INSERT INTO dbo.MasterDemand
            (
                CustomerID,
                CommodityID,
                DeliveryMonth,
                DemandMT,
                UpdatedBy,
                UpdatedAt
            )

            SELECT
                c.CustomerID,
                co.CommodityID,
                m.MonthDate,
                p.MonthlyDemandMT,
                p.UpdatedBy,
                SYSUTCDATETIME()

            FROM dbo.DimCustomer c
                WITH (HOLDLOCK)

            INNER JOIN dbo.DimCustomerGroupRegion g
                ON c.GroupRegionID = g.GroupRegionID

            INNER JOIN dbo.DimRegion r
                ON g.RegionID = r.RegionID

            CROSS JOIN dbo.DimCommodity co

            CROSS JOIN dbo.DimMonth m

            CROSS APPLY
            (
                SELECT TOP 1
                    dp.MonthlyDemandMT,
                    dp.UpdatedBy

                FROM dbo.MasterDemandPolicy dp
                    WITH (HOLDLOCK)

                WHERE dp.CustomerID = c.CustomerID

                  AND dp.CommodityID = co.CommodityID

                  AND dp.EffectiveFrom <= m.MonthDate

                ORDER BY
                    dp.EffectiveFrom DESC

            ) p

            WHERE c.IsActive = 1

              AND g.IsActive = 1

              AND r.IsActive = 1

              AND co.IsActive = 1

              AND m.MonthDate BETWEEN ? AND ?

              AND NOT EXISTS
              (
                  SELECT 1

                  FROM dbo.MasterDemand d
                      WITH (UPDLOCK, HOLDLOCK)

                  WHERE d.CustomerID = c.CustomerID

                    AND d.CommodityID = co.CommodityID

                    AND d.DeliveryMonth = m.MonthDate
              )
            """,
            current_month,
            planning_end
        )

        inserted_records = cursor.rowcount

        # =================================
        # 3. COMMIT
        # =================================

        conn.commit()

        return {
            "status": "SUCCESS",
            "current_month": current_month.isoformat(),
            "planning_end": planning_end.isoformat(),
            "planning_months": 13,
            "inserted_records": inserted_records
        }

    except Exception:

        conn.rollback()

        raise

    finally:

        conn.close()
