
from datetime import date
from typing import Literal
import logging

from fastapi import APIRouter, Depends, Query, HTTPException

from backend.database import get_connection
from backend.dependencies import require_roles, has_permission
from backend.schemas import CoverageUpdate, CoverageBatchUpdate
from backend.services.coverage_service import save_coverage_batch
from backend.routers.master_data import (
    get_month_window
)


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/coverage",
    tags=["Coverage"]
)


# =====================================
# GET COVERAGE DATA
# =====================================

@router.get("")
def get_coverage(

    scope: Literal["entry", "dashboard"] = Query(default="entry"),

    commodity_id: int | None = None,

    commodity_code: str | None = Query(default=None, max_length=10),

    region_id: int | None = None,

    group_region_id: int | None = None,

    search: str | None = Query(
        default=None,
        max_length=200
    ),

    user: dict = Depends(
        require_roles("ADMIN", "TRADER")
    )

):

    # A delegated reporting permission is read-only. Entry scope always remains assigned-only.
    if scope == "dashboard" and not has_permission(user, "can_view_dashboard"):
        raise HTTPException(status_code=403, detail="Dashboard permission denied")

    months = get_month_window()

    start_month = date.fromisoformat(
        months[0]["month_date"]
    )

    end_month = date.fromisoformat(
        months[-1]["month_date"]
    )

    sql = """
        SELECT
            v.GroupRegionID,
            v.CustomerGroup,
            r.RegionID,
            v.RegionName,
            v.CommodityID,
            c.CommodityCode,
            v.CommodityName,
            v.DeliveryMonth,
            v.TotalDemand,
            v.CoveredMT,
            v.OpenDemand,

            CASE
                WHEN v.TotalDemand = 0 THEN NULL
                ELSE 100.0 * v.OpenDemand
                     / NULLIF(v.TotalDemand, 0)
            END AS OpenDemandPct,

            CONVERT(
                VARCHAR(16),
                f.RowVersion,
                2
            ) AS RowVersion

        FROM dbo.vw_CoverageEntry v

        JOIN dbo.DimCustomerGroupRegion g
            ON v.GroupRegionID = g.GroupRegionID

        JOIN dbo.DimRegion r
            ON g.RegionID = r.RegionID

        JOIN dbo.DimCommodity c
            ON v.CommodityID = c.CommodityID

        LEFT JOIN dbo.FactCoverage f
            ON v.GroupRegionID = f.GroupRegionID
            AND v.CommodityID = f.CommodityID
            AND v.DeliveryMonth = f.DeliveryMonth

        WHERE v.DeliveryMonth >= ?
          AND v.DeliveryMonth <= ?
          AND g.IsActive = 1
          AND r.IsActive = 1
          AND c.IsActive = 1
    """

    params = [
        start_month,
        end_month
    ]

    # Commodity filter

    if commodity_id is not None:

        sql += " AND v.CommodityID = ?"
        params.append(commodity_id)

    if commodity_code is not None:
        sql += " AND c.CommodityCode = ?"
        params.append(commodity_code.upper())

    # Region filter

    if region_id is not None:

        sql += " AND r.RegionID = ?"
        params.append(region_id)

    # Customer filter

    if group_region_id is not None:

        sql += " AND v.GroupRegionID = ?"
        params.append(group_region_id)

    # Search customer

    if search:

        sql += """
            AND CHARINDEX(?, v.CustomerGroup) > 0
        """

        params.append(search.strip())

    # Trader permission

    if user["role"] == "TRADER" and scope == "entry":

        sql += """
            AND EXISTS (
                SELECT 1
                FROM dbo.TraderAssignment a
                WHERE a.GroupRegionID = v.GroupRegionID
                  AND a.CommodityID = v.CommodityID
                  AND a.TraderID = ?
                  AND a.IsActive = 1
            )
        """

        params.append(user["trader_id"])

    sql += """
        ORDER BY
            v.CustomerGroup,
            v.RegionName,
            v.CommodityID,
            v.DeliveryMonth
    """

    assignment_sql = """
        SELECT a.GroupRegionID, a.CommodityID, t.TraderName, t.Email
        FROM dbo.TraderAssignment a
        JOIN dbo.DimTrader t ON a.TraderID=t.TraderID
        JOIN dbo.DimCommodity c ON a.CommodityID=c.CommodityID
        WHERE a.IsActive=1 AND t.IsActive=1 AND c.IsActive=1
    """
    assignment_params = []
    if commodity_id is not None:
        assignment_sql += " AND a.CommodityID=?"
        assignment_params.append(commodity_id)
    if commodity_code is not None:
        assignment_sql += " AND c.CommodityCode=?"
        assignment_params.append(commodity_code.upper())
    if user["role"] == "TRADER" and scope == "entry":
        assignment_sql += " AND a.TraderID=?"
        assignment_params.append(user["trader_id"])
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(sql + ";\n" + assignment_sql, *params, *assignment_params)
        cols = [col[0] for col in cursor.description]
        rows = [dict(zip(cols, r)) for r in cursor.fetchall()]
        if scope == "dashboard":
            for record in rows:
                record.pop("RowVersion", None)
        lookup = {}
        valid_keys = {(r["GroupRegionID"], r["CommodityID"]) for r in rows}
        if cursor.nextset():
            for r in cursor.fetchall():
                key = (r.GroupRegionID, r.CommodityID)
                if key in valid_keys:
                    lookup.setdefault(key, set()).add(r.Email or r.TraderName)
        assignments = [{"GroupRegionID": g, "CommodityID": c, "Traders": sorted(t for t in ts if t)}
                       for (g, c), ts in lookup.items()]
    finally:
        conn.close()

    return {
        "current_month": months[0]["month_date"],
        "months": months,
        "total_records": len(rows),
        "records": rows,
        "assignments": assignments
    }



