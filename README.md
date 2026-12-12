# Retail Sales Pipeline

This is my solution to the Data Engineering Assessment. It takes the Online Retail II data, cleans it with the
eight rules from the brief, loads it into a small star schema and serves it through a FastAPI app.

One thing I did differently: the brief says MySQL, but I used **SQLite** because it needs no server and is
easy to run on any machine. The table design is the same, and the code can talk to MySQL too (see "Using MySQL" below).
I only ran it end to end on SQLite.

## What is in the folder

```
pipeline/    ETL code: extract.py, clean.py, load.py, run.py
api/         FastAPI app (main.py)
database/    schema.sql (the CREATE TABLE statements) and retail.db (created when the pipeline runs)
data/        input/ (source file), reference/ (the 3 CSVs from the brief), raw/, clean/, stats/ (created by the pipeline)
tests/       unit tests for R2 and R7
log/         one log file per run
config.env   settings (file paths, database, API port)
```

## Setup

You need Python 3.10 or newer.

```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

Then put the files in place:

- the dataset as `data/input/online_retail_II.csv`
- the three reference CSVs (`fx_rates_gbp_usd.csv`, `country_region.csv`, `non_product_codes.csv`) in `data/reference/`

## Running the pipeline

Everything runs from one command, from the project root:

```powershell
python -m pipeline.run
```

This reads the file, cleans it, loads the database and then starts the API on http://127.0.0.1:8000
(interactive docs at http://127.0.0.1:8000/docs).

Other ways to run it:

```powershell
python -m pipeline.run --skip-api     # only the ETL, don't start the API
python -m pipeline.run --api-only     # only start the API on the existing database
python -m pipeline.run --force        # run the ETL again from scratch
```

What the steps do:

1. **Extract**: reads the file exactly as it arrives (everything as text), saves a copy in `data/raw/` as the audit
   trail, then moves the source file into `data/input/archive/`.
2. **Clean**: applies R1 to R8 in order and writes `data/clean/retail_clean.csv`. The rows I removed are saved in
   `data/stats/` and counts go to `data/stats/cleaning_summary.csv`.
3. **Load**: drops and recreates all tables from `database/schema.sql`, then fills them.

**Running it twice:** the tables are dropped and rebuilt every time, so row counts never double. Because the source
file is moved to `archive/` after the first run, a normal second run skips the ETL and just starts the API.
If you want to rebuild the database, use `--force`.

## The API

| Endpoint | What it returns |
|---|---|
| `GET /health` | OK, and whether the database connection works |
| `GET /customers/{customer_id}/summary` | country, region, first and last order date, invoices, total spend in GBP and USD |
| `GET /products/top?month=YYYY-MM&limit=10` | best products of that month by USD revenue |
| `GET /kpis/monthly?start=YYYY-MM&end=YYYY-MM&region=` | per month: invoices, units, revenue in GBP and USD (`region` is optional) |
| `GET /data-quality/summary` | number of logged issues per rule |

Bad input is handled: an unknown customer gives 404, a wrongly formatted month gives 422, and `limit` can be 1 to 100.
All the summing is done in SQL, not in Python.

Example calls (in PowerShell use `curl.exe`, plain `curl` is a different command there):

```powershell
curl.exe http://127.0.0.1:8000/health
curl.exe http://127.0.0.1:8000/customers/12347/summary
curl.exe "http://127.0.0.1:8000/products/top?month=2011-03&limit=5"
curl.exe "http://127.0.0.1:8000/kpis/monthly?start=2010-12&end=2010-12"
curl.exe http://127.0.0.1:8000/data-quality/summary
```

## Tests

I wrote unit tests for R2 (cancellations vs negative quantity) and R7 (FX rate for weekends). They run the real
cleaning code on a few made-up rows, so no database is needed:

```powershell
python tests/test_r2_r7.py
```

You should see `9 passed, 0 failed`.

## Where to find the rest

- `ASSUMPTIONS.md`: every decision I made where the rules were not exact, listed by rule number
- `RESULTS.md`: the numbers asked for in the brief
- `database/schema.sql`: the CREATE TABLE statements

## Using MySQL

Create an empty database called `retail`, then change this line in `config.env`:

```
DATABASE_URL=mysql+pymysql://user:password@localhost:3306/retail
```

I did not test this, so I can't promise it works without small fixes.

## Troubleshooting

- `ModuleNotFoundError: pipeline`: run the commands from the project root, not from inside a sub-folder.
- The API shows empty data or old numbers: run `python -m pipeline.run --force`.
- `FileNotFoundError` for the source file: check the file is at `data/input/online_retail_II.csv`.
- Port already in use: change `API_PORT` in `config.env`.

## AI tools

[WRITE THIS YOURSELF: which AI tool you used and for what, for example "I used ... to help with ... and to review my code".]
I have read all the code and can explain it.

## What I would do next

- Save the raw rows in `stg_*` tables inside the database too (right now the audit trail is only the files in `data/raw/`).
- Add tests for the API endpoints, and tests for R3 to R6.
- Run and test everything on a real MySQL server.