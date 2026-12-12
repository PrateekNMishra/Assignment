import pandas as pd
from decimal import Decimal, ROUND_HALF_UP
import logging
import os

log = logging.getLogger("pipeline.clean")

def clean_and_validate_data(file_path, data_dir):
    log.info("Cleaning process start for %s", file_path)
    stats = {}
    try:
        stats_dir = os.path.join(data_dir, "stats")
        clean_dir = os.path.join(data_dir, "clean")
        os.makedirs(stats_dir, exist_ok=True)
        os.makedirs(clean_dir, exist_ok=True)

        log.info("Clean and stats directories ready")
    except Exception:
        log.exception("Failed to create clean/stats directories")
        raise
    ##### Load Data #####
    try:
        log.info("Raw Load data Reading")
        df = pd.read_csv(file_path, dtype=str, keep_default_na=False)
        df = df.rename(columns={"Customer ID": "CustomerID"})
        df["row_number"] = df.index + 2
        stats["rows_loaded"] = len(df)    
        df["Quantity"] = df["Quantity"].astype(int)
        df["Price"] = df["Price"].map(lambda s: Decimal(s))         
        df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"], format="%Y-%m-%d %H:%M:%S")
        log.info("Rows loaded: %s", f"{len(df):,}")
    except Exception as e:
        log.exception("Cleaning FAILED in this step")
        raise
    ##### Exact duplicates #####
    try:
        log.info("Duplicates Extraction Start")
        data_cols = [c for c in df.columns if c != "row_number"]
        duplicated_rows = df.duplicated(subset=data_cols, keep="first")
        duplicates = df[duplicated_rows].assign(reject_reason="duplicated_rows")
        duplicate_file_path = f"{data_dir}/stats/audit_removed_duplicates.csv"
        duplicates.to_csv(duplicate_file_path, index=False)
        df = df[~duplicated_rows.values].copy()
        stats["duplicates_removed"] = int(duplicated_rows.sum())
        log.info("Exact duplicates removed: %s (audit: %s)", stats["duplicates_removed"], duplicate_file_path)
    except Exception as e:
        log.exception("Cleaning FAILED in this step")
        raise
    ##### Cancellations vs Stock write-offs #####
    try:
        log.info("Cancellations vs Stock write-offs Start")
        df["is_cancellation"] = df["Invoice"].str.strip().str.upper().str.startswith("C")
        df["is_stock_writeoff"] = (df["Quantity"] < 0) & ~df["is_cancellation"]
        stats["cancellation_rows"] = int(df.is_cancellation.sum())
        stats["cancellation_with_negative_qty"] = int((df.is_cancellation & (df.Quantity < 0)).sum())
        stats["cancellation_with_positive_qty"] = int((df.is_cancellation & (df.Quantity > 0)).sum())
        stats["stock_writeoff_rows"] = int(df.is_stock_writeoff.sum())
        stats["negative_qty_total"] = int((df.Quantity < 0).sum())
    except Exception as e:
        log.exception("Cleaning FAILED in this step")
        raise
    ##### Blank Customer Id #####
    try:
        log.info("Blank Customer Id Identification Start")
        cid = (df["CustomerID"].astype("string").fillna("").str.strip().str.replace(r"\.0$", "", regex=True))
        df["is_identified_customer"] = cid != ""
        df["customer_id"] = cid.where(df.is_identified_customer, "Not Identified Customer")
        stats["not_identified_customer_rows"] = int((~df.is_identified_customer).sum())
        df = df.drop(columns="CustomerID")
    except Exception as e:
        log.info(f"Found Error in Blank Customer Id Identification, Error :-{e}")

    ##### Non-Product Codes #####
    try:
        log.info("Non-Product Codes Process Start")
        npc = pd.read_csv(f"{data_dir}/reference/non_product_codes.csv", dtype=str)
        npc["npc_stock_code"] = npc["stock_code"].str.strip().str.upper()
        npc = npc.drop_duplicates("npc_stock_code")
        df["stock_code_clean"] = df["StockCode"].str.strip().str.upper()
        df["non_product_reason"] = df["stock_code_clean"].map(npc.set_index("npc_stock_code")["reason"])
        df["is_non_product"] = df["non_product_reason"].notna()
        stats["non_product_rows"] = int(df.is_non_product.sum())
    except Exception as e:
        log.info(f"Found Error in Non-Product Codes Process, Error :-{e}")

    ##### Odd Prices #####
    try:
        log.info("Price Identification Start")
        neg = df["Price"] < 0
        rej_price = df[neg].assign(reject_reason="negative price")
        rej_price_file_path = f"{data_dir}/stats/rejects_negative_price.csv"
        rej_price.to_csv(rej_price_file_path, index=False)
        stats["negative_price_rejected"] = int(neg.sum())
        df = df[~neg].copy()
        df["is_free_sample"] = df["Price"] == 0
        stats["zero_price_rows"] = int(df.is_free_sample.sum())
    except Exception as e:
        log.info(f"Found Error in Price Identification, Error :-{e}")

    log.info("Negative-price rows rejected: %s (file: %s)", stats["negative_price_rejected"], rej_price_file_path)
    ##### Line total (gross_gbp = Quantity × Price) #####
    df["gross_raw"] = [Decimal(q) * p for q, p in zip(df["Quantity"], df["Price"])]

    ##### Convert to US dollars #####
    try:
        log.info("Convert to dollars Start")
        forex_rate_df = pd.read_csv(f"{data_dir}/reference/fx_rates_gbp_usd.csv", dtype=str)
        #forex_rate_df = forex_rate_df[(forex_rate_df.from_currency == "GBP") & (forex_rate_df.to_currency == "USD")]
        forex_rate_df["fx_rate_date"] = pd.to_datetime(forex_rate_df["rate_date"])
        forex_rate_df = forex_rate_df.sort_values("fx_rate_date")[["fx_rate_date", "rate"]]
        df["invoice_day"] = df["InvoiceDate"].dt.normalize()
        df = df.sort_values("invoice_day", kind="stable")
        df = pd.merge_asof(df, forex_rate_df, left_on="invoice_day", right_on="fx_rate_date", direction="backward")
        df["fx_rate"] = df["rate"].map(lambda s: Decimal(s))
        stats["rows_using_earlier_rate_date"] = int((df.fx_rate_date != df.invoice_day).sum())
        stats["weekend_rows"] = int((df.invoice_day.dt.dayofweek >= 5).sum())

    ##### Round only at the very end #####
        df["gross_usd_raw"] = df["gross_raw"] * df["fx_rate"]
        df["gross_gbp"] = df["gross_raw"]         
        df["gross_usd"] = df["gross_usd_raw"]     
    except Exception as e:
        log.info(f"Found Error in Convert to dollars, Error :-{e}")
    
    ##### Country / Region #####
    try:
        log.info("Country / Region mapping Start")
        cr = pd.read_csv(f"{data_dir}/reference/country_region.csv", dtype=str)
        cr = cr.rename(columns={"country_raw": "Country"})
        df = df.merge(cr, on="Country", how="left", validate="m:1")
        df["is_unknown_country"] = df["country_name"] == "Unknown"
        stats["unknown_country_rows"] = int(df.is_unknown_country.sum())
    except Exception as e:
        log.info(f"Found Error in Country / Region mapping, Error :-{e}")
    
    ##### Final Cleaning and Validation #####
    try:
        log.info("Final Cleaning and Validation Start")
        df["is_product_revenue"] = ~df.is_non_product & ~df.is_free_sample & ~df.is_stock_writeoff
        df = df.reset_index(drop=True)
        final_cols = ["row_number", "Invoice", "StockCode", "stock_code_clean", "Description", "Quantity", "InvoiceDate",
                    "Price", "customer_id", "Country", "country_name", "region",
                    "gross_gbp", "fx_rate", "fx_rate_date", "gross_usd",
                    "is_cancellation", "is_stock_writeoff", "is_identified_customer", "is_non_product",
                    "non_product_reason", "is_free_sample", "is_unknown_country", "is_product_revenue"]
        final_df = df[final_cols].copy()
        final_df["fx_rate_date"] = final_df["fx_rate_date"].dt.date
        for c in ("Price", "gross_gbp", "fx_rate", "gross_usd"):
            final_df[c] = final_df[c].map(lambda x: format(x, "f"))
        if len(final_df) == stats["rows_loaded"] - stats["duplicates_removed"] - stats["negative_price_rejected"]:
            clean_file_path = f"{data_dir}/clean/retail_clean.csv"
            final_df.to_csv(clean_file_path, index=False)

            rev = df[df.is_product_revenue]
            stats["rows_final"] = len(final_df)
            stats["not_identified_customer_rows_kept"] = int((~df.is_identified_customer).sum())
            stats["product_revenue_rows"] = len(rev)
            stats["product_revenue_gbp"] = str(sum(rev.gross_raw).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
            stats["product_revenue_usd"] = str(sum(rev.gross_usd_raw).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

            stats["distinct_identified_customers"] = int(df.loc[df.is_identified_customer, "customer_id"].nunique())
            stats["writeoff_rows_with_price_gt_0"] = int((df.is_stock_writeoff & ~df.is_free_sample).sum())
            pd.Series(stats).to_csv(f"{data_dir}/stats/cleaning_summary.csv", header=["value"])

            log.info("Clean file written: %s", clean_file_path)
            for k, v in stats.items():
                log.info("  stat %-34s = %s", k, v)
        else:
            raise ValueError(
                f"Row count mismatch: final={len(final_df)}, "
                f"expected={stats['rows_loaded'] - stats['duplicates_removed'] - stats['negative_price_rejected']}"
            )
        return clean_file_path   
    except Exception as e:
        log.info(f"Found Error in Final Cleaning and Validation, Error :-{e}")
 