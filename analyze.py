
import csv
import sqlite3
from datetime import datetime, timedelta, timezone
from collections import defaultdict

DB_FILE = "network.db"
CELLS_FILE = "cells.csv"
MAINTENANCE_FILE = "maintenance.csv"

INTERVAL = timedelta(minutes=5)
IST = timezone(timedelta(hours=5, minutes=30))


# Convert timestamp strings into datetime objects
def parse_time(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


# Load cell information
def load_cells():
    cells = {}

    with open(CELLS_FILE, newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)

        for row in reader:
            cells[row["cell_id"]] = row

    return cells


# Load maintenance windows and convert IST to UTC
def load_maintenance():
    windows = defaultdict(list)

    with open(MAINTENANCE_FILE, newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)

        for row in reader:
            start = datetime.strptime(
                row["start_ist"], "%Y-%m-%d %H:%M"
            ).replace(tzinfo=IST).astimezone(timezone.utc)

            end = datetime.strptime(
                row["end_ist"], "%Y-%m-%d %H:%M"
            ).replace(tzinfo=IST).astimezone(timezone.utc)

            windows[row["site_id"]].append(
                (start, end, row["ticket"])
            )

    return windows


# Process readings belonging to one cell
def process_cell(cell_id, readings, cell_info, totals, incidents):

    previous_counter = None

    down_start = None
    down_end = None
    down_count = 0

    # Readings must be in chronological order
    for row in readings:

        ts = parse_time(row["ts"])
        counter = int(row["dl_bytes_total"])

        # Ignore readings after decommissioning
        decommissioned = cell_info.get("decommissioned_at", "")

        if decommissioned:
            decommission_time = parse_time(decommissioned)

            if ts >= decommission_time:
                continue

        # Calculate interval traffic
        if previous_counter is None:
            traffic = 0

        elif counter >= previous_counter:
            traffic = counter - previous_counter

        else:
            # Counter decreased because the cell restarted
            traffic = counter

        totals["traffic_bytes"] += traffic

        previous_counter = counter

        # Normalize PRB values into percentages
        prb = row["prb_util"]

        if prb is not None and str(prb).strip() != "":
            prb = float(prb)

            if cell_info["vendor"] == "CHARLIE":
                prb *= 100

            vendor = cell_info["vendor"]

            totals["prb_sum"][vendor] += prb
            totals["prb_count"][vendor] += 1

        # Detect cell downtime
        is_down = int(row["avail_sec"]) == 0

        if is_down:

            if down_count == 0:
                down_start = ts
                down_count = 1

            elif ts == down_end:
                down_count += 1

            else:
                # Previous down period ended
                if down_count >= 2:
                    incidents.append({
                        "cell_id": cell_id,
                        "site_id": cell_info["site_id"],
                        "start": down_start,
                        "end": down_end
                    })

                down_start = ts
                down_count = 1

            down_end = ts + INTERVAL

        else:

            # Close the previous down period
            if down_count >= 2:
                incidents.append({
                    "cell_id": cell_id,
                    "site_id": cell_info["site_id"],
                    "start": down_start,
                    "end": down_end
                })

            down_start = None
            down_end = None
            down_count = 0

    # Handle downtime continuing until the last reading
    if down_count >= 2:
        incidents.append({
            "cell_id": cell_id,
            "site_id": cell_info["site_id"],
            "start": down_start,
            "end": down_end
        })


# Merge overlapping incidents belonging to the same tower
def merge_site_incidents(incidents, maintenance):

    by_site = defaultdict(list)

    # Group incidents by tower
    for incident in incidents:
        by_site[incident["site_id"]].append(incident)

    results = []

    for site_id, site_incidents in by_site.items():

        # Sort incidents by starting time
        site_incidents.sort(key=lambda x: x["start"])

        merged = []

        for incident in site_incidents:

            # Check whether this incident overlaps with the previous one
            if merged and incident["start"] < merged[-1]["end"]:

                # Extend the existing incident
                merged[-1]["end"] = max(
                    merged[-1]["end"],
                    incident["end"]
                )

                # Add the affected antenna
                merged[-1]["cells"].add(incident["cell_id"])

            else:

                # Create a new tower-level incident
                merged.append({
                    "site_id": site_id,
                    "start": incident["start"],
                    "end": incident["end"],
                    "cells": {incident["cell_id"]}
                })

        # Classify merged incidents
        for incident in merged:

            planned = False
            ticket = None

            for start, end, maintenance_ticket in maintenance.get(
                site_id, []
            ):

                # Entire incident must fall inside maintenance window
                if incident["start"] >= start and incident["end"] <= end:
                    planned = True
                    ticket = maintenance_ticket
                    break

            results.append({
                "site_id": site_id,
                "start": incident["start"],
                "end": incident["end"],
                "cells": sorted(incident["cells"]),
                "classification": (
                    "Planned" if planned else "Unplanned"
                ),
                "ticket": ticket
            })

    # Display incidents chronologically
    results.sort(key=lambda x: x["start"])

    return results


# Main analysis
def main():

    cells = load_cells()
    maintenance = load_maintenance()

    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    totals = {
        "traffic_bytes": 0,
        "prb_sum": defaultdict(float),
        "prb_count": defaultdict(int)
    }

    incidents = []

    # Retrieve readings in chronological order for each cell
    cursor.execute("""
        SELECT *
        FROM kpi
        ORDER BY cell_id, ts
    """)

    current_cell = None
    readings = []

    for row in cursor:

        cell_id = row["cell_id"]

        # Process the previous cell when a new cell appears
        if current_cell is not None and cell_id != current_cell:

            if current_cell in cells:
                process_cell(
                    current_cell,
                    readings,
                    cells[current_cell],
                    totals,
                    incidents
                )

            readings = []

        current_cell = cell_id
        readings.append(dict(row))

    # Process the final cell
    if current_cell in cells:
        process_cell(
            current_cell,
            readings,
            cells[current_cell],
            totals,
            incidents
        )

    conn.close()

    # Merge incidents at tower level
    site_incidents = merge_site_incidents(
        incidents,
        maintenance
    )

    # Calculate total traffic in GB
    total_gb = totals["traffic_bytes"] / 1_000_000_000

    print("\n========== NETWORK ANALYSIS ==========")

    print("Total traffic:", round(total_gb, 3), "GB")

    print("Cell-level incidents:", len(incidents))

    print("Merged site incidents:", len(site_incidents))

    # Display PRB averages
    print("\nPRB AVERAGES BY VENDOR:")

    for vendor in sorted(totals["prb_sum"]):

        count = totals["prb_count"][vendor]

        average = (
            totals["prb_sum"][vendor] / count
            if count else 0
        )

        print(vendor, ":", round(average, 2), "%")

    # Count planned and unplanned incidents
    planned = sum(
        1 for incident in site_incidents
        if incident["classification"] == "Planned"
    )

    unplanned = len(site_incidents) - planned

    print("\nPLANNED INCIDENTS:", planned)

    print("UNPLANNED INCIDENTS:", unplanned)

    # Display first 10 incidents
    print("\nFIRST 10 SITE INCIDENTS:")

    for incident in site_incidents[:10]:

        print(
            incident["site_id"],
            incident["start"],
            incident["end"],
            incident["classification"],
            incident["cells"],
            incident["ticket"]
        )


if __name__ == "__main__":
    main()
