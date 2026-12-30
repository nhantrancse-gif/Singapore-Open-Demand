
from datetime import date, datetime
from decimal import Decimal
from uuid import uuid4
from zoneinfo import ZoneInfo

from backend.database import get_connection

from backend.services.audit_service import (
    write_audit_logs
)


# ==========================================
# CUSTOM EXCEPTIONS
# ==========================================

class DemandNotFoundError(Exception):
    pass


class InvalidDemandError(Exception):
    pass


class DemandConflictError(Exception):
    pass


# ==========================================
# DATE HELPERS
# ==========================================

def get_current_month():

    return datetime.now(
        ZoneInfo("Asia/Ho_Chi_Minh")
    ).date().replace(day=1)


def add_months(value: date, months: int):

    month_index = (
        value.year * 12
        + value.month - 1
        + months
    )

    year, month = divmod(
        month_index,
        12
    )

    return date(year, month + 1, 1)


# ==========================================
# UPDATE DEMAND
# ==========================================

def update_demand(
    customer_id: int,
    commodity_id: int,
    effective_from: date,
    monthly_demand_mt: Decimal,
    updated_by: int
):

    # ======================================
    # 1. VALIDATE EFFECTIVE MONTH
    # ======================================

    current_month = get_current_month()

    horizon_end = add_months(
        current_month,
        12
    )

    horizon_exclusive = add_months(
        horizon_end,
        1
    )

    if effective_from.day != 1:

        raise InvalidDemandError(
            "Effective From must be "
            "the first day of a month"
        )

    if effective_from < current_month:

        raise InvalidDemandError(
            "Cannot update demand "
            "for a past month"
        )

    if effective_from > horizon_end:

        raise InvalidDemandError(
            "Effective From is outside "
            "the 13-month planning window"
        )

    if monthly_demand_mt < 0:

        raise InvalidDemandError(
            "Demand cannot be negative"
        )

    # ======================================
    # 2. OPEN CONNECTION
    # ======================================

    conn = get_connection()

    try:

        conn.autocommit = False

        cursor = conn.cursor()

        cursor.execute("""
            SET XACT_ABORT ON;
            SET LOCK_TIMEOUT 5000;
        """)

        # ==================================
        # 3. VALIDATE CUSTOMER
        # Lock customer during transaction
        # ==================================

        cursor.execute(
            """
            SET NOCOUNT ON;
            SELECT
            CustomerID,
            CustomerCode,
            CustomerName,
            IsActive

            FROM dbo.DimCustomer
            WITH (UPDLOCK, HOLDLOCK)

            WHERE CustomerID = ?;
            SELECT
            CommodityID,
            CommodityCode

            FROM dbo.DimCommodity
            WITH (HOLDLOCK)

            WHERE CommodityID = ?
            AND IsActive = 1;
            SELECT TOP 1
            PolicyID,
            EffectiveFrom,
            MonthlyDemandMT

            FROM dbo.MasterDemandPolicy
            WITH (UPDLOCK, HOLDLOCK)

            WHERE CustomerID = ?
            AND CommodityID = ?
            AND EffectiveFrom <= ?

            ORDER BY EffectiveFrom DESC;
            SELECT MIN(EffectiveFrom)

            FROM dbo.MasterDemandPolicy
            WITH (UPDLOCK, HOLDLOCK)

            WHERE CustomerID = ?
            AND CommodityID = ?
            AND EffectiveFrom > ?;
            """,
            customer_id, commodity_id, customer_id, commodity_id, effective_from, customer_id, commodity_id, effective_from
        )

        customer = cursor.fetchone()
        if customer is None:
            raise DemandNotFoundError("Customer not found")
        if not customer.IsActive:
            raise DemandConflictError("Customer is inactive")

        cursor.nextset()
        commodity = cursor.fetchone()
        if commodity is None:
            raise DemandNotFoundError("Active commodity not found")

        cursor.nextset()
        previous_policy = cursor.fetchone()
        old_demand = previous_policy.MonthlyDemandMT if previous_policy is not None else None
        exact_policy = previous_policy is not None and previous_policy.EffectiveFrom == effective_from
        cursor.nextset()
        next_policy_date = cursor.fetchone()[0]
        cursor.nextset()

        # Preserve any later scheduled policy

        end_exclusive = horizon_exclusive

        if next_policy_date is not None:

            end_exclusive = min(
                horizon_exclusive,
                next_policy_date
            )

        # ==================================
        # 8. CHECK MONTH DIMENSION
        # ==================================

        expected_months = (
            (end_exclusive.year
             - effective_from.year) * 12
            + end_exclusive.month
            - effective_from.month
        )

        cursor.execute(
            """
            SELECT COUNT(*)

            FROM dbo.DimMonth

            WHERE MonthDate >= ?
              AND MonthDate < ?
            """,
            effective_from,
            end_exclusive
        )

        available_months = cursor.fetchone()[0]

        if available_months != expected_months:

            raise DemandConflictError(
                "DimMonth is missing "
                "required planning months"
            )

        # ==================================
        # 9. NO POLICY CHANGE CHECK
        # ==================================

        policy_changed = (
            old_demand != monthly_demand_mt
        )

        policy_id = (
            previous_policy.PolicyID
            if previous_policy is not None
            else None
        )

        action_type = None

        # ==================================
        # 10. UPDATE OR INSERT POLICY
        # ==================================

        if policy_changed:

            if exact_policy:

                cursor.execute(
                    """
                    UPDATE dbo.MasterDemandPolicy

                    SET
                        MonthlyDemandMT = ?,
                        UpdatedBy = ?,
                        UpdatedAt = SYSUTCDATETIME()

                    WHERE PolicyID = ?
                    """,
                    monthly_demand_mt,
                    updated_by,
                    policy_id
                )

                action_type = "UPDATE"

            else:

                cursor.execute(
                    """
                    INSERT INTO dbo.MasterDemandPolicy
                    (
                        CustomerID,
                        CommodityID,
                        EffectiveFrom,
                        MonthlyDemandMT,
                        UpdatedBy,
                        UpdatedAt
                    )

                    OUTPUT INSERTED.PolicyID

                    VALUES
                    (
                        ?, ?, ?, ?, ?,
                        SYSUTCDATETIME()
                    )
                    """,
                    customer_id,
                    commodity_id,
                    effective_from,
                    monthly_demand_mt,
                    updated_by
                )

                policy_id = cursor.fetchone()[0]

                action_type = "INSERT"

        # ==================================
        # 11. UPDATE EXISTING MONTHLY DEMAND
        # ==================================

        cursor.execute(
            """
            SET NOCOUNT ON; DECLARE @updated int, @inserted int;

            UPDATE dbo.MasterDemand

            SET
            DemandMT = ?,
            UpdatedBy = ?,
            UpdatedAt = SYSUTCDATETIME()

            WHERE CustomerID = ?
            AND CommodityID = ?
            AND DeliveryMonth >= ?
            AND DeliveryMonth < ?
            AND DemandMT <> ?
            ; SET @updated=@@ROWCOUNT;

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
            ?,
            ?,
            m.MonthDate,
            ?,
            ?,
            SYSUTCDATETIME()

            FROM dbo.DimMonth m

            WHERE m.MonthDate >= ?
            AND m.MonthDate < ?

            AND NOT EXISTS
            (
            SELECT 1

            FROM dbo.MasterDemand d
            WITH (UPDLOCK, HOLDLOCK)

            WHERE d.CustomerID = ?
            AND d.CommodityID = ?
            AND d.DeliveryMonth =
            m.MonthDate
            )
            ; SET @inserted=@@ROWCOUNT;

            SELECT @updated AS UpdatedRows, @inserted AS InsertedRows, COUNT(*) AS SynchronizedMonths

            FROM dbo.MasterDemand

            WHERE CustomerID = ?
            AND CommodityID = ?
            AND DeliveryMonth >= ?
            AND DeliveryMonth < ?
            AND DemandMT = ?
            ;
            """,
            monthly_demand_mt, updated_by, customer_id, commodity_id, effective_from, end_exclusive, monthly_demand_mt, customer_id, commodity_id, monthly_demand_mt, updated_by, effective_from, end_exclusive, customer_id, commodity_id, customer_id, commodity_id, effective_from, end_exclusive, monthly_demand_mt
        )

        result = cursor.fetchone()
        updated_rows = result.UpdatedRows
        inserted_rows = result.InsertedRows
        synchronized_months = result.SynchronizedMonths

        if synchronized_months != expected_months:

            raise DemandConflictError(
                "MasterDemand synchronization "
                "verification failed"
            )

        # ==================================
        # 14. AUDIT LOG
        # ==================================

        batch_ref = None

        audit_records = 0

        if policy_changed:

            batch_ref = str(uuid4())

            audit_records = write_audit_logs(
                cursor=cursor,
                batch_ref=batch_ref,
                table_name="MasterDemandPolicy",
                record_id=policy_id,
                action_type=action_type,
                changes=[
                    {
                        "column_name":
                            "MonthlyDemandMT",
                        "old_value":
                            old_demand,
                        "new_value":
                            monthly_demand_mt
                    }
                ],
                changed_by=updated_by,
                effective_from=effective_from
            )

        elif updated_rows > 0 or inserted_rows > 0:

            # Policy is unchanged, but monthly
            # demand required synchronization.

            batch_ref = str(uuid4())

            audit_records = write_audit_logs(
                cursor=cursor,
                batch_ref=batch_ref,
                table_name="MasterDemand",
                record_id=policy_id,
                action_type="UPDATE",
                changes=[
                    {
                        "column_name":
                            "Synchronization",
                        "old_value":
                            None,
                        "new_value":
                            (
                                f"CustomerID={customer_id}; "
                                f"CommodityID={commodity_id}; "
                                f"Demand={monthly_demand_mt}; "
                                f"UntilExclusive={end_exclusive}; "
                                f"Updated={updated_rows}; "
                                f"Inserted={inserted_rows}"
                            )
                    }
                ],
                changed_by=updated_by,
                effective_from=effective_from
            )

        # ==================================
        # 15. NO CHANGE
        # ==================================

        if (
            not policy_changed
            and updated_rows == 0
            and inserted_rows == 0
        ):

            conn.rollback()

            return {
                "status": "NO_CHANGE",
                "customer_id": customer_id,
                "commodity_id": commodity_id,
                "policy_id": policy_id,
                "effective_from": effective_from,
                "monthly_demand_mt":
                    monthly_demand_mt,
                "updated_months": 0,
                "inserted_months": 0,
                "audit_records": 0,
                "batch_ref": None
            }

        # ==================================
        # 16. COMMIT TRANSACTION
        # ==================================

        conn.commit()

        # ==================================
        # 17. RETURN RESPONSE
        # ==================================

        return {
            "status": "SUCCESS",

            "customer_id":
                customer_id,

            "customer_code":
                customer.CustomerCode,

            "commodity_id":
                commodity_id,

            "commodity_code":
                commodity.CommodityCode,

            "policy_id":
                policy_id,

            "policy_action":
                action_type,

            "effective_from":
                effective_from,

            "applied_until":
                add_months(end_exclusive, -1),

            "next_policy_date":
                next_policy_date,

            "old_monthly_demand_mt":
                old_demand,

            "new_monthly_demand_mt":
                monthly_demand_mt,

            "updated_months":
                updated_rows,

            "inserted_months":
                inserted_rows,

            "synchronized_months":
                synchronized_months,

            "audit_records":
                audit_records,

            "batch_ref":
                batch_ref
        }

    except Exception:

        conn.rollback()

        raise

    finally:

        conn.close()
