
from uuid import uuid4

from backend.database import get_connection

from backend.services.audit_service import (
    write_audit_logs, insert_audit_rows, serialize_audit_value
)
import json

from backend.services.demand_service import (
    get_current_month,
    add_months
)

# ==========================================
# ALLOWED FIELD MAPPING
# ==========================================

FIELD_MAPPING = {
    "legal_entity": "CustomerName",
    "facility_name": "FacilityName",
    "customer_gosid": "CustomerGOSID",
    "country": "Country",
    "city": "City",
    "province": "Province",
    "location": "Location",
    "customer_type": "CustomerType",
    "customer_sub_type": "CustomerSubType",
    "purchase_preference": "PurchasePreference",
    "capacity_production": "CapacityProduction",
    "actual_production": "ActualProduction"
}


# ==========================================
# CUSTOM EXCEPTIONS
# ==========================================

class CustomerNotFoundError(Exception):
    pass


class CustomerInactiveError(Exception):
    pass


class InvalidCustomerFieldError(Exception):
    pass


# ==========================================
# UPDATE CUSTOMER
# ==========================================

def update_customer(
    customer_id: int,
    update_data: dict,
    updated_by: int
):

    # 1. Validate allowed fields

    invalid_fields = (
        set(update_data) - set(FIELD_MAPPING)
    )

    if invalid_fields:

        raise InvalidCustomerFieldError(
            "Invalid fields: "
            + ", ".join(sorted(invalid_fields))
        )

    if not update_data:

        raise InvalidCustomerFieldError(
            "No fields supplied"
        )

    # 2. Open database connection

    conn = get_connection()

    try:

        conn.autocommit = False

        cursor = conn.cursor()

        cursor.execute("""
            SET XACT_ABORT ON;
            SET LOCK_TIMEOUT 5000;
            SET NOCOUNT OFF;
        """)

        # 3. Read current customer

        cursor.execute(
            """
            SELECT
                CustomerID,
                CustomerCode,
                CustomerName,
                FacilityName,
                CustomerGOSID,
                Country,
                City,
                Province,
                Location,
                CustomerType,
                CustomerSubType,
                PurchasePreference,
                CapacityProduction,
                ActualProduction,
                IsActive

            FROM dbo.DimCustomer
                WITH (UPDLOCK, ROWLOCK)

            WHERE CustomerID = ?
            """,
            customer_id
        )

        row = cursor.fetchone()

        if row is None:

            raise CustomerNotFoundError(
                "Customer not found"
            )

        columns = [
            column[0]
            for column in cursor.description
        ]

        old_data = dict(zip(columns, row))

        if not old_data["IsActive"]:

            raise CustomerInactiveError(
                "Customer is inactive"
            )

        # 4. Compare old and new values

        changes = []

        for field_name, new_value in (
            update_data.items()
        ):

            column_name = FIELD_MAPPING[field_name]

            old_value = old_data[column_name]

            if old_value == new_value:
                continue

            changes.append({
                "field_name": field_name,
                "column_name": column_name,
                "old_value": old_value,
                "new_value": new_value
            })

        # 5. No change

        if not changes:

            conn.rollback()

            return {
                "status": "NO_CHANGE",
                "customer_id": customer_id,
                "customer_code":
                    old_data["CustomerCode"],
                "updated_fields": 0,
                "audit_records": 0,
                "batch_ref": None,
                "changes": []
            }

        # 6. Build UPDATE statement

        set_clauses = []
        params = []

        for change in changes:

            set_clauses.append(
                f"[{change['column_name']}] = ?"
            )

            params.append(
                change["new_value"]
            )

        params.append(customer_id)

        update_sql = f"""
            UPDATE dbo.DimCustomer

            SET {", ".join(set_clauses)}

            WHERE CustomerID = ?
        """

        # 7. Update customer

        cursor.execute(update_sql, *params)

        if cursor.rowcount != 1:

            raise RuntimeError(
                "Customer update failed"
            )

        # 8. Generate batch reference

        batch_ref = str(uuid4())

        # 9. Write audit logs

        audit_records = write_audit_logs(
            cursor=cursor,
            batch_ref=batch_ref,
            table_name="DimCustomer",
            record_id=customer_id,
            action_type="UPDATE",
            changes=changes,
            changed_by=updated_by,
            effective_from=None
        )

        # 10. Commit transaction

        conn.commit()

        # 11. Return result

        return {
            "status": "SUCCESS",
            "customer_id": customer_id,
            "customer_code":
                old_data["CustomerCode"],
            "updated_fields": len(changes),
            "audit_records": audit_records,
            "batch_ref": batch_ref,
            "changes": changes
        }

    except Exception:

        conn.rollback()

        raise

    finally:

        conn.close()

