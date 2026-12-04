"""Create (or upgrade) the database. Safe to re-run: every statement is IF NOT EXISTS.
Usage: python scripts/init_db.py"""
import os
from common import connect, DB

con = connect()
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql"), encoding="utf-8") as f:
    con.executescript(f.read())
con.commit()
print("database ready:", DB)
print("tables:", ", ".join(r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY 1")))
