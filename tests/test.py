"""Unit tests for R2 (cancellations) and R7 (FX rate). Plain functions only: no classes, no assert.

How it works: each test runs your real pipeline.clean.clean_and_validate_data on a tiny CSV
and checks the result. Nothing in your code needs to change.

Run (from the project root):
    python tests/test_r2_r7.py            (no pytest needed)
    python -m pytest tests -q             (also works if pytest is installed)
"""
import shutil
import sys
import tempfile
import traceback
from functools import lru_cache
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent       # project root (folder that contains pipeline/)
sys.path.insert(0, str(ROOT))

from pipeline.clean import clean_and_validate_data  # noqa: E402

HEADER = "Invoice,StockCode,Description,Quantity,InvoiceDate,Price,Customer ID,Country\n"

# R2 test data: 4 invoices, each a different case
R2_ROWS = (
    "C489449,85048,X,-12,2010-01-04 10:00:00,2.5,12345,United Kingdom\n"     # C invoice + negative qty
    "489434,85048,X,-5,2010-01-04 10:00:00,0,,United Kingdom\n"              # normal invoice + negative qty
    "489435,85048,X,10,2010-01-04 10:00:00,2.5,12345,United Kingdom\n"       # normal sale
    "C496350,M,Manual,1,2010-01-04 10:00:00,373.57,12345,United Kingdom\n"   # C invoice + positive qty
)

# R7 test data: Friday, Saturday, Sunday, Monday, Tuesday (the FX file has no weekend rates)
R7_DAYS = ("2010-01-01", "2010-01-02", "2010-01-03", "2010-01-04", "2010-01-05")
R7_ROWS = "".join(
    f"10000{i},85048,X,1,{d} 23:30:00,2.0,12345,United Kingdom\n" for i, d in enumerate(R7_DAYS))


# ----------------------------- helpers -----------------------------

def check(condition, message):
    """Fail the test (raise an error) if the condition is False."""
    if not condition:
        raise ValueError(f"CHECK FAILED: {message}")


def check_equal(actual, expected, label):
    """Fail the test if actual != expected."""
    if actual != expected:
        raise ValueError(f"CHECK FAILED: {label}: expected {expected!r}, got {actual!r}")


@lru_cache(maxsize=None)
def run_cleaning(rows):
    """Write a tiny raw CSV, run the real cleaning step, return (clean_df, stats_series)."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        shutil.copytree(ROOT / "data" / "reference", tmp / "reference")
        raw = tmp / "raw.csv"
        raw.write_text(HEADER + rows)
        clean_and_validate_data(str(raw), str(tmp))
        clean = pd.read_csv(tmp / "clean" / "retail_clean.csv", dtype=str, keep_default_na=False)
        stats = pd.read_csv(tmp / "stats" / "cleaning_summary.csv", index_col=0)["value"]
    return clean, stats


def flags_of(invoice):
    """[is_cancellation, is_stock_writeoff] of one invoice in the R2 data."""
    clean, _ = run_cleaning(R2_ROWS)
    r = clean[clean["Invoice"] == invoice].iloc[0]
    return [r["is_cancellation"], r["is_stock_writeoff"]]


# ============================== R2: cancellations ==============================
# An invoice starting with C is a cancellation. A negative quantity on a normal invoice is a stock write-off.

def test_r2_counts_are_separate():
    _, stats = run_cleaning(R2_ROWS)
    check_equal(int(stats["cancellation_rows"]), 2, "cancellation_rows")
    check_equal(int(stats["stock_writeoff_rows"]), 1, "stock_writeoff_rows")
    check_equal(int(stats["cancellation_with_negative_qty"]), 1, "cancellation_with_negative_qty")
    check_equal(int(stats["cancellation_with_positive_qty"]), 1, "cancellation_with_positive_qty")


def test_r2_c_invoice_with_negative_qty_is_cancellation_not_writeoff():
    check_equal(flags_of("C489449"), ["True", "False"], "flags of C489449")


def test_r2_negative_qty_on_normal_invoice_is_writeoff_not_cancellation():
    check_equal(flags_of("489434"), ["False", "True"], "flags of 489434")


def test_r2_normal_sale_is_neither():
    check_equal(flags_of("489435"), ["False", "False"], "flags of 489435")


def test_r2_c_invoice_with_positive_qty_is_still_a_cancellation():
    check_equal(flags_of("C496350"), ["True", "False"], "flags of C496350")


# ============================== R7: FX rate ==============================
# Use the rate for the invoice date. If missing (weekend), use the most recent EARLIER rate, never a later one.

def test_r7_no_row_is_lost():
    clean, _ = run_cleaning(R7_ROWS)
    check_equal(len(clean), len(R7_DAYS), "row count after the FX step")    # a plain join loses weekend rows


def test_r7_rate_date_is_never_later_than_invoice_date():
    clean, _ = run_cleaning(R7_ROWS)
    for _, r in clean.iterrows():
        day = pd.to_datetime(r["InvoiceDate"]).normalize()
        used = pd.to_datetime(r["fx_rate_date"])
        check(used <= day, f"rate date {used.date()} is later than invoice date {day.date()}")


def test_r7_rate_and_date_match_the_latest_earlier_rate():
    clean, _ = run_cleaning(R7_ROWS)
    fx = pd.read_csv(ROOT / "data" / "reference" / "fx_rates_gbp_usd.csv", dtype=str)
    fx["rate_date"] = pd.to_datetime(fx["rate_date"])
    for _, r in clean.iterrows():
        day = pd.to_datetime(r["InvoiceDate"]).normalize()
        expected = fx[fx["rate_date"] <= day].sort_values("rate_date").iloc[-1]
        check_equal(pd.to_datetime(r["fx_rate_date"]), expected["rate_date"], f"rate date for {day.date()}")
        check_equal(r["fx_rate"], expected["rate"], f"rate for {day.date()}")


def test_r7_weekend_uses_earlier_rate_and_weekday_uses_same_day():
    clean, _ = run_cleaning(R7_ROWS)
    sat = clean[clean["InvoiceDate"].str.startswith("2010-01-02")].iloc[0]
    mon = clean[clean["InvoiceDate"].str.startswith("2010-01-04")].iloc[0]
    check(pd.to_datetime(sat["fx_rate_date"]) < pd.Timestamp("2010-01-02"), "Saturday must use an earlier rate")
    check_equal(pd.to_datetime(mon["fx_rate_date"]), pd.Timestamp("2010-01-04"), "Monday uses its own rate")


# ----------------------------- runner (so pytest is not needed) -----------------------------

def run_all():
    tests = sorted(n for n, f in globals().items() if n.startswith("test_") and callable(f))
    failed = 0
    for name in tests:
        try:
            globals()[name]()
            print("PASS ", name)
        except Exception:
            failed += 1
            print("FAIL ", name)
            print(traceback.format_exc())
    print(f"\n{len(tests) - failed} passed, {failed} failed")
    return failed


if __name__ == "__main__":
    sys.exit(1 if run_all() else 0)