# Results

These numbers come from running my pipeline on the full Online Retail II file. I also calculated them a second time
from the original file, separately from my pipeline code, and both gave the same numbers.

How I count things:

- The rules run in order R1 to R8. So every count from R2 onwards is **after** the duplicates were removed.
- "Revenue" means lines that are not postage/fees (R4), not free samples (R5) and not stock write-offs (R2).
- Cancellation lines (invoices starting with C) are kept in revenue as negative amounts, so revenue is **net of returns**.
  I also give the gross sales number without cancellations, in case that is what you expect.
- Money is exact (Decimal), never float. It is rounded to 2 decimals only once, on the final total (R6).

## The numbers

| Question from the brief | Result |
|---|---|
| Rows read in total | **1,067,371** |
| Removed as exact duplicates (R1) | **34,335** |
| Cancellation lines, invoice starts with C (R2) | **19,104** |
| Negative quantity but NOT a cancellation, so stock write-offs (R2) | **3,393** |
| Rows excluded under R4 (postage, fees, adjustments) | **5,674** |
| Rows excluded under R5 | **6,019** = 6,014 zero-price (kept, not counted as revenue) + 5 negative-price (rejected) |
| Distinct customers, not counting the placeholder | **5,942** |
| Total revenue, whole period | **GBP 18,932,945.36 / USD 29,888,761.09** |
| Same, gross sales only (cancellations left out) | GBP 19,657,410.92 / USD 31,029,432.22 |
| Revenue in December 2010 | **GBP 758,167.09 / USD 1,188,446.56** |
| Rows kept in the fact table | 1,033,031 (1,067,371 - 34,335 - 5) |

## Top 5 products by USD revenue, March 2011

| Rank | Stock code | Description | Revenue (USD) |
|---|---|---|---|
| 1 | 22423 | REGENCY CAKESTAND 3 TIER | 27,178.96 |
| 2 | 85099B | JUMBO BAG RED RETROSPOT | 16,316.73 |
| 3 | 47566 | PARTY BUNTING | 14,675.35 |
| 4 | 85099F | JUMBO BAG STRAWBERRY | 9,431.88 |
| 5 | 85123A | WHITE HANGING HEART T-LIGHT HOLDER | 8,958.84 |

## Data-quality issues logged, per rule

This is what is in the `data_quality_issue` table (also available at `GET /data-quality/summary`).

| Rule | Issue | Action | Rows |
|---|---|---|---|
| R1 | duplicate_row | rejected | 34,335 |
| R2 | cancellation_line | flagged | 19,104 |
| R2 | stock_writeoff | flagged | 3,393 |
| R3 | missing_customer_id | corrected | 235,146 |
| R4 | non_product_item | flagged | 5,674 |
| R5 | free_sample_zero_price | flagged | 6,014 |
| R5 | negative_price | rejected | 5 |
| R7 | fx_rate_from_earlier_date | corrected | 133,419 |
| R8 | unknown_country | corrected | 813 |
| | **Total** | | **437,903** |

R6 has no rows here because it is a calculation, not a problem in the data.

## Notes on the numbers

- **R3:** 235,151 rows had a blank Customer ID when R3 ran. Five of them were then rejected by R5 (negative price),
  so 235,146 are kept and logged under R3. The five are logged under R5.
- **R7:** 133,419 rows were on a weekend, so they used the most recent earlier rate. No weekday needed a fallback
  in this data.
- **R2:** 19,103 of the 19,104 cancellation lines have a negative quantity. One has a positive quantity (invoice
  C496350). I still counted it as a cancellation because the rule is about the invoice number.

## Unit tests

`python tests/test_r2_r7.py` gives **9 passed, 0 failed** (5 tests for R2, 4 for R7).