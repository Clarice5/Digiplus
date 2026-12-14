PASTE-RECEIPT-HERE

# Night Shift Handover

Telecom KPI pipeline, incident and sleeping-cell detection, web console and JSON API.

## How to run

Needs Python 3. Put `kpi_5min.csv`, `cells.csv` and `maintenance.csv` in the project folder.

```
pip install -r requirements.txt
python pipeline_workers.py --workers 4
python analyze.py
python sleeping.py
python app.py
```

Open http://127.0.0.1:5000. The API routes are `/api/summary`, `/api/incidents`, `/api/suspects` and `/api/heatmap`. Every JSON response includes `handover_ref`.

## What was wrong in the data dictionary

The PRB description does not match CHARLIE's data. CHARLIE reports a ratio (0 to 1), while ALPHA and BRAVO report a percentage (0 to 100). CHARLIE values are multiplied by 100.

## Sleeping-cell method

Each day 2 slot is compared with the same time on day 1. A cell is a suspect when it reports itself available, day 1 traffic was at least 20 MB, and day 2 traffic is 5% of that or less, for at least 30 minutes.

## What I cut

- The sleeping-cell check has only one earlier day to compare with.
- Maintenance and decommission checks on suspects are a separate step (`answers.py`).
- The map does not mark maintenance windows.
- No automated tests.

## Throughput

Median of 3 runs on 278,811 rows.

| Workers | Rows per second |
|---|---|
| 1 | 13,344 |
| 4 | 71,612 |
## Change request

After running pipeline_workers.py, run: python apply_late.py (needs kpi_late.csv). It upserts only the late rows, so the main feed is not re-read. An incident now needs 3 down intervals in a row, not 2.
