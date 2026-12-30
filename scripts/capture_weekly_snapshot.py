"""Weekly SQL capture (Friday 17h Vietnam). Run with --preview for a read-only test."""
from __future__ import annotations

import argparse
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview", action="store_true", help="Read-only test; never save data")
    args = parser.parse_args()
    logdir = ROOT / "logs"
    logdir.mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            RotatingFileHandler(logdir / "weekly_snapshot.log", maxBytes=256_000,
                                backupCount=2, encoding="utf-8"),
        ],
    )
    conn = None
    try:
        from backend.database import get_connection
        conn = get_connection()
        # The stored procedure owns its atomic transaction (no implicit outer transaction).
        conn.autocommit = True
        conn.timeout = 180
        cursor = conn.cursor()
        cursor.execute("EXEC dbo.usp_CaptureWeeklySnapshot @PreviewOnly = ?", int(args.preview))
        row = cursor.fetchone()
        if row is None:
            raise RuntimeError("Stored procedure returned no status")
        result = dict(zip([c[0] for c in cursor.description], row))
        logging.info("%s", json.dumps(result, default=str, ensure_ascii=False))
        status = result.get("Status")
        if status in ("CAPTURED", "ALREADY_CAPTURED", "PREVIEW"):
            return 0
        # Non-zero exit allows Task Scheduler to retry and raises a visible failure.
        return 2
    except Exception:
        logging.exception("Weekly snapshot failed")
        return 1
    finally:
        if conn is not None:
            conn.close()

if __name__ == "__main__":
    raise SystemExit(main())
