
from datetime import date, datetime
from decimal import Decimal


# ==========================================
# CONVERT VALUE FOR AUDIT LOG
# ==========================================

def serialize_audit_value(value):

    if value is None:
        return None

    if isinstance(value, Decimal):
        return format(value, "f")

    if isinstance(value, (date, datetime)):
        return value.isoformat()

    if isinstance(value, bool):
        return "1" if value else "0"

    return str(value)


# ==========================================
# WRITE AUDIT LOG
# ==========================================

def write_audit_logs(
    cursor,
    batch_ref: str,
    table_name: str,
    record_id: int,
    action_type: str,
    changes: list,
    changed_by: int,
    effective_from=None
):

    if not changes:
        return 0

    rows = []

    for change in changes:

        rows.append(
            (
                batch_ref,
                table_name,
                record_id,
                action_type,
                change["column_name"],
                serialize_audit_value(
                    change["old_value"]
                ),
                serialize_audit_value(
                    change["new_value"]
                ),
                effective_from,
                changed_by
            )
        )

    return insert_audit_rows(cursor, rows)


def insert_audit_rows(cursor, rows):
    """Insert pre-serialized audit entries in bounded multi-row statements."""
    if not rows:
        return 0
    sql = """
        INSERT INTO dbo.MasterDataAuditLog
        (
            BatchRef,
            TableName,
            RecordID,
            ActionType,
            ColumnName,
            OldValue,
            NewValue,
            EffectiveFrom,
            ChangedBy,
            ChangedAt
        )
        VALUES
        (
            ?, ?, ?, ?, ?, ?, ?, ?, ?,
            SYSUTCDATETIME()
        )
    """

    # SQL Server supports at most 2100 parameters per statement.
    # 100 rows x 9 parameters stays well below that limit.
    prefix = sql.split("VALUES", 1)[0] + "VALUES "
    for offset in range(0, len(rows), 100):
        batch = rows[offset:offset + 100]
        values = ",".join("(?,?,?,?,?,?,?,?,?,SYSUTCDATETIME())" for _ in batch)
        cursor.execute(prefix + values, *(value for row in batch for value in row))

    return len(rows)
