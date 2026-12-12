import logging
import os
import re
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text

log = logging.getLogger("pipeline.load")
ROOT = Path(__file__).resolve().parent.parent
PLACEHOLDER_CUSTOMER = "Not Identified Customer"
MONEY_COLS = ["Price", "gross_gbp", "fx_rate", "gross_usd"]


def _create_schema(eng, is_sqlite: bool) -> None:
    ddl = (ROOT / "database" / "schema.sql").read_text(encoding="utf-8")
    ddl = re.sub(r"--[^\n]*", "", ddl)                       # drop comments
    statements = [s.strip() for s in ddl.split(";") if s.strip()]
    if is_sqlite:                                            # SQLite has no CREATE DATABASE / USE
        statements = [s for s in statements if not re.match(r"(CREATE DATABASE|USE)\b", s, re.I)]
    with eng.begin() as c:
        for stmt in statements:
            c.execute(text(stmt))


##### Data quality log #####
def _issue_frame(rule_code, rule_name, action, source_row, invoice_no, stock_code, detail) -> pd.DataFrame:
    return pd.DataFrame({"rule_code": rule_code, "rule_name": rule_name, "action": action,
                         "source_row": source_row.values, "invoice_no": invoice_no.values,
                         "stock_code": stock_code.values,
                         "detail": detail.values if hasattr(detail, "values") else detail})


def build_issues(df: pd.DataFrame, stats_dir) -> pd.DataFrame:
    """Every row that was rejected, corrected or flagged, with rule and reason."""
    parts = []

    dup_path = Path(stats_dir) / "audit_removed_duplicates.csv"
    if dup_path.exists():
        d = pd.read_csv(dup_path, dtype=str, keep_default_na=False)
        parts.append(_issue_frame("R1", "duplicate_row", "rejected", pd.to_numeric(d["row_number"]),
                                  d["Invoice"], d["StockCode"].str.strip().str.upper(),
                                  "Exact duplicate of an earlier row, removed"))
    else:
        log.warning("Audit file not found: %s", dup_path)

    neg_path = Path(stats_dir) / "rejects_negative_price.csv"
    if neg_path.exists():
        n = pd.read_csv(neg_path, dtype=str, keep_default_na=False)
        detail = ("Negative price " + n["Price"] + " (qty " + n["Quantity"] + ", '"
                  + n["Description"] + "'), rejected").str.slice(0, 255)
        parts.append(_issue_frame("R5", "negative_price", "rejected", pd.to_numeric(n["row_number"]),
                                  n["Invoice"], n["StockCode"].str.strip().str.upper(), detail))
    else:
        log.warning("Audit file not found: %s", neg_path)

    def add(mask, rule_code, rule_name, action, detail):
        if mask.any():
            parts.append(_issue_frame(rule_code, rule_name, action, df.source_row[mask], df.Invoice[mask],
                                      df.stock_code_clean[mask],
                                      detail[mask] if isinstance(detail, pd.Series) else detail))

    add(df.is_cancellation, "R2", "cancellation_line", "flagged",
        "Invoice number starts with C (cancellation)")
    add(df.is_stock_writeoff, "R2", "stock_writeoff", "flagged",
        "Negative quantity on a normal invoice (stock write-off), excluded from revenue")
    add(~df.is_identified_customer, "R3", "missing_customer_id", "corrected",
        "Blank Customer ID, assigned to placeholder 'Not Identified Customer'")
    add(df.is_non_product, "R4", "non_product_item", "flagged",
        df.non_product_reason.fillna("non product").str.slice(0, 255))
    add(df.is_free_sample, "R5", "free_sample_zero_price", "flagged",
        "Price is zero (free sample), kept but not counted as revenue")
    fx_day = pd.to_datetime(df.fx_rate_date).dt.normalize()
    inv_day = pd.to_datetime(df.InvoiceDate).dt.normalize()
    add(fx_day != inv_day, "R7", "fx_rate_from_earlier_date", "corrected",
        "No FX rate on invoice date, used most recent earlier rate dated " + df.fx_rate_date.astype(str))
    add(df.is_unknown_country, "R8", "unknown_country", "corrected",
        "Country '" + df.Country.astype(str) + "' kept as Unknown")

    dq = pd.concat(parts, ignore_index=True)
    dq = dq.sort_values(["rule_code", "source_row"], kind="stable").reset_index(drop=True)
    dq.insert(0, "issue_id", range(1, len(dq) + 1))
    return dq