# ==========================================
# CREATE CUSTOMER EXCEPTIONS
# ==========================================

class DuplicateCustomerError(Exception):
    pass


class CustomerCreateValidationError(Exception):
    pass


class CustomerCreateConflictError(Exception):
    pass


# ==========================================
# CREATE CUSTOMER
# ==========================================

def create_customer(
    customer_data: dict,
    created_by: int
):

    # --------------------------------------
    # 1. Planning window
    # --------------------------------------

    current_month = get_current_month()

    horizon_end = add_months(
        current_month,
        12
    )

    horizon_exclusive = add_months(
        current_month,
        13
    )

    effective_from = customer_data[
        "effective_from"
    ]

    if effective_from.day != 1:

        raise CustomerCreateValidationError(
            "Effective From must be "
            "the first day of a month"
        )

    if effective_from < current_month:

        raise CustomerCreateValidationError(
            "Effective From cannot be "
            "in the past"
        )

    if effective_from > horizon_end:

        raise CustomerCreateValidationError(
            "Effective From is outside "
            "the 13-month planning window"
        )

    expected_months = (
        (horizon_exclusive.year
         - effective_from.year) * 12
        + horizon_exclusive.month
        - effective_from.month
    )

    # --------------------------------------
    # 2. Prepare data
    # --------------------------------------

    customer_group = customer_data[
        "customer_group"
    ].strip()

    legal_entity = customer_data[
        "legal_entity"
    ].strip()

    region_id = customer_data[
        "region_id"
    ]

    facility_name = customer_data.get(
        "facility_name"
    )

    demand = customer_data["demand"]

    demand_by_code = {
        "CORN": demand["corn"],
        "SBM": demand["sbm"],
        "FW": demand["feed_wheat"],
        "CGM": demand["cgm"]
    }

    if any(
        value < 0
        for value in demand_by_code.values()
    ):

        raise CustomerCreateValidationError(
            "Demand cannot be negative"
        )

    # Permanent customer code

    customer_code = (
        "VN-" + uuid4().hex[:24].upper()
    )

    batch_ref = str(uuid4())

    # --------------------------------------
    # 3. Open database connection
    # --------------------------------------

    conn = get_connection()

    try:

        conn.autocommit = False

        cursor = conn.cursor()

        cursor.execute("""
            SET XACT_ABORT ON;
            SET LOCK_TIMEOUT 5000;
        """)

        # ----------------------------------
        # 4. Validate region
        # ----------------------------------

        cursor.execute(
            """
            SET NOCOUNT ON;
            SELECT
            RegionID,
            RegionName

            FROM dbo.DimRegion
            WITH (HOLDLOCK)

            WHERE RegionID = ?
            AND IsActive = 1;
            SELECT
            CommodityID,
            CommodityCode

            FROM dbo.DimCommodity
            WITH (HOLDLOCK)

            WHERE IsActive = 1
            AND CommodityCode IN (
            'CORN',
            'SBM',
            'FW',
            'CGM'
            );
            SELECT COUNT(*)

            FROM dbo.DimMonth

            WHERE MonthDate >= ?
            AND MonthDate < ?;
            SELECT
            GroupRegionID,
            CustomerGroup,
            IsActive

            FROM dbo.DimCustomerGroupRegion
            WITH (UPDLOCK, HOLDLOCK)

            WHERE CustomerGroup = ?
            AND RegionID = ?;
            """,
            region_id, effective_from, horizon_exclusive, customer_group, region_id
        )

        region = cursor.fetchone()
        if region is None:
            raise CustomerCreateValidationError("Active region not found")

        cursor.nextset()
        commodity_map = {row.CommodityCode: row.CommodityID for row in cursor.fetchall()}
        if set(commodity_map) != set(demand_by_code):
            raise CustomerCreateConflictError("Required commodities are missing or inactive")

        cursor.nextset()
        available_months = cursor.fetchone()[0]
        if available_months != expected_months:
            raise CustomerCreateConflictError("DimMonth is missing required planning months")

        cursor.nextset()
        group_row = cursor.fetchone()

        group_created = False

        audit_records = 0

        if group_row is not None:

            if not group_row.IsActive:

                raise CustomerCreateConflictError(
                    "Customer group is inactive"
                )

            group_region_id = (
                group_row.GroupRegionID
            )

            customer_group = (
                group_row.CustomerGroup
            )

        else:

            cursor.execute(
                """
                INSERT INTO
                    dbo.DimCustomerGroupRegion
                (
                    CustomerGroup,
                    RegionID,
                    IsActive
                )

                OUTPUT INSERTED.GroupRegionID

                VALUES (?, ?, 1)
                """,
                customer_group,
                region_id
            )

            group_region_id = (
                cursor.fetchone()[0]
            )

            group_created = True

            audit_records += write_audit_logs(
                cursor=cursor,
                batch_ref=batch_ref,
                table_name=(
                    "DimCustomerGroupRegion"
                ),
                record_id=group_region_id,
                action_type="INSERT",
                changes=[
                    {
                        "column_name":
                            "CustomerGroup",
                        "old_value": None,
                        "new_value":
                            customer_group
                    },
                    {
                        "column_name":
                            "RegionID",
                        "old_value": None,
                        "new_value":
                            region_id
                    }
                ],
                changed_by=created_by,
                effective_from=None
            )

        # ----------------------------------
        # 8. Check duplicate customer
        # ----------------------------------

        cursor.execute(
            """
            SELECT TOP 1
                CustomerID,
                CustomerCode,
                IsActive

            FROM dbo.DimCustomer
                WITH (UPDLOCK, HOLDLOCK)

            WHERE GroupRegionID = ?
              AND CustomerName = ?
              AND ISNULL(FacilityName, '') =
                  ISNULL(?, '')
            """,
            group_region_id,
            legal_entity,
            facility_name
        )

        duplicate = cursor.fetchone()

        if duplicate is not None:

            raise DuplicateCustomerError(
                "Customer already exists. "
                f"CustomerID={duplicate.CustomerID}"
            )

        # ----------------------------------
        # 9. Insert customer
        # ----------------------------------

        cursor.execute(
            """
            INSERT INTO dbo.DimCustomer
            (
                CustomerCode,
                CustomerName,
                GroupRegionID,
                FacilityName,
                CustomerGOSID,
                Country,
                City,
                Province,
                Location,
                CustomerType,
                CustomerSubType,
                PurchasePreference,
                CapacityProduction,
                ActualProduction,
                IsActive
            )

            OUTPUT INSERTED.CustomerID

            VALUES
            (
                ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?,
                ?, ?, ?, ?, 1
            )
            """,
            customer_code,
            legal_entity,
            group_region_id,
            facility_name,
            customer_data.get(
                "customer_gosid"
            ),
            customer_data.get("country"),
            customer_data.get("city"),
            customer_data.get("province"),
            customer_data.get("location"),
            customer_data.get(
                "customer_type"
            ),
            customer_data.get(
                "customer_sub_type"
            ),
            customer_data.get(
                "purchase_preference"
            ),
            customer_data.get(
                "capacity_production"
            ),
            customer_data.get(
                "actual_production"
            )
        )

        customer_id = cursor.fetchone()[0]

        # ----------------------------------
        # 10. Insert 4 demand policies
        # ----------------------------------

        policy_rows = [
            (
                customer_id,
                commodity_map[code],
                effective_from,
                amount,
                created_by
            )
            for code, amount
            in demand_by_code.items()
        ]

        cursor.execute(
            """
            INSERT dbo.MasterDemandPolicy
                (CustomerID, CommodityID, EffectiveFrom, MonthlyDemandMT, UpdatedBy, UpdatedAt)
            VALUES """ + ",".join("(?,?,?,?,?,SYSUTCDATETIME())" for _ in policy_rows),
            *(value for row in policy_rows for value in row)
        )

        # ----------------------------------
        # 11. Generate monthly demand
        # One set-based SQL statement
        # ----------------------------------

        cursor.execute(
            """
            SET NOCOUNT ON;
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
            p.CustomerID,
            p.CommodityID,
            m.MonthDate,
            p.MonthlyDemandMT,
            ?,
            SYSUTCDATETIME()

            FROM dbo.MasterDemandPolicy p

            CROSS JOIN dbo.DimMonth m

            WHERE p.CustomerID = ?
            AND p.EffectiveFrom = ?
            AND m.MonthDate >= ?
            AND m.MonthDate < ?;
            SELECT
            PolicyID,
            CommodityID,
            MonthlyDemandMT

            FROM dbo.MasterDemandPolicy

            WHERE CustomerID = ?
            AND EffectiveFrom = ?;
            SELECT
            COUNT(*) AS TotalRecords,

            COUNT(
            DISTINCT CommodityID
            ) AS TotalCommodities

            FROM dbo.MasterDemand

            WHERE CustomerID = ?
            AND DeliveryMonth >= ?
            AND DeliveryMonth < ?;
            """,
            created_by, customer_id, effective_from, effective_from, horizon_exclusive, customer_id, effective_from, customer_id, effective_from, horizon_exclusive
        )

        policies = cursor.fetchall()
        if len(policies) != 4:
            raise CustomerCreateConflictError("Demand policy initialization failed")
        cursor.nextset()
        verification = cursor.fetchone()

        demand_records = (
            verification.TotalRecords
        )

        if (
            demand_records
                != expected_months * 4
            or verification.TotalCommodities
                != 4
        ):

            raise CustomerCreateConflictError(
                "Monthly demand initialization "
                "failed"
            )

        # ----------------------------------
        # 14. Audit customer creation
        # ----------------------------------

        customer_snapshot = {
            key: value
            for key, value
            in customer_data.items()
            if key != "demand"
        }

        customer_snapshot.update({
            "customer_id": customer_id,
            "customer_code": customer_code,
            "group_region_id": group_region_id,
            "is_active": True
        })

        audit_records += write_audit_logs(
            cursor=cursor,
            batch_ref=batch_ref,
            table_name="DimCustomer",
            record_id=customer_id,
            action_type="INSERT",
            changes=[
                {
                    "column_name":
                        "CustomerSnapshot",
                    "old_value": None,
                    "new_value": json.dumps(
                        customer_snapshot,
                        ensure_ascii=False,
                        default=str
                    )
                }
            ],
            changed_by=created_by,
            effective_from=None
        )

        # ----------------------------------
        # 15. Audit demand policies
        # ----------------------------------

        audit_records += insert_audit_rows(cursor, [
            (
                batch_ref, "MasterDemandPolicy", policy.PolicyID, "INSERT",
                "MonthlyDemandMT", None, serialize_audit_value(policy.MonthlyDemandMT),
                effective_from, created_by
            )
            for policy in policies
        ])

        # ----------------------------------
        # 16. Commit transaction
        # ----------------------------------

        conn.commit()

        # ----------------------------------
        # 17. Return result
        # ----------------------------------

        return {
            "status": "SUCCESS",

            "customer_id":
                customer_id,

            "customer_code":
                customer_code,

            "legal_entity":
                legal_entity,

            "customer_group":
                customer_group,

            "group_region_id":
                group_region_id,

            "group_created":
                group_created,

            "region_id":
                region_id,

            "region_name":
                region.RegionName,

            "effective_from":
                effective_from,

            "planning_end":
                horizon_end,

            "initialized_months":
                expected_months,

            "policy_records":
                len(policies),

            "demand_records":
                demand_records,

            "audit_records":
                audit_records,

            "batch_ref":
                batch_ref,

            "trader_assignments_created":
                0,

            "coverage_records_created":
                0
        }

    except Exception:

        conn.rollback()

        raise

    finally:

        conn.close()
