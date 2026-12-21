"""Create an administrator account from the command line."""

import argparse
from getpass import getpass
import re
import sys

from passlib.context import CryptContext
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from database import engine


pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a Smart Hostel admin account")
    parser.add_argument("email", help="Administrator email")
    parser.add_argument("full_name", help="Administrator full name")
    parser.add_argument("password", nargs="?", help="Administrator password (omit to enter securely at the prompt)")
    args = parser.parse_args()

    email = args.email.strip().lower()
    full_name = args.full_name.strip()
    password = args.password if args.password is not None else getpass("Administrator password: ")
    if len(email) > 100 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        parser.error("email address is invalid")
    if len(full_name) < 2 or len(full_name) > 100:
        parser.error("full_name must be between 2 and 100 characters")
    if len(password.encode("utf-8")) < 8 or len(password.encode("utf-8")) > 72:
        parser.error("password must be between 8 and 72 UTF-8 bytes")

    try:
        with engine.begin() as connection:
            existing = connection.execute(text("SELECT id FROM users WHERE lower(email) = :email LIMIT 1"), {"email": email}).first()
            if existing:
                print("An account with this email already exists.", file=sys.stderr)
                return 2
            user_id = connection.execute(text("""
                INSERT INTO users (full_name, email, password_hash, role)
                VALUES (:full_name, :email, :password_hash, 'admin')
                RETURNING id
            """), {
                "full_name": full_name,
                "email": email,
                "password_hash": pwd_context.hash(password),
            }).scalar_one()
    except IntegrityError:
        print("An account with this email already exists.", file=sys.stderr)
        return 2
    print(f"Administrator created (id={user_id}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