# Dates only; keep the dropdown small and never load all historical quantities.
@router.get("/weekly-snapshots")
def list_weekly_snapshots(user: dict = Depends(require_roles("ADMIN", "TRADER"))):
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT WeekStartDate, ScheduledAtLocal,
                   DATEADD(HOUR,7,CapturedAtUTC) AS CapturedAtVietnam,
                   WindowStart, WindowEnd
            FROM dbo.DimWeeklySnapshot
            WHERE [RowCount] > 0
            ORDER BY WeekStartDate DESC
        """)
        cols = [col[0] for col in cursor.description]
        return {"snapshots": [dict(zip(cols, r)) for r in cursor.fetchall()]}
    finally:
        conn.close()


# Full saved window, not the CURRENT 13 months. No RowVersion or editable data.
@router.get("/weekly-snapshot")
def get_weekly_snapshot(
    week_start: date = Query(...),
    commodity_code: str = Query(..., min_length=1, max_length=10),
    user: dict = Depends(require_roles("ADMIN", "TRADER")),
):
    if week_start.weekday() != 0:
        raise HTTPException(status_code=422, detail="week_start must be a Monday")
    code = commodity_code.strip().upper()
    sql = """
        SELECT SnapshotID, WeekStartDate, ScheduledAtLocal,
               DATEADD(HOUR,7,CapturedAtUTC) AS CapturedAtVietnam,
               WindowStart, WindowEnd
        FROM dbo.DimWeeklySnapshot
        WHERE WeekStartDate=? AND [RowCount]>0;

        SELECT f.GroupRegionID, g.CustomerGroup, r.RegionName,
               f.CommodityID, c.CommodityCode, c.CommodityName,
               f.DeliveryMonth, f.DemandMT AS TotalDemand, f.CoveredMT
        FROM dbo.DimWeeklySnapshot h
        JOIN dbo.FactCoverageSnapshot f ON f.SnapshotID=h.SnapshotID
        JOIN dbo.DimCustomerGroupRegion g ON g.GroupRegionID=f.GroupRegionID
        JOIN dbo.DimRegion r ON r.RegionID=g.RegionID
        JOIN dbo.DimCommodity c ON c.CommodityID=f.CommodityID
        WHERE h.WeekStartDate=? AND h.[RowCount]>0 AND c.CommodityCode=?
    """
    params = [week_start, week_start, code]
    if user["role"] == "TRADER":
        sql += """
          AND g.IsActive=1 AND r.IsActive=1 AND c.IsActive=1
          AND EXISTS (
              SELECT 1 FROM dbo.TraderAssignment a
              JOIN dbo.DimTrader t ON t.TraderID=a.TraderID
              WHERE a.TraderID=? AND a.IsActive=1 AND t.IsActive=1
                AND a.GroupRegionID=f.GroupRegionID
                AND a.CommodityID=f.CommodityID
          )
        """
        params.append(user["trader_id"])
    sql += " ORDER BY g.CustomerGroup,r.RegionName,f.DeliveryMonth;"
    assignment_sql = """
        SELECT a.GroupRegionID,a.CommodityID,t.TraderName,t.Email
        FROM dbo.TraderAssignment a
        JOIN dbo.DimTrader t ON a.TraderID=t.TraderID
        JOIN dbo.DimCommodity c ON c.CommodityID=a.CommodityID
        WHERE a.IsActive=1 AND t.IsActive=1 AND c.CommodityCode=?
    """
    params.append(code)
    if user["role"] == "TRADER":
        assignment_sql += " AND a.TraderID=?"
        params.append(user["trader_id"])

    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(sql + "\n" + assignment_sql, *params)
        cols = [col[0] for col in cursor.description]
        row = cursor.fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Snapshot not found for the selected week")
        snapshot = dict(zip(cols, row))
        if not cursor.nextset():
            raise RuntimeError("Snapshot query returned no data result set")
        cols = [col[0] for col in cursor.description]
        records = [dict(zip(cols,r)) for r in cursor.fetchall()]
        lookup = {}
        keys = {(r["GroupRegionID"],r["CommodityID"]) for r in records}
        if cursor.nextset():
            for r in cursor.fetchall():
                k = (r.GroupRegionID,r.CommodityID)
                if k in keys:
                    lookup.setdefault(k,set()).add(r.Email or r.TraderName)
        assignments = [{"GroupRegionID":g,"CommodityID":c,
                        "Traders":sorted(t for t in ts if t)}
                       for (g,c),ts in lookup.items()]
        return {"week_start":week_start,"snapshot":snapshot,
                "records":records,"assignments":assignments}
    finally:
        conn.close()


@router.put("")
def update_coverage(payload: CoverageUpdate, user: dict = Depends(require_roles("ADMIN", "TRADER"))):
    record = save_coverage_batch([payload], user)[0]
    action = record.pop("Action")
    return {"status": "success", "action": action, "record": record}


@router.put("/batch")
def update_coverage_batch(payload: CoverageBatchUpdate, user: dict = Depends(require_roles("ADMIN", "TRADER"))):
    records = save_coverage_batch(payload.items, user)
    return {"status": "success", "total_records": len(records), "records": records}
