"""Sleeping cells: available on day 2, but almost no traffic when day 1 was busy.
Reads network.db; writes sleeping_suspects.csv.
"""
import csv, sqlite3
from datetime import datetime, timedelta

MIN_BASELINE = 20_000_000   # day 1 slot must carry at least 20 MB to count as busy
QUIET_RATIO = 0.05          # day 2 below 5% of the same slot on day 1
MIN_SLOTS = 6               # for at least 30 minutes in a row
STEP = timedelta(minutes=5)


def avg(values):
    values = [v for v in values if v is not None]
    return round(sum(values) / len(values), 3) if values else None


def load(db_path="network.db"):
    """cell -> {time: (volume, avail, prb, rrc, calls)}"""
    db = sqlite3.connect(db_path)
    cells, previous = {}, {}
    query = ("SELECT cell_id, ts, dl_bytes_total, avail_sec, prb_util, rrc_conn, "
             "call_attempts FROM kpi ORDER BY cell_id, ts")
    for cell, ts, counter, avail, prb, rrc, calls in db.execute(query):
        volume = 0
        if counter is not None:
            last = previous.get(cell)
            if last is not None:
                volume = counter - last if counter >= last else counter
            previous[cell] = counter
        t = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        cells.setdefault(cell, {})[t] = (volume, avail, prb, rrc, calls)
    db.close()
    return cells


def find(cells):
    day2 = min(min(s) for s in cells.values()) + timedelta(days=1)
    suspects = []

    def close(cell, run):
        if len(run) < MIN_SLOTS:
            return
        today = [r[1] for r in run]
        before = [r[2] for r in run]
        suspects.append({
            "cell_id": cell,
            "from": run[0][0].isoformat(),
            "to": (run[-1][0] + STEP).isoformat(),
            "minutes": len(run) * 5,
            "day1_mb": round(sum(r[0] for r in before) / 1e6, 1),
            "day2_mb": round(sum(r[0] for r in today) / 1e6, 1),
            # same cell on both days, so raw PRB can be compared without scaling
            "prb_day1": avg([r[2] for r in before]),
            "prb_day2": avg([r[2] for r in today]),
            "rrc_day1": avg([r[3] for r in before]),
            "rrc_day2": avg([r[3] for r in today]),
            "calls_day1": avg([r[4] for r in before]),
            "calls_day2": avg([r[4] for r in today]),
        })

    for cell, series in cells.items():
        run = []
        for t in sorted(x for x in series if x >= day2):
            now, base = series[t], series.get(t - timedelta(days=1))
            quiet = (base is not None and now[1] is not None and now[1] > 0
                     and base[0] >= MIN_BASELINE
                     and now[0] <= QUIET_RATIO * base[0])
            if run and (not quiet or t - run[-1][0] != STEP):
                close(cell, run)
                run = []
            if quiet:
                run.append((t, now, base))
        close(cell, run)
    return sorted(suspects, key=lambda s: -s["day1_mb"])


if __name__ == "__main__":
    found = find(load())
    print(f"{len(found)} suspect periods in {len({s['cell_id'] for s in found})} cells")
    for s in found[:20]:
        print(s["cell_id"], s["from"], "->", s["to"], f"{s['day1_mb']} MB -> {s['day2_mb']} MB")
    if found:
        with open("sleeping_suspects.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=found[0].keys())
            w.writeheader()
            w.writerows(found)