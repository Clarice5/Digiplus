"""Stream kpi_5min.csv into SQLite using several worker processes.
Usage: python pipeline_workers.py --workers 4
"""
import argparse, csv, os, sqlite3, time, zlib
from datetime import datetime
from multiprocessing import Process, Queue

COLS = ["cell_id", "ts", "ingest_seq", "dl_bytes_total", "prb_util",
        "rrc_conn", "drop_calls", "call_attempts", "avail_sec"]
BATCH = 2000

SCHEMA = """CREATE TABLE IF NOT EXISTS kpi (
    cell_id TEXT, ts TEXT, ingest_seq INTEGER, dl_bytes_total INTEGER,
    prb_util REAL, rrc_conn INTEGER, drop_calls INTEGER,
    call_attempts INTEGER, avail_sec INTEGER,
    PRIMARY KEY (cell_id, ts))"""

# Insert; on a duplicate (cell, ts) keep the row with the higher ingest_seq.
# This also makes late and out-of-order rows safe: arrival order does not matter.
UPSERT = (f"INSERT INTO kpi ({','.join(COLS)}) VALUES ({','.join('?' * len(COLS))}) "
          "ON CONFLICT(cell_id, ts) DO UPDATE SET "
          + ",".join(f"{c}=excluded.{c}" for c in COLS[2:])
          + " WHERE excluded.ingest_seq > kpi.ingest_seq")


def worker(queue, shard):
    db = sqlite3.connect(shard)
    db.execute("PRAGMA cache_size=-200000")  # up to about 200 MB per worker
    db.execute(SCHEMA)
    while True:
        batch = queue.get()
        if batch is None:
            break
        # empty CSV fields become NULL
        db.executemany(UPSERT, [[v if v != "" else None for v in row] for row in batch])
        db.commit()
    db.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--input", default="kpi_5min.csv")
    ap.add_argument("--db", default="network.db")
    args = ap.parse_args()
    start = time.perf_counter()

    shards = [f"{args.db}.shard{i}" for i in range(args.workers)]
    for path in shards + [args.db]:
        if os.path.exists(path):
            os.remove(path)

    queues = [Queue(maxsize=10) for _ in shards]   # bounded: memory stays flat
    procs = [Process(target=worker, args=(q, s)) for q, s in zip(queues, shards)]
    for p in procs:
        p.start()

    buffers = [[] for _ in shards]
    rows, newest, max_lag = 0, None, 0.0
    with open(args.input, newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
        pick = [header.index(c) for c in COLS]
        for line in reader:                        # one row at a time
            row = [line[i] for i in pick]
            rows += 1
            # how far behind the newest timestamp seen is this row? (R2)
            ts = datetime.fromisoformat(row[1].replace("Z", "+00:00"))
            if newest is None or ts > newest:
                newest = ts
            max_lag = max(max_lag, (newest - ts).total_seconds() / 60)
            # same cell always goes to the same worker
            i = zlib.crc32(row[0].encode()) % args.workers
            buffers[i].append(row)
            if len(buffers[i]) >= BATCH:
                queues[i].put(buffers[i])
                buffers[i] = []

    for q, buf in zip(queues, buffers):
        if buf:
            q.put(buf)
        q.put(None)
    for p in procs:
        p.join()
        if p.exitcode != 0:
            raise SystemExit("A worker failed, see the error above")

    db = sqlite3.connect(args.db)
    db.execute(SCHEMA)
    for shard in shards:                           # cells never overlap between shards
        db.execute("ATTACH ? AS s", (shard,))
        db.execute("INSERT INTO kpi SELECT * FROM s.kpi")
        db.commit()
        db.execute("DETACH s")
    kept = db.execute("SELECT COUNT(*) FROM kpi").fetchone()[0]
    db.close()
    for shard in shards:
        os.remove(shard)

    secs = time.perf_counter() - start
    print(f"workers={args.workers} rows={rows} kept={kept} removed={rows - kept}")
    print(f"max lateness seen: {max_lag:.0f} min")
    print(f"time={secs:.2f}s rows/sec={rows / secs:,.0f}")


if __name__ == "__main__":
    main()