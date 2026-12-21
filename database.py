"""PostgreSQL connection used by the Smart Hostel application."""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine


PROJECT_DIR = Path(__file__).resolve().parent
load_dotenv(PROJECT_DIR / ".env", override=False)

database_url = os.getenv("DATABASE_URL", "").strip()
if not database_url:
    raise RuntimeError(
        "DATABASE_URL is missing. Copy .env.example to .env and set the PostgreSQL connection URL."
    )

# Normalize standard PostgreSQL URLs to the pinned psycopg2 driver.
if database_url.startswith("postgres://"):
    database_url = "postgresql+psycopg2://" + database_url.removeprefix("postgres://")
elif database_url.startswith("postgresql://"):
    database_url = "postgresql+psycopg2://" + database_url.removeprefix("postgresql://")
elif not database_url.startswith("postgresql+psycopg2://"):
    raise RuntimeError("DATABASE_URL must use PostgreSQL (postgresql:// or postgresql+psycopg2://).")

engine = create_engine(database_url, pool_pre_ping=True)
