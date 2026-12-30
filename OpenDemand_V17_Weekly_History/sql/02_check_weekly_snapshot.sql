USE ADM_OpenDemand;
GO
SELECT SERVERPROPERTY('Edition') AS Edition, SERVERPROPERTY('ProductVersion') AS ProductVersion;
GO
SELECT h.SnapshotID,h.WeekStartDate,h.ScheduledAtLocal,
       DATEADD(HOUR,7,h.CapturedAtUTC) AS CapturedAtVietnam,
       h.WindowStart,h.WindowEnd,h.RowCount,
       COUNT_BIG(f.SnapshotID) AS ActualRows
FROM dbo.DimWeeklySnapshot h
LEFT JOIN dbo.FactCoverageSnapshot f ON f.SnapshotID=h.SnapshotID
GROUP BY h.SnapshotID,h.WeekStartDate,h.ScheduledAtLocal,h.CapturedAtUTC,
         h.WindowStart,h.WindowEnd,h.RowCount
ORDER BY h.WeekStartDate DESC;
GO
EXEC sp_spaceused 'dbo.FactCoverageSnapshot';
EXEC sp_spaceused 'dbo.DimWeeklySnapshot';
EXEC sp_spaceused;
GO
