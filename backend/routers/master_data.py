
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query

from backend.database import get_connection
from backend.dependencies import require_roles


router = APIRouter(
    prefix="/api",
    tags=["Master Data"]
)


# =====================================
# HELPER: EXECUTE SELECT QUERY
# =====================================

def fetch_all(sql, params=()):

    conn = get_connection()

    try:
        cursor = conn.cursor()
        cursor.execute(sql, *params)

        columns = [
            col[0] for col in cursor.description
        ]

        return [
            dict(zip(columns, row))
            for row in cursor.fetchall()
        ]

    finally:
        conn.close()


# =====================================
# GET REGIONS
# =====================================

@router.get("/regions")
def get_regions(
    user: dict = Depends(
        require_roles("ADMIN", "TRADER")
    )
):

    sql = """
        SELECT DISTINCT
            r.RegionID,
            r.RegionName
        FROM dbo.DimRegion r
        WHERE r.IsActive = 1
    """

    params = []

    if user["role"] == "TRADER":

        sql += """
            AND EXISTS (
                SELECT 1
                FROM dbo.TraderAssignment a
                JOIN dbo.DimCustomerGroupRegion g
                    ON a.GroupRegionID = g.GroupRegionID
                JOIN dbo.DimCommodity c
                    ON a.CommodityID = c.CommodityID
                WHERE g.RegionID = r.RegionID
                  AND a.TraderID = ?
                  AND a.IsActive = 1
                  AND g.IsActive = 1
                  AND c.IsActive = 1
            )
        """

        params.append(user["trader_id"])

    sql += " ORDER BY r.RegionName"

    return fetch_all(sql, params)


# =====================================
# GET COMMODITIES
# =====================================

@router.get("/commodities")
def get_commodities(
    user: dict = Depends(
        require_roles("ADMIN", "TRADER")
    )
):

    return fetch_all("""
        SELECT
            CommodityID,
            CommodityCode,
            CommodityName
        FROM dbo.DimCommodity
        WHERE IsActive = 1
        ORDER BY CommodityID
    """)


# =====================================
# GET CUSTOMER GROUPS
# =====================================

@router.get("/customers")
def get_customers(

    region_id: int | None = None,

    commodity_id: int | None = None,

    search: str | None = Query(
        default=None,
        max_length=200
    ),

    user: dict = Depends(
        require_roles("ADMIN", "TRADER")
    )

):

    sql = """
        SELECT
            g.GroupRegionID,
            g.CustomerGroup,
            r.RegionID,
            r.RegionName
        FROM dbo.DimCustomerGroupRegion g
        JOIN dbo.DimRegion r
            ON g.RegionID = r.RegionID
        WHERE g.IsActive = 1
          AND r.IsActive = 1
    """

    params = []

    if region_id is not None:

        sql += " AND r.RegionID = ?"
        params.append(region_id)

    if search:

        sql += """
            AND CHARINDEX(?, g.CustomerGroup) > 0
        """

        params.append(search.strip())

    if user["role"] == "TRADER":

        sql += """
            AND EXISTS (
                SELECT 1
                FROM dbo.TraderAssignment a
                JOIN dbo.DimCommodity c
                    ON a.CommodityID = c.CommodityID
                WHERE a.GroupRegionID = g.GroupRegionID
                  AND a.TraderID = ?
                  AND a.IsActive = 1
                  AND c.IsActive = 1
        """

        params.append(user["trader_id"])

        if commodity_id is not None:

            sql += " AND a.CommodityID = ?"
            params.append(commodity_id)

        sql += ")"

    sql += """
        ORDER BY
            g.CustomerGroup,
            r.RegionName
    """

    return fetch_all(sql, params)


# =====================================
# CURRENT MONTH + NEXT 12 MONTHS
# =====================================

def get_month_window():

    today = datetime.now(
        ZoneInfo("Asia/Ho_Chi_Minh")
    ).date()

    months = []

    for offset in range(13):

        month_index = (
            today.year * 12
            + today.month - 1
            + offset
        )

        year, month_zero = divmod(
            month_index, 12
        )

        month = month_zero + 1

        month_date = today.replace(
            year=year,
            month=month,
            day=1
        )

        months.append({
            "month_date": month_date.isoformat(),
            "year": year,
            "month": month,
            "label": month_date.strftime("%b-%y"),
            "is_current": offset == 0
        })

    return months


@router.get("/months")
def get_months(
    user: dict = Depends(
        require_roles("ADMIN", "TRADER")
    )
):

    return get_month_window()
