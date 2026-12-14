
import csv
import os
from collections import Counter, defaultdict

FILES = [
    "kpi_5min.csv",
    "cells.csv",
    "maintenance.csv"
]

def inspect_file(filename):
    print("\n" + "=" * 65)
    print("FILE:", filename)
    print("=" * 65)

    if not os.path.exists(filename):
        print("FILE NOT FOUND!")
        return

    with open(filename, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)

        print("Columns:", reader.fieldnames)

        row_count = 0
        missing = Counter()
        samples = []

        for row in reader:
            row_count += 1

            if len(samples) < 5:
                samples.append(row)

            for col, value in row.items():
                if value is None or value.strip() == "":
                    missing[col] += 1

        print("Total rows:", row_count)
        print("Missing values:", dict(missing))

        print("\nFirst 5 rows:")
        for row in samples:
            print(row)


# Inspect all files
for filename in FILES:
    inspect_file(filename)


# Additional KPI analysis
print("\n" + "=" * 65)
print("KPI DATA ANALYSIS")
print("=" * 65)

if os.path.exists("kpi_5min.csv") and os.path.exists("cells.csv"):

    # Only 480 cell records are expected, so this lookup is small.
    vendors = {}

    with open("cells.csv", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            vendors[row["cell_id"]] = row.get("vendor", "UNKNOWN")

    prb_stats = defaultdict(list)
    duplicate_keys = set()
    duplicate_count = 0
    down_count = 0
    zero_traffic_count = 0
    out_of_order = 0
    previous_ts = None
    max_seen_ts = None
    late_over_2h = 0
    interval_lags = Counter()

    with open("kpi_5min.csv", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):

            cell = row["cell_id"]
            ts = row["ts"]

            key = (cell, ts)

            if key in duplicate_keys:
                duplicate_count += 1
            else:
                duplicate_keys.add(key)

            if previous_ts is not None and ts < previous_ts:
                out_of_order += 1

            previous_ts = ts

            if max_seen_ts is None or ts > max_seen_ts:
                max_seen_ts = ts

            # Arrival lag estimate from event timestamps.
            from datetime import datetime

            current = datetime.fromisoformat(ts.replace("Z", "+00:00"))

            if max_seen_ts:
                latest = datetime.fromisoformat(
                    max_seen_ts.replace("Z", "+00:00")
                )
                lag = (latest - current).total_seconds()

                if lag > 7200:
                    late_over_2h += 1

            vendor = vendors.get(cell, "UNKNOWN")
            value = row.get("prb_util", "").strip()

            if value:
                try:
                    prb_stats[vendor].append(float(value))
                except ValueError:
                    pass

            if row.get("avail_sec", "").strip() == "0":
                down_count += 1

            if row.get("dl_bytes_total", "").strip() == "0":
                zero_traffic_count += 1

    print("Duplicate rows:", duplicate_count)
    print("Out-of-order rows:", out_of_order)
    print("Rows with timestamp lag > 2 hours:", late_over_2h)
    print("Down readings:", down_count)
    print("Zero counter readings:", zero_traffic_count)

    print("\nPRB statistics by vendor:")
    for vendor, values in prb_stats.items():
        print(
            vendor,
            "count:", len(values),
            "min:", min(values),
            "max:", max(values),
            "average:", round(sum(values) / len(values), 3)
        )

print("\nINSPECTION COMPLETE")
