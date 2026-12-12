import os
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import RedirectResponse
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / "config.env")

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///database/retail.db")
if DATABASE_URL.startswith("sqlite:///") and not os.path.isabs(DATABASE_URL[10:]):
    DATABASE_URL = f"sqlite:///{ROOT / DATABASE_URL[10:]}"  

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
app = FastAPI(title="Retail API")

YM = r"^\d{4}-(0[1-9]|1[0-2])$"       
PLACEHOLDER = "Not Identified Customer"


def q(sql, **params):
    with engine.connect() as c:
        return c.execute(text(sql), params).mappings().all()


# All grouping/summing happens in SQL. Money is stored unrounded, so ROUND(...) is applied
# once, on the final sum (R6: round only at the very end).
SQL_CUSTOMER = """
    SELECT c.customer_id, co.country_name AS country, co.region,
           MIN(CASE WHEN f.is_cancellation = 0 THEN d.full_date END) AS first_order_date,
           MAX(CASE WHEN f.is_cancellation = 0 THEN d.full_date END) AS last_order_date,
           COUNT(DISTINCT CASE WHEN f.is_cancellation = 0 THEN f.invoice_no END) AS invoices,
           ROUND(SUM(CASE WHEN f.is_product_revenue = 1 THEN f.gross_gbp ELSE 0 END), 2) AS total_gbp,
           ROUND(SUM(CASE WHEN f.is_product_revenue = 1 THEN f.gross_usd ELSE 0 END), 2) AS total_usd
    FROM dim_customer c
    JOIN dim_country co ON co.country_key = c.country_key
    JOIN fact_invoice_line f ON f.customer_key = c.customer_key
    JOIN dim_date d ON d.date_key = f.date_key
    WHERE c.customer_id = :cid AND c.is_identified = 1
    GROUP BY c.customer_id, co.country_name, co.region"""

SQL_TOP_PRODUCTS = """
    SELECT p.stock_code, p.description,
           ROUND(SUM(f.gross_usd), 2) AS revenue_usd, SUM(f.quantity) AS units
    FROM fact_invoice_line f
    JOIN dim_date d    ON d.date_key = f.date_key
    JOIN dim_product p ON p.product_key = f.product_key
    WHERE d.month_ym = :m AND f.is_product_revenue = 1
    GROUP BY p.stock_code, p.description
    ORDER BY SUM(f.gross_usd) DESC, p.stock_code
    LIMIT :lim"""

SQL_MONTHLY = """
    SELECT d.month_ym AS month,
           COUNT(DISTINCT CASE WHEN f.is_cancellation = 0 THEN f.invoice_no END) AS invoices,
           SUM(f.quantity) AS units_sold,
           ROUND(SUM(f.gross_gbp), 2) AS revenue_gbp,
           ROUND(SUM(f.gross_usd), 2) AS revenue_usd
    FROM fact_invoice_line f
    JOIN dim_date d     ON d.date_key = f.date_key
    JOIN dim_country co ON co.country_key = f.country_key
    WHERE d.month_ym BETWEEN :s AND :e AND f.is_product_revenue = 1
      AND (:region IS NULL OR co.region = :region)
    GROUP BY d.month_ym ORDER BY d.month_ym"""

SQL_DQ = """
    SELECT rule_code, rule_name, action, COUNT(*) AS issues
    FROM data_quality_issue
    GROUP BY rule_code, rule_name, action
    ORDER BY rule_code, rule_name"""


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/docs")


@app.get("/health")
def health():
    try:
        q("SELECT 1")
        return {"status": "OK", "database": "connected"}
    except Exception:
        return {"status": "OK", "database": "unreachable"}


@app.get("/customers/{customer_id}/summary")
def customer_summary(customer_id: str):
    cid = customer_id.strip()
    rows = q(SQL_CUSTOMER, cid=cid)            
    if not rows:
        raise HTTPException(404, f"Customer {cid} not found")
    r = dict(rows[0])
    for k in ("first_order_date", "last_order_date"):
        r[k] = str(r[k]) if r[k] is not None else None
    r["invoices"] = int(r["invoices"])
    r["total_gbp"], r["total_usd"] = float(r["total_gbp"]), float(r["total_usd"])
    return r


@app.get("/products/top")
def top_products(month: str = Query(..., pattern=YM), limit: int = Query(10, ge=1, le=100)):
    rows = q(SQL_TOP_PRODUCTS, m=month, lim=limit)
    return {"month": month, "limit": limit,
            "products": [{"stock_code": r["stock_code"], "description": r["description"],
                          "revenue_usd": float(r["revenue_usd"]), "units": int(r["units"])} for r in rows]}


@app.get("/kpis/monthly")
def monthly_kpis(start: str = Query(..., pattern=YM), end: str = Query(..., pattern=YM),
                 region: Optional[str] = None):
    if start > end:
        raise HTTPException(422, "start must be <= end")
    region = (region or "").strip() or None    # "?region=" (empty) means no region filter
    rows = q(SQL_MONTHLY, s=start, e=end, region=region)
    return [{"month": r["month"], "invoices": int(r["invoices"]), "units_sold": int(r["units_sold"]),
             "revenue_gbp": float(r["revenue_gbp"]), "revenue_usd": float(r["revenue_usd"])} for r in rows]


@app.get("/data-quality/summary")
def dq_summary():
    rows = q(SQL_DQ)
    return {"total_issues": sum(int(r["issues"]) for r in rows),
            "by_rule": [{"rule_code": r["rule_code"], "rule_name": r["rule_name"],
                         "action": r["action"], "issues": int(r["issues"])} for r in rows]}