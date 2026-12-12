# Assumptions

Every place where the brief did not say exactly what to do, I made a choice. They are listed by rule number.

Some things that apply to everything:

- I read the whole file as text first, so pandas cannot quietly change a value (for example a customer id turning
  into a float).
- Money is `Decimal` in Python and `DECIMAL` in the database, never float.
- I never delete a row silently. Every removed or changed row is written to a file in `data/stats/` and logged in
  the `data_quality_issue` table.
- Rules are applied in order R1 to R8, so counts from R2 onwards are after duplicates are removed.
- In the files, "source row" is the line number in the raw file (the header is line 1).

## R1 - Exact duplicates

- A duplicate means all 8 original columns are identical, including Description and the timestamp.
- I keep the first copy and remove the later ones. That was 34,335 rows.
- Removed rows are saved in `data/stats/audit_removed_duplicates.csv` and logged as "rejected".

## R2 - Cancellations and stock write-offs

- Cancellation: the invoice number starts with `C` (I ignore spaces and upper/lower case).
- Stock write-off: quantity is below zero on an invoice that does **not** start with `C`.
- I flag the two separately (`is_cancellation` and `is_stock_writeoff`) and count them separately: 19,104 and 3,393.
- I checked the data before assuming. A negative quantity alone is never treated as a cancellation. Also, one
  cancellation line (C496350) has a positive quantity. I kept it as a cancellation, because the brief says the
  invoice number decides.
- The 3,393 write-off lines all have price 0, so they would not add revenue anyway. They are still excluded
  from revenue on purpose.
- Cancellation lines are kept and count as negative revenue (returns reduce sales).

## R3 - Customers without an ID

- A blank Customer ID becomes the placeholder customer `Not Identified Customer`. All blank rows share this one
  placeholder.
- Ids that came as numbers like `12345.0` are cleaned to `12345`.
- The placeholder has `is_identified = 0` in `dim_customer`. It is not counted in "distinct customers" (5,942),
  and the customer summary endpoint returns 404 for it.
- 235,151 rows were blank when R3 ran. Five of them were later rejected by R5, so 235,146 are kept.

## R4 - Lines that are not products

- I trim spaces and make the stock code upper case before matching it with `non_product_codes.csv`.
- Matching rows are kept, marked with `is_non_product`, and the reason from the file is stored. They are left
  out of product revenue. 5,674 rows.

## R5 - Odd prices

- Price = 0: free sample. Kept, flagged `is_free_sample`, not counted as revenue. 6,014 rows.
- Price below 0: rejected and logged in `data/stats/rejects_negative_price.csv`. 5 rows.
- These five rows look like deliberate accounting lines ("Adjust bad debt", invoices starting with `A`), not typing
  mistakes, and one of them is large. I still rejected them because the brief says negative prices are mistakes.
  I think the business should look at them.

## R6 - Line total

- `gross_gbp = Quantity x Price` using Decimal, so there are no float errors.
- I do **not** round each line. Prices have up to 3 decimals and the FX rate has 4, so I store the exact values
  in `DECIMAL(18,4)` (GBP) and `DECIMAL(22,8)` (USD).
- I tried both ways. Adding up lines that were rounded one by one gave a USD total about $30 different from the
  exact total. The brief says to round only at the very end, so the rounding (`ROUND(..., 2)`) happens once, on the
  final sum, in the summary file and in the API.

## R7 - Convert to US dollars

- I use the rate for the invoice date (the time of day is ignored).
- If there is no rate that day (weekends), I use the most recent rate **before** it, never a later one. I do this
  with `merge_asof(direction="backward")`.
- I check the row count before and after, and stop with an error if a row is lost, a rate is missing or a later
  rate was used.
- Both the rate and the date it came from are saved on every row (`fx_rate`, `fx_rate_date`).
- 133,419 rows used an earlier rate (all of them weekends). These are logged as "corrected".
- USD is calculated from the exact GBP value, not from a rounded one.

## R8 - Country and region

- I map the country through `country_region.csv`. If a country was missing from that file, the pipeline would stop
  (this did not happen).
- The two values that map to Unknown are `Unspecified` and `European Community`. I keep them as `Unknown`
  with region `Unknown`, and I do not guess a country. 813 rows, logged as "corrected".

## Revenue

`is_product_revenue` is true when the line is not a non-product code (R4), not a free sample (R5) and not a stock
write-off (R2). Cancellations stay in, as negative amounts. So revenue is net of returns:
GBP 18,932,945.36 / USD 29,888,761.09. If you want gross sales only, it is GBP 19,657,410.92 / USD 31,029,432.22.
I put both in `RESULTS.md` because the brief does not say which one it wants.

## Database

- Star schema: `dim_customer`, `dim_product`, `dim_country`, `dim_date` and `fact_invoice_line`, plus
  `data_quality_issue`.
- `dim_customer.country` is the country the customer appears in most often.
- `dim_product.description` is the most common description for that stock code (descriptions are typed by people
  and differ).
- All tables are dropped and recreated on every run, so running the pipeline twice cannot double the rows.
- The raw audit trail is saved as files in `data/raw/`, not as `stg_*` tables (the brief allowed either).
- SQLite stores `DECIMAL` as a floating point number internally. MySQL would store it exactly. I round the final
  sums, and I checked them against exact Decimal totals, so the reported numbers are the same.

## API

- **Invoices** (customer summary and monthly KPIs) means distinct invoice numbers that are not cancellations.
- **Units sold** and **revenue** are net of cancellations, same as the revenue definition above.
- **Customer summary:** first and last order date and the invoice count use all non-cancelled lines. Total spend
  uses revenue lines only.
- **Monthly KPIs:** `region=` left empty means no filter. If `start` is after `end` the API returns 422.
- **Top products:** sorted by USD revenue (the exact sum), ties broken by stock code. `limit` is 1 to 100.

## Things in the brief that looked wrong or unclear

- The brief says MySQL. I used SQLite so it runs anywhere without a server. The schema is MySQL-compatible, but I
  did not run it on MySQL.
- The brief says negative prices are "mistakes", but the five I found look like bad-debt adjustments.
- The brief describes an Excel workbook with two sheets. The Kaggle download I used was one CSV with both years in
  it. My code can also read `.xlsx` and joins all sheets into one history.
- The brief says the FX file is missing weekends **and holidays**. In this data only weekend dates needed an earlier
  rate.
- The brief does not say if revenue should include cancellations. I included them as negative amounts and gave the
  other number too.