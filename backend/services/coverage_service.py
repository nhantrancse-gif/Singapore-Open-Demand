"""Set-based coverage writes. One bounded batch, one transaction, no partial commits."""
import logging
from datetime import date
from fastapi import HTTPException

from backend.database import get_connection
from backend.routers.master_data import get_month_window

logger = logging.getLogger(__name__)

# SQL uses the same key, active flags, permission checks and row-version
# rules as the original single-cell endpoint.
SQL = """
SET NOCOUNT ON;
SET XACT_ABORT ON;
SET LOCK_TIMEOUT 5000;
DECLARE @UserID int = ?, @Role nvarchar(20) = ?, @TraderID int = ?;
DECLARE @Input TABLE (
    GroupRegionID int NOT NULL, CommodityID int NOT NULL,
    DeliveryMonth date NOT NULL, CoveredMT decimal(18,3) NOT NULL,
    ExpectedVersion binary(8) NULL,
    PRIMARY KEY(GroupRegionID, CommodityID, DeliveryMonth)
);
INSERT @Input VALUES {values};

IF NOT EXISTS (
    SELECT 1 FROM dbo.Users WITH (HOLDLOCK)
    WHERE UserID=@UserID AND IsActive=1
    AND UPPER(LTRIM(RTRIM(Role)))=@Role
    AND (TraderID=@TraderID OR (TraderID IS NULL AND @TraderID IS NULL))
)
BEGIN SELECT 403 AS ErrorCode, 'User permission changed' AS ErrorMessage; RETURN; END;

IF EXISTS (
    SELECT 1 FROM @Input i
    WHERE NOT EXISTS (
        SELECT 1 FROM dbo.DimCustomerGroupRegion g WITH (HOLDLOCK)
        JOIN dbo.DimRegion r WITH (HOLDLOCK) ON r.RegionID=g.RegionID
        CROSS JOIN dbo.DimCommodity c WITH (HOLDLOCK)
        WHERE g.GroupRegionID=i.GroupRegionID AND c.CommodityID=i.CommodityID
        AND g.IsActive=1 AND r.IsActive=1 AND c.IsActive=1
    )
)
BEGIN SELECT 404 AS ErrorCode, 'Customer or commodity not found' AS ErrorMessage; RETURN; END;

IF @Role='TRADER' AND EXISTS (
    SELECT 1 FROM @Input i
    WHERE NOT EXISTS (
        SELECT 1 FROM dbo.TraderAssignment a WITH (HOLDLOCK)
        JOIN dbo.DimTrader t WITH (HOLDLOCK) ON t.TraderID=a.TraderID
        WHERE a.TraderID=@TraderID AND a.GroupRegionID=i.GroupRegionID
        AND a.CommodityID=i.CommodityID AND a.IsActive=1 AND t.IsActive=1
    )
)
BEGIN SELECT 403 AS ErrorCode, 'Customer access denied' AS ErrorMessage; RETURN; END;

IF EXISTS (
    SELECT 1 FROM @Input i
    WHERE NOT EXISTS (
        SELECT 1 FROM dbo.MasterDemand d WITH (HOLDLOCK)
        JOIN dbo.DimCustomer c WITH (HOLDLOCK) ON c.CustomerID=d.CustomerID
        WHERE c.GroupRegionID=i.GroupRegionID AND c.IsActive=1
        AND d.CommodityID=i.CommodityID AND d.DeliveryMonth=i.DeliveryMonth
    )
)
BEGIN SELECT 400 AS ErrorCode, 'Master demand has not been initialized' AS ErrorMessage; RETURN; END;

DECLARE @Existing TABLE (
    GroupRegionID int NOT NULL, CommodityID int NOT NULL, DeliveryMonth date NOT NULL,
    CoverageID bigint NULL, CurrentVersion binary(8) NULL,
    PRIMARY KEY(GroupRegionID, CommodityID, DeliveryMonth)
);
INSERT @Existing
SELECT i.GroupRegionID,i.CommodityID,i.DeliveryMonth,f.CoverageID,f.RowVersion
FROM @Input i
LEFT JOIN dbo.FactCoverage f WITH (UPDLOCK,HOLDLOCK)
ON f.GroupRegionID=i.GroupRegionID AND f.CommodityID=i.CommodityID
AND f.DeliveryMonth=i.DeliveryMonth;

IF EXISTS (
    SELECT 1 FROM @Input i JOIN @Existing e
    ON e.GroupRegionID=i.GroupRegionID AND e.CommodityID=i.CommodityID
    AND e.DeliveryMonth=i.DeliveryMonth
    WHERE (e.CoverageID IS NULL AND i.ExpectedVersion IS NOT NULL)
    OR (e.CoverageID IS NOT NULL AND
        (i.ExpectedVersion IS NULL OR e.CurrentVersion<>i.ExpectedVersion))
)
BEGIN SELECT 409 AS ErrorCode, 'Coverage was changed by another user. Reload data.' AS ErrorMessage; RETURN; END;

UPDATE f SET CoveredMT=i.CoveredMT, UpdatedBy=@UserID, UpdatedAt=SYSUTCDATETIME()
FROM dbo.FactCoverage f JOIN @Input i
ON f.GroupRegionID=i.GroupRegionID AND f.CommodityID=i.CommodityID AND f.DeliveryMonth=i.DeliveryMonth;

INSERT dbo.FactCoverage (GroupRegionID,CommodityID,DeliveryMonth,CoveredMT,UpdatedBy,UpdatedAt)
SELECT i.GroupRegionID,i.CommodityID,i.DeliveryMonth,i.CoveredMT,@UserID,SYSUTCDATETIME()
FROM @Input i JOIN @Existing e
ON e.GroupRegionID=i.GroupRegionID AND e.CommodityID=i.CommodityID AND e.DeliveryMonth=i.DeliveryMonth
WHERE e.CoverageID IS NULL;

SELECT v.GroupRegionID,v.CommodityID,v.DeliveryMonth,v.TotalDemand,v.CoveredMT,v.OpenDemand,
       100.0*v.OpenDemand/NULLIF(v.TotalDemand,0) AS OpenDemandPct,
       CONVERT(varchar(16),f.RowVersion,2) AS RowVersion,
       CASE WHEN e.CoverageID IS NULL THEN 'inserted' ELSE 'updated' END AS Action
FROM @Existing e JOIN dbo.FactCoverage f
ON f.GroupRegionID=e.GroupRegionID AND f.CommodityID=e.CommodityID AND f.DeliveryMonth=e.DeliveryMonth
JOIN dbo.vw_CoverageEntry v
ON v.GroupRegionID=e.GroupRegionID AND v.CommodityID=e.CommodityID AND v.DeliveryMonth=e.DeliveryMonth;
"""