##### Dimensions + fact #####
def build_frames(df: pd.DataFrame, stats_dir) -> dict:
    """df = the clean CSV read with money columns as text. Returns one DataFrame per table."""
    ts = pd.to_datetime(df["InvoiceDate"])
    df = df.copy()
    df["source_row"] = df["row_number"]

    country = df[["country_name", "region"]].drop_duplicates("country_name").reset_index(drop=True)
    country.insert(0, "country_key", range(1, len(country) + 1))
    cmap = dict(zip(country.country_name, country.country_key))

    cc = df.groupby("customer_id").country_name.agg(lambda s: s.mode().iat[0]).reset_index()
    customer = pd.DataFrame({
        "customer_key": range(1, len(cc) + 1), "customer_id": cc.customer_id,
        "country_key": cc.country_name.map(cmap),
        "is_identified": (cc.customer_id != PLACEHOLDER_CUSTOMER).astype(int)})
    kmap = dict(zip(customer.customer_id, customer.customer_key))

    prod = df.groupby("stock_code_clean").agg(
        description=("Description", lambda s: s.dropna().str.strip().mode().iat[0] if s.notna().any() else None),
        is_non_product=("is_non_product", "max")).reset_index()
    prod["description"] = prod["description"].str.slice(0, 100)
    prod.insert(0, "product_key", range(1, len(prod) + 1))
    prod["is_non_product"] = prod.is_non_product.astype(int)
    prod = prod.rename(columns={"stock_code_clean": "stock_code"})
    pmap = dict(zip(prod.stock_code, prod.product_key))

    d = pd.Series(ts.dt.normalize().unique()).sort_values()
    dim_date = pd.DataFrame({"date_key": d.dt.strftime("%Y%m%d").astype(int), "full_date": d.dt.date,
                             "year": d.dt.year, "month": d.dt.month, "month_ym": d.dt.strftime("%Y-%m")})

    fact = pd.DataFrame({
        "line_id": range(1, len(df) + 1), "source_row": df.source_row, "invoice_no": df.Invoice,
        "date_key": ts.dt.strftime("%Y%m%d").astype(int), "invoice_ts": ts,
        "customer_key": df.customer_id.map(kmap), "product_key": df.stock_code_clean.map(pmap),
        "country_key": df.country_name.map(cmap), "quantity": df.Quantity,
        "unit_price_gbp": df.Price, "gross_gbp": df.gross_gbp, "fx_rate": df.fx_rate,
        "fx_rate_date": pd.to_datetime(df.fx_rate_date).dt.date, "gross_usd": df.gross_usd,
        "is_cancellation": df.is_cancellation.astype(int), "is_stock_writeoff": df.is_stock_writeoff.astype(int),
        "is_free_sample": df.is_free_sample.astype(int), "is_product_revenue": df.is_product_revenue.astype(int)})

    key_cols = ["customer_key", "product_key", "country_key", "date_key"]
    if fact[key_cols].isna().any().any():
        raise ValueError("Fact rows without a dimension key - check the clean file")

    return {"dim_country": country, "dim_customer": customer, "dim_product": prod, "dim_date": dim_date,
            "fact_invoice_line": fact, "data_quality_issue": build_issues(df, stats_dir)}


def load_to_mysql(clean_file_path, stats_dir) -> None:
    """Name kept for run.py. Works for MySQL and SQLite depending on DATABASE_URL."""
    url = os.getenv("DATABASE_URL", "sqlite:///database/retail.db")
    is_sqlite = url.startswith("sqlite")
    if is_sqlite:  # relative sqlite path -> relative to the project root, not the cwd
        p = url.replace("sqlite:///", "", 1)
        if not os.path.isabs(p):
            url = f"sqlite:///{ROOT / p}"
            (ROOT / p).parent.mkdir(parents=True, exist_ok=True)
    eng = create_engine(url)
    log.info("Loading into %s", url.split("@")[-1])

    _create_schema(eng, is_sqlite)

    dtypes = {"customer_id": str, "Invoice": str, "StockCode": str, "stock_code_clean": str}
    dtypes.update({c: str for c in MONEY_COLS})      # money stays text -> never a float on the way in
    df = pd.read_csv(clean_file_path, dtype=dtypes)
    frames = build_frames(df, stats_dir)

    for name, frame in frames.items():
        frame.to_sql(name, eng, if_exists="append", index=False,
                     chunksize=20000 if is_sqlite else 5000, method=None if is_sqlite else "multi")
        log.info("%s: %s rows", name, f"{len(frame):,}")
