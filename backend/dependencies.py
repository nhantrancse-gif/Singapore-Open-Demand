
import jwt

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer

from backend.database import get_connection
from backend.security import decode_access_token


oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/api/auth/login"
)


# =====================================
# GET CURRENT USER
# =====================================

def get_current_user(
    token: str = Depends(oauth2_scheme)
):

    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired access token",
        headers={"WWW-Authenticate": "Bearer"}
    )

    try:

        payload = decode_access_token(token)

        user_id = int(payload["sub"])

    except (
        jwt.InvalidTokenError,
        ValueError,
        TypeError,
        KeyError
    ):

        raise credentials_error

    conn = get_connection()

    try:

        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                u.UserID,
                u.Username,
                u.FullName,
                u.Email,
                u.Role,
                u.TraderID,
                u.IsActive,
                t.IsActive AS TraderIsActive
            FROM dbo.Users u
            LEFT JOIN dbo.DimTrader t
                ON u.TraderID = t.TraderID
            WHERE u.UserID = ?
        """, user_id)

        row = cursor.fetchone()

        if row is None or not row.IsActive:

            raise credentials_error

        role = row.Role.strip().upper()

        if role not in ("ADMIN", "TRADER", "VIEWER"):
            raise credentials_error

        if role == "TRADER":

            if (
                row.TraderID is None
                or not row.TraderIsActive
            ):

                raise credentials_error

        return {
            "user_id": row.UserID,
            "username": row.Username,
            "full_name": row.FullName,
            "email": row.Email,
            "role": role,
            "trader_id": row.TraderID
        }

    finally:

        conn.close()


# =====================================
# ROLE-BASED ACCESS CONTROL
# =====================================

def require_roles(*allowed_roles):

    def role_checker(
        user: dict = Depends(get_current_user)
    ):

        if user["role"] not in allowed_roles:

            raise HTTPException(
                status_code=403,
                detail="Permission denied"
            )

        return user

    return role_checker


# =====================================
# CHECK COVERAGE PERMISSION
# =====================================

def check_coverage_permission(
    user: dict,
    group_region_id: int,
    commodity_id: int
):

    if user["role"] == "ADMIN":
        return True

    if user["role"] != "TRADER":

        raise HTTPException(
            status_code=403,
            detail="Coverage editing is not allowed"
        )

    conn = get_connection()

    try:

        cursor = conn.cursor()

        cursor.execute("""
            SELECT TOP 1 1
            FROM dbo.TraderAssignment a
            JOIN dbo.DimTrader t
                ON a.TraderID = t.TraderID
            JOIN dbo.DimCustomerGroupRegion g
                ON a.GroupRegionID = g.GroupRegionID
            JOIN dbo.DimRegion r
                ON g.RegionID = r.RegionID
            JOIN dbo.DimCommodity c
                ON a.CommodityID = c.CommodityID
            WHERE a.TraderID = ?
              AND a.GroupRegionID = ?
              AND a.CommodityID = ?
              AND a.IsActive = 1
              AND t.IsActive = 1
              AND g.IsActive = 1
              AND r.IsActive = 1
              AND c.IsActive = 1
        """,
            user["trader_id"],
            group_region_id,
            commodity_id
        )

        if cursor.fetchone() is None:

            raise HTTPException(
                status_code=403,
                detail="Customer or commodity access denied"
            )

        return True

    finally:

        conn.close()
# =====================================
# CHECK DELEGATED PERMISSION
# =====================================

def has_permission(user: dict, permission: str) -> bool:

    allowed_permissions = {
        "can_view_dashboard",
        "can_edit_master_data"
    }

    if permission not in allowed_permissions:
        return False

    role = str(user.get("role", "")).upper()

    if role == "ADMIN":
        return True

    if role == "TRADER":
        return user.get(permission) is True

    return False