"""Exact values for A1, A2, A4 and checks for A5."""
import sqlite3

from analyze import load_cells, load_maintenance, parse_time
from sleeping import find, load

cells = load_cells()
windows = load_maintenance()

previous = {}
readings = total_bytes = prb_count = 0
prb_sum = 0.0
db = sqlite3.connect("network.db")
query = "SELECT cell_id, dl_bytes_total, prb_util FROM kpi ORDER BY cell_id, ts"
for cell, counter, prb in db.execute(query):
    readings += 1
    if counter is not None:
        last = previous.get(cell)
        if last is not None:
            total_bytes += counter - last if counter >= last else counter
        previous[cell] = counter
    if prb is not None:
        prb_sum += prb * 100 if cells[cell]["vendor"] == "CHARLIE" else prb
        prb_count += 1
db.close()

print("A1 clean readings:", readings)
print(f"A2 total GB: {total_bytes / 1e9:.2f}")
print(f"A4 mean PRB: {prb_sum / prb_count:.2f}")

print("\nA5 suspects: cell, from, to, decommissioned, overlapping maintenance")
for s in find(load()):
    info = cells[s["cell_id"]]
    tickets = [ticket for start, end, ticket in windows.get(info["site_id"], [])
               if parse_time(s["from"]) < end and parse_time(s["to"]) > start]
    print(s["cell_id"], s["from"], s["to"],
          info.get("decommissioned_at") or "-", tickets or "-")