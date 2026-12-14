"""Change request: add kpi_late.csv to the existing network.db.
Only the late file is read. Safe to run more than once.
"""
import csv
import sqlite3

from pipeline_workers import COLS, UPSERT

db = sqlite3.connect("network.db")
count = lambda: db.execute("SELECT COUNT(*) FROM kpi").fetchone()[0]
before = count()

with open("kpi_late.csv", newline="") as f:
    rows = [[r[c] if r[c] != "" else None for c in COLS] for r in csv.DictReader(f)]

changes_before = db.total_changes
db.executemany(UPSERT, rows)   # R1: the higher ingest_seq wins
db.commit()

added = count() - before
replaced = db.total_changes - changes_before - added
print(f"late rows={len(rows)} gaps filled={added} readings replaced={replaced}")
print(f"clean readings: {before} -> {count()}")
db.close()