USE ADM_OpenDemand;
GO

-- ==========================================
-- 1. CREATE SNAPSHOT HEADER
-- ==========================================

IF OBJECT_ID('dbo.DimWeeklySnapshot', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.DimWeeklySnapshot (
        SnapshotID INT IDENTITY(1,1) NOT NULL
            CONSTRAINT PK_DimWeeklySnapshot PRIMARY KEY,

        WeekStartDate DATE NOT NULL
            CONSTRAINT UQ_DimWeeklySnapshot_Week UNIQUE,

        ScheduledAtLocal DATETIME2(0) NOT NULL,

        CapturedAtUTC DATETIME2(3) NOT NULL,

        WindowStart DATE NOT NULL,

        WindowEnd DATE NOT NULL,

        [RowCount] INT NOT NULL
    );
END;
GO

-- ==========================================
-- 2. CREATE FACT COVERAGE SNAPSHOT
-- ==========================================

IF OBJECT_ID('dbo.FactCoverageSnapshot', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.FactCoverageSnapshot (

        SnapshotID INT NOT NULL,

        CommodityID INT NOT NULL,

        GroupRegionID INT NOT NULL,

        DeliveryMonth DATE NOT NULL,

        DemandMT DECIMAL(18,3) NULL,

        CoveredMT DECIMAL(18,3) NOT NULL,

        CONSTRAINT PK_FactCoverageSnapshot
            PRIMARY KEY CLUSTERED (
                SnapshotID,
                CommodityID,
                GroupRegionID,
                DeliveryMonth
            ),

        CONSTRAINT FK_FactCoverageSnapshot_Header
            FOREIGN KEY (SnapshotID)
            REFERENCES dbo.DimWeeklySnapshot(SnapshotID)
    );
END;
GO

-- ==========================================
-- 3. CREATE STORED PROCEDURE
-- ==========================================

CREATE OR ALTER PROCEDURE dbo.usp_CaptureWeeklySnapshot
    @PreviewOnly BIT = 1
AS
BEGIN

    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    SET LOCK_TIMEOUT 30000;

    -- ======================================
    -- CALCULATE VIETNAM TIME
    -- ======================================

    DECLARE @NowUTC DATETIME2(3) =
        SYSUTCDATETIME();

    DECLARE @LocalDate DATE =
        CONVERT(DATE, DATEADD(HOUR, 7, @NowUTC));

    DECLARE @WeekStart DATE =
        DATEADD(
            DAY,
            -(DATEDIFF(
                DAY,
                CONVERT(DATE, '19000101', 112),
                @LocalDate
            ) % 7),
            @LocalDate
        );

    DECLARE @ScheduledLocal DATETIME2(0) =
        DATEADD(
            HOUR,
            17,
            CAST(
                DATEADD(DAY, 4, @WeekStart)
                AS DATETIME2(0)
            )
        );

    DECLARE @ScheduledUTC DATETIME2(0) =
        DATEADD(HOUR, -7, @ScheduledLocal);

    DECLARE @WindowStart DATE =
        DATEFROMPARTS(
            YEAR(@LocalDate),
            MONTH(@LocalDate),
            1
        );

    DECLARE @WindowEnd DATE =
        DATEADD(MONTH, 12, @WindowStart);

    DECLARE @CaptureAllowed BIT =
        CASE
            WHEN @NowUTC >= @ScheduledUTC
             AND @NowUTC < DATEADD(HOUR, 1, @ScheduledUTC)
            THEN 1
            ELSE 0
        END;

    -- ======================================
    -- PREVIEW MODE
    -- ======================================

    IF @PreviewOnly = 1
    BEGIN

        SELECT
            'PREVIEW' AS Status,

            @WeekStart AS WeekStartDate,

            @ScheduledLocal AS ScheduledAtLocal,

            @NowUTC AS ServerNowUTC,

            @WindowStart AS WindowStart,

            @WindowEnd AS WindowEnd,

            @CaptureAllowed AS CaptureAllowed,

            (
                SELECT COUNT_BIG(*)
                FROM dbo.DimWeeklySnapshot
                WHERE WeekStartDate = @WeekStart
            ) AS AlreadyCaptured,

            COUNT_BIG(*) AS ExpectedRows,

            COUNT(DISTINCT v.DeliveryMonth)
                AS AvailableMonths,

            COUNT_BIG(
                CASE
                    WHEN v.TotalDemand IS NULL
                    THEN 1
                END
            ) AS MissingDemandRows

        FROM dbo.vw_CoverageEntry v

        JOIN dbo.DimCustomerGroupRegion g
            ON g.GroupRegionID = v.GroupRegionID

        JOIN dbo.DimRegion r
            ON r.RegionID = g.RegionID

        JOIN dbo.DimCommodity c
            ON c.CommodityID = v.CommodityID

        WHERE v.DeliveryMonth
            BETWEEN @WindowStart AND @WindowEnd

            AND g.IsActive = 1
            AND r.IsActive = 1
            AND c.IsActive = 1;

        RETURN;

    END;

    -- ======================================
    -- PREVENT DUPLICATE WEEKLY SNAPSHOT
    -- ======================================

    IF EXISTS (
        SELECT 1
        FROM dbo.DimWeeklySnapshot
        WHERE WeekStartDate = @WeekStart
    )
    BEGIN

        SELECT
            'ALREADY_CAPTURED' AS Status,
            SnapshotID,
            WeekStartDate,
            ScheduledAtLocal,
            CapturedAtUTC,
            WindowStart,
            WindowEnd,
            [RowCount]

        FROM dbo.DimWeeklySnapshot

        WHERE WeekStartDate = @WeekStart;

        RETURN;

    END;

    -- ======================================
    -- CHECK SCHEDULE
    -- ======================================

    IF @CaptureAllowed = 0
    BEGIN

        SELECT
            'SKIPPED_OUTSIDE_WINDOW' AS Status,
            @WeekStart AS WeekStartDate,
            @ScheduledLocal AS ScheduledAtLocal,
            @NowUTC AS ServerNowUTC;

        RETURN;

    END;

    -- ======================================
    -- CAPTURE SNAPSHOT
    -- ======================================

    BEGIN TRY

        SET TRANSACTION ISOLATION LEVEL SERIALIZABLE;

        BEGIN TRANSACTION;

        DECLARE @LockResult INT;

        EXEC @LockResult = sys.sp_getapplock

            @Resource = 'ADM_OpenDemand.WeeklyCoverageSnapshot',

            @LockMode = 'Exclusive',

            @LockOwner = 'Transaction',

            @LockTimeout = 30000;

        IF @LockResult < 0
            THROW 50001,
                'Unable to obtain snapshot lock',
                1;

        -- Check duplicate again after locking

        IF EXISTS (
            SELECT 1
            FROM dbo.DimWeeklySnapshot
            WHERE WeekStartDate = @WeekStart
        )
        BEGIN

            COMMIT TRANSACTION;

            SELECT
                'ALREADY_CAPTURED' AS Status,
                SnapshotID,
                WeekStartDate,
                ScheduledAtLocal,
                CapturedAtUTC,
                WindowStart,
                WindowEnd,
                [RowCount]

            FROM dbo.DimWeeklySnapshot

            WHERE WeekStartDate = @WeekStart;

            RETURN;

        END;

        -- Check actual capture time

        SET @NowUTC = SYSUTCDATETIME();

        IF @NowUTC < @ScheduledUTC
            OR @NowUTC >= DATEADD(HOUR, 1, @ScheduledUTC)
        BEGIN

            ROLLBACK TRANSACTION;

            SELECT
                'SKIPPED_OUTSIDE_WINDOW' AS Status,
                @WeekStart AS WeekStartDate,
                @ScheduledLocal AS ScheduledAtLocal,
                @NowUTC AS ServerNowUTC;

            RETURN;

        END;

        -- ==================================
        -- INSERT SNAPSHOT HEADER
        -- ==================================

        INSERT INTO dbo.DimWeeklySnapshot (
            WeekStartDate,
            ScheduledAtLocal,
            CapturedAtUTC,
            WindowStart,
            WindowEnd,
            [RowCount]
        )
        VALUES (
            @WeekStart,
            @ScheduledLocal,
            @NowUTC,
            @WindowStart,
            @WindowEnd,
            0
        );

        DECLARE @SnapshotID INT =
            CONVERT(INT, SCOPE_IDENTITY());

        -- ==================================
        -- INSERT SNAPSHOT DETAILS
        -- ==================================

        INSERT INTO dbo.FactCoverageSnapshot (
            SnapshotID,
            CommodityID,
            GroupRegionID,
            DeliveryMonth,
            DemandMT,
            CoveredMT
        )

        SELECT
            @SnapshotID,
            v.CommodityID,
            v.GroupRegionID,
            v.DeliveryMonth,
            v.TotalDemand,
            COALESCE(v.CoveredMT, 0)

        FROM dbo.vw_CoverageEntry v

        JOIN dbo.DimCustomerGroupRegion g
            ON g.GroupRegionID = v.GroupRegionID

        JOIN dbo.DimRegion r
            ON r.RegionID = g.RegionID

        JOIN dbo.DimCommodity c
            ON c.CommodityID = v.CommodityID

        WHERE v.DeliveryMonth
            BETWEEN @WindowStart AND @WindowEnd

            AND g.IsActive = 1
            AND r.IsActive = 1
            AND c.IsActive = 1;

        DECLARE @Rows INT = @@ROWCOUNT;

        -- Validate snapshot records

        IF @Rows = 0
            THROW 50002,
                'Snapshot is empty; check Coverage view and monthly data',
                1;

        IF (
            SELECT COUNT(DISTINCT DeliveryMonth)

            FROM dbo.FactCoverageSnapshot

            WHERE SnapshotID = @SnapshotID
        ) <> 13

            THROW 50003,
                'Expected 13 delivery months; run monthly rollover first',
                1;

        -- Update total snapshot records

        UPDATE dbo.DimWeeklySnapshot

        SET [RowCount] = @Rows

        WHERE SnapshotID = @SnapshotID;

        COMMIT TRANSACTION;

        -- Return result

        SELECT
            'CAPTURED' AS Status,
            SnapshotID,
            WeekStartDate,
            ScheduledAtLocal,
            CapturedAtUTC,
            WindowStart,
            WindowEnd,
            [RowCount]

        FROM dbo.DimWeeklySnapshot

        WHERE SnapshotID = @SnapshotID;

    END TRY

    BEGIN CATCH

        IF @@TRANCOUNT > 0

            ROLLBACK TRANSACTION;

        THROW;

    END CATCH;

END;
GO

-- ==========================================
-- 4. CREATE VIEW FOR POWER BI
-- ==========================================

CREATE OR ALTER VIEW dbo.vw_WeeklyCoverageSnapshot
AS

SELECT
    h.SnapshotID,
    h.WeekStartDate,
    h.ScheduledAtLocal,
    h.CapturedAtUTC,

    f.GroupRegionID,
    g.CustomerGroup,
    g.RegionID,
    r.RegionName,

    f.CommodityID,
    c.CommodityCode,
    c.CommodityName,

    f.DeliveryMonth,
    f.DemandMT,
    f.CoveredMT,

    f.DemandMT - f.CoveredMT AS OpenDemandMT

FROM dbo.DimWeeklySnapshot h

JOIN dbo.FactCoverageSnapshot f
    ON f.SnapshotID = h.SnapshotID

LEFT JOIN dbo.DimCustomerGroupRegion g
    ON g.GroupRegionID = f.GroupRegionID

LEFT JOIN dbo.DimRegion r
    ON r.RegionID = g.RegionID

LEFT JOIN dbo.DimCommodity c
    ON c.CommodityID = f.CommodityID;

GO

-- ==========================================
-- 5. TEST PREVIEW
-- ==========================================

EXEC dbo.usp_CaptureWeeklySnapshot
    @PreviewOnly = 1;

GO