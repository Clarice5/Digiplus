
import csv
import sqlite3
import os
import time

KPI_FILE = "kpi_5min.csv"
DB_FILE = "network.db"


def create_database():
    """Create a database to store cleaned KPI readings."""

    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS kpi (
            cell_id TEXT,
            ts TEXT,
            ingest_seq INTEGER,
            dl_bytes_total INTEGER,
            prb_util REAL,
            rrc_conn INTEGER,
            drop_calls INTEGER,
            call_attempts INTEGER,
            avail_sec INTEGER,
            PRIMARY KEY (cell_id, ts)
        )
    """)

    conn.commit()
    return conn


def load_kpi_data():
    """Read CSV row by row and remove duplicates."""

    conn = create_database()
    cursor = conn.cursor()

    total_rows = 0

    with open(KPI_FILE, "r", newline="", encoding="utf-8") as file:

        reader = csv.DictReader(file)

        for row in reader:

            total_rows += 1

            prb = row["prb_util"]

            cursor.execute("""
                INSERT INTO kpi VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)

                ON CONFLICT(cell_id, ts)
                DO UPDATE SET
                    ingest_seq = excluded.ingest_seq,
                    dl_bytes_total = excluded.dl_bytes_total,
                    prb_util = excluded.prb_util,
                    rrc_conn = excluded.rrc_conn,
                    drop_calls = excluded.drop_calls,
                    call_attempts = excluded.call_attempts,
                    avail_sec = excluded.avail_sec

                WHERE excluded.ingest_seq > kpi.ingest_seq
            """, (
                row["cell_id"],
                row["ts"],
                int(row["ingest_seq"]),
                int(row["dl_bytes_total"]),
                float(prb) if prb.strip() else None,
                int(row["rrc_conn"]),
                int(row["drop_calls"]),
                int(row["call_attempts"]),
                int(row["avail_sec"])
            ))

            # Save progress in batches
            if total_rows % 5000 == 0:
                conn.commit()
                print(f"Processed {total_rows} rows...")

    conn.commit()

    cursor.execute("SELECT COUNT(*) FROM kpi")
    clean_rows = cursor.fetchone()[0]

    print("\nDATA INGESTION COMPLETE")
    print("Original rows:", total_rows)
    print("Cleaned rows:", clean_rows)
    print("Duplicate rows removed:", total_rows - clean_rows)

    conn.close()


if __name__ == "__main__":

    start = time.time()

    load_kpi_data()

    print("Time taken:", round(time.time() - start, 2), "seconds")