def save_coverage_batch(items, user):
    allowed = {date.fromisoformat(m["month_date"]) for m in get_month_window()}
    if user["role"] not in ("ADMIN", "TRADER"):
        raise HTTPException(403, "Permission denied")
    if not 1 <= len(items) <= 100:
        raise HTTPException(422, "Batch must contain 1–100 cells")
    keys = {(p.group_region_id, p.commodity_id, p.delivery_month) for p in items}
    if len(keys) != len(items):
        raise HTTPException(422, "Duplicate coverage cell")
    if any(p.delivery_month not in allowed for p in items):
        raise HTTPException(400, "Delivery month is outside the input window")
    params = [user["user_id"], user["role"], user["trader_id"]]
    for p in sorted(items, key=lambda p: (p.group_region_id, p.commodity_id, p.delivery_month)):
        params.extend([p.group_region_id, p.commodity_id, p.delivery_month, p.covered_mt,
                       p.row_version])
    # Convert the validated hex string explicitly on SQL Server, avoiding ODBC binary/NULL type ambiguity.
    values = ",".join("(?,?,?,?,CONVERT(binary(8),CONVERT(varchar(16),?),2))" for _ in items)
    conn = get_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(SQL.format(values=values), *params)
        while not cursor.description:
            if not cursor.nextset():
                raise RuntimeError("Missing coverage result")
        names = [col[0] for col in cursor.description]
        rows = [dict(zip(names, r)) for r in cursor.fetchall()]
        if names and names[0] == "ErrorCode":
            raise HTTPException(rows[0]["ErrorCode"], rows[0]["ErrorMessage"])
        if len(rows) != len(items):
            raise RuntimeError("Coverage result count mismatch")
        conn.commit()
        return rows
    except HTTPException:
        conn.rollback()
        raise
    except Exception as exc:
        conn.rollback()
        logger.exception("Coverage batch failed")
        if "(1205)" in str(exc) or "(1222)" in str(exc):
            raise HTTPException(503, "Database is busy. Please retry.") from exc
        raise HTTPException(500, "Unable to update coverage") from exc
    finally:
        conn.close()
