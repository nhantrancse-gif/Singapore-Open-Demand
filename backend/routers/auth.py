
from fastapi import (
    APIRouter,
    Depends,
    HTTPException
)

from fastapi.security import (
    OAuth2PasswordRequestForm
)

from backend.database import get_connection

from backend.security import (
    verify_password,
    hash_password,
    create_access_token
)

from backend.dependencies import (
    get_current_user,
    require_roles
)


router = APIRouter(
    prefix="/api/auth",
    tags=["Authentication"]
)

# Used to reduce username timing differences
DUMMY_HASH = hash_password(
    "dummy-password-not-used-for-login"
)


# =====================================
# LOGIN
# =====================================

@router.post("/login")
def login(
    form_data: OAuth2PasswordRequestForm = Depends()
):

    username = form_data.username.strip()

    password = form_data.password

    conn = get_connection()

    try:

        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                u.UserID,
                u.Username,
                u.PasswordHash,
                u.FullName,
                u.Email,
                u.Role,
                u.TraderID,
                u.IsActive,
                t.IsActive AS TraderIsActive
            FROM dbo.Users u
            LEFT JOIN dbo.DimTrader t
                ON u.TraderID = t.TraderID
            WHERE u.Username = ?
        """, username)

        user = cursor.fetchone()

    finally:
        conn.close()

    stored_hash = (
        user.PasswordHash
        if user is not None
        else DUMMY_HASH
    )

    password_valid = verify_password(
        password,
        stored_hash
    )

    if (
        user is None
        or not password_valid
        or not user.IsActive
    ):

        raise HTTPException(
            status_code=401,
            detail="Invalid username or password",
            headers={"WWW-Authenticate": "Bearer"}
        )

    role = user.Role.strip().upper()

    if role not in ("ADMIN", "TRADER", "VIEWER"):

        raise HTTPException(
            status_code=401,
            detail="Invalid username or password"
        )

    if role == "TRADER":

        if (
            user.TraderID is None
            or not user.TraderIsActive
        ):

            raise HTTPException(
                status_code=401,
                detail="Invalid username or password"
            )

    access_token = create_access_token(
        user.UserID
    )

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": {
            "user_id": user.UserID,
            "username": user.Username,
            "full_name": user.FullName,
            "email": user.Email,
            "role": role,
            "trader_id": user.TraderID
        }
    }

# =====================================
# GET CURRENT USER
# =====================================

@router.get("/me")
def get_me(
    user: dict = Depends(get_current_user)
):

    return user


# =====================================
# ADMIN PERMISSION TEST
# =====================================

@router.get("/admin-test")
def admin_test(
    user: dict = Depends(
        require_roles("ADMIN")
    )
):

    return {
        "message": "Admin access granted",
        "username": user["username"],
        "role": user["role"]
    }


# =====================================
# GET TRADER ASSIGNMENTS
# =====================================

@router.get("/assignments")
def get_assignments(
    user: dict = Depends(
        require_roles("TRADER")
    )
):

    conn = get_connection()

    try:

        cursor = conn.cursor()

        cursor.execute("""
            SELECT
                g.GroupRegionID,
                g.CustomerGroup,
                r.RegionName,
                c.CommodityID,
                c.CommodityCode,
                c.CommodityName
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
              AND a.IsActive = 1
              AND t.IsActive = 1
              AND g.IsActive = 1
              AND r.IsActive = 1
              AND c.IsActive = 1
            ORDER BY
                g.CustomerGroup,
                r.RegionName,
                c.CommodityCode
        """, user["trader_id"])

        columns = [
            column[0]
            for column in cursor.description
        ]

        assignments = [
            dict(zip(columns, row))
            for row in cursor.fetchall()
        ]

        return {
            "trader_id": user["trader_id"],
            "total_assignments": len(assignments),
            "assignments": assignments
        }

    finally:

        conn.close()
