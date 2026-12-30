
import sys
from pathlib import Path
from getpass import getpass

BASE_DIR = Path(__file__).resolve().parent.parent

sys.path.insert(0, str(BASE_DIR))

from backend.database import get_connection
from backend.security import hash_password


def main():

    print("\n===== CREATE USER =====")

    username = input("Username: ").strip()
    full_name = input("Full name: ").strip()
    email = input("Email: ").strip().lower()

    role = input(
        "Role (ADMIN/TRADER/VIEWER): "
    ).strip().upper()

    if not username or not full_name or not email:
        raise ValueError(
            "Username, full name and email are required"
        )

    if role not in ("ADMIN", "TRADER", "VIEWER"):
        raise ValueError("Invalid role")

    password = getpass("Password: ")

    confirm_password = getpass("Confirm password: ")

    if password != confirm_password:
        raise ValueError("Passwords do not match")

    if len(password) < 12:
        raise ValueError(
            "Password must contain at least 12 characters"
        )

    trader_id = None

    conn = get_connection()
    conn.autocommit = False

    try:

        cursor = conn.cursor()

        # 1. Check existing account

        cursor.execute("""
            SELECT UserID
            FROM dbo.Users
            WHERE Username = ?
               OR Email = ?
        """, username, email)

        if cursor.fetchone():
            raise ValueError(
                "Username or email already exists"
            )

        # 2. Find TraderID by email

        if role == "TRADER":

            cursor.execute("""
                SELECT TraderID, TraderName
                FROM dbo.DimTrader
                WHERE Email = ?
                  AND IsActive = 1
            """, email)

            trader = cursor.fetchone()

            if trader is None:
                raise ValueError(
                    "Active trader not found in DimTrader"
                )

            trader_id = trader.TraderID

            print("Linked Trader:", trader.TraderName)
            print("TraderID:", trader_id)

        # 3. Hash password

        hashed_password = hash_password(password)

        # 4. Insert account

        cursor.execute("""
            INSERT INTO dbo.Users (
                Username,
                PasswordHash,
                FullName,
                Email,
                Role,
                TraderID,
                IsActive
            )
            OUTPUT INSERTED.UserID
            VALUES (?, ?, ?, ?, ?, ?, 1)
        """,
            username,
            hashed_password,
            full_name,
            email,
            role,
            trader_id
        )

        user_id = cursor.fetchone()[0]

        conn.commit()

        print("\n===== USER CREATED =====")
        print("UserID:", user_id)
        print("Username:", username)
        print("Full name:", full_name)
        print("Role:", role)
        print("TraderID:", trader_id)
        print("Success!")

    except Exception as e:

        conn.rollback()

        print("Create user failed:", e)

        raise

    finally:

        conn.close()


if __name__ == "__main__":
    main()
