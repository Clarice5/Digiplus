"""Shift handover console and JSON API. Run: python app.py"""
import sqlite3
from collections import defaultdict
from datetime import timedelta

from flask import Flask, jsonify

from analyze import (load_cells, load_maintenance, merge_site_incidents,
                     parse_time, process_cell)
from sleeping import find, load

REF = "NOC-4197"
SLOTS = 576


def build():
    """Run the analysis once at startup."""
    cells, maintenance = load_cells(), load_maintenance()
    db = sqlite3.connect("network.db")
    db.row_factory = sqlite3.Row
    readings = defaultdict(list)
    for row in db.execute("SELECT * FROM kpi ORDER BY cell_id, ts"):
        readings[row["cell_id"]].append(dict(row))
    db.close()

    totals = {"traffic_bytes": 0, "prb_sum": defaultdict(float),
              "prb_count": defaultdict(int)}
    found = []
    for cell, rows in readings.items():
        process_cell(cell, rows, cells[cell], totals, found)
    incidents = merge_site_incidents(found, maintenance)
    suspects = find(load())

    start = min(parse_time(r[0]["ts"]) for r in readings.values())
    asleep = defaultdict(list)
    for s in suspects:
        asleep[s["cell_id"]].append((parse_time(s["from"]), parse_time(s["to"])))

    # one character per 5-minute slot: . missing, x down, z sleeping, 0-9 load
    grid = {}
    for cell, rows in sorted(readings.items()):
        line = ["."] * SLOTS
        for r in rows:
            t = parse_time(r["ts"])
            i = int((t - start) / timedelta(minutes=5))
            prb = r["prb_util"] or 0
            if cells[cell]["vendor"] == "CHARLIE":
                prb *= 100
            if r["avail_sec"] == 0:
                line[i] = "x"
            elif any(a <= t < b for a, b in asleep[cell]):
                line[i] = "z"
            else:
                line[i] = str(min(int(prb // 10), 9))
        grid[cell] = "".join(line)

    count = sum(totals["prb_count"].values())
    planned = sum(i["classification"] == "Planned" for i in incidents)
    summary = {
        "clean_readings": sum(len(r) for r in readings.values()),
        "total_traffic_gb": round(totals["traffic_bytes"] / 1e9, 2),
        "planned_incidents": planned,
        "unplanned_incidents": len(incidents) - planned,
        "mean_prb_percent": round(sum(totals["prb_sum"].values()) / count, 2),
        "sleeping_cells": sorted(asleep),
    }
    for i in incidents:
        i["start"], i["end"] = i["start"].isoformat(), i["end"].isoformat()
    return summary, incidents, suspects, {"start": start.isoformat(), "cells": grid}


SUMMARY, INCIDENTS, SUSPECTS, HEATMAP = build()
app = Flask(__name__)


def reply(data, status=200):
    """Every JSON response carries the handover reference."""
    return jsonify({"handover_ref": REF, **data}), status


@app.get("/api/summary")
def summary():
    return reply(SUMMARY)


@app.get("/api/incidents")
def incidents():
    return reply({"incidents": INCIDENTS})


@app.get("/api/suspects")
def suspects():
    return reply({"suspects": SUSPECTS})


@app.get("/api/heatmap")
def heatmap():
    return reply(HEATMAP)


@app.errorhandler(404)
def not_found(error):
    return reply({"error": "not found"}, 404)


@app.get("/")
def page():
    return PAGE


PAGE = """<!doctype html>
<meta charset="utf-8"><title>Night Shift Handover</title>
<style>
body{font:14px sans-serif;margin:20px}
table{border-collapse:collapse;margin-bottom:24px}
td,th{border:1px solid #ccc;padding:4px 8px;text-align:left}
.wrap{overflow:auto;max-height:600px;border:1px solid #ccc}
</style>
<h1>Night Shift Handover</h1>
<p id="summary"></p>
<h2>Incidents (times in UTC)</h2><table id="incidents"></table>
<h2>Sleeping-cell suspects</h2><table id="suspects"></table>
<h2>All cells over 48 hours</h2>
<p>Red: down. Purple: sleeping. Grey: missing. Green: darker means busier.
Hover for cell and time.</p>
<p id="hover">&nbsp;</p>
<div class="wrap"><canvas id="map"></canvas></div>
<script>
const get = url => fetch(url).then(r => r.json());
function table(id, rows) {
  const el = document.getElementById(id);
  if (!rows.length) { el.textContent = "None"; return; }
  const keys = Object.keys(rows[0]);
  [keys, ...rows.map(r => keys.map(k => r[k]))].forEach((values, n) => {
    const tr = el.insertRow();
    values.forEach(v => {
      const c = document.createElement(n ? "td" : "th");
      c.textContent = Array.isArray(v) ? v.join(", ") : v ?? "";
      tr.appendChild(c);
    });
  });
}
get("/api/summary").then(d => document.getElementById("summary").textContent =
  `Traffic ${d.total_traffic_gb} GB | Unplanned ${d.unplanned_incidents} | ` +
  `Planned ${d.planned_incidents} | Mean PRB ${d.mean_prb_percent}% | ` +
  `Sleeping cells ${d.sleeping_cells.length}`);
get("/api/incidents").then(d => table("incidents", d.incidents));
get("/api/suspects").then(d => table("suspects", d.suspects));
get("/api/heatmap").then(d => {
  const names = Object.keys(d.cells), map = document.getElementById("map");
  const W = 2, H = 4, ctx = map.getContext("2d");
  map.width = 576 * W; map.height = names.length * H;
  const color = c => c === "x" ? "#d00" : c === "z" ? "#80c" :
    c === "." ? "#bbb" : `hsl(130,50%,${85 - c * 6}%)`;
  names.forEach((name, y) => [...d.cells[name]].forEach((c, x) => {
    ctx.fillStyle = color(c);
    ctx.fillRect(x * W, y * H, W, H);
  }));
  map.onmousemove = e => {
    const x = Math.floor(e.offsetX / W), y = Math.floor(e.offsetY / H);
    if (!names[y] || x > 575) return;
    const t = new Date(Date.parse(d.start) + x * 300000).toISOString();
    document.getElementById("hover").textContent =
      `${names[y]}  ${t.slice(0, 16).replace("T", " ")} UTC`;
  };
});
</script>
"""

if __name__ == "__main__":
    app.run(port=5000)