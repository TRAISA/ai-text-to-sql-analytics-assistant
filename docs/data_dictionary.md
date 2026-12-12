# Data dictionary

All data is synthetic. `make data` runs the same seeded generator and star-schema transforms as the
[e-commerce revenue and retention project](https://github.com/TRAISA/ecommerce-revenue-retention-bi)
(copied in, so this repo stands alone), builds them in DuckDB, and exports the eight mart tables to
`site/app/data/` as Parquet. That snapshot is all the assistant can see. MapleCart is a fictional
Canadian online home-goods store; amounts are in CAD. Orders run from January 2025 to November 2026.

| Table | Rows | Grain |
|---|---:|---|
| `fact_orders` | 17,365 | One row per order, cancelled orders included |
| `fact_order_items` | 31,141 | One row per order line |
| `dim_customer` | 12,000 | One row per person (duplicate accounts merged) |
| `dim_product` | 250 | One row per product |
| `dim_seller` | 40 | One row per supplier |
| `dim_date` | 730 | One row per day, 2025-01-01 to 2026-12-31 |
| `dim_product_category` | 6 | Bedding, Decor, Furniture, Kitchen, Lighting, Outdoor |
| `dim_payment_type` | 3 | Credit card, Digital wallet, Gift card |

Column descriptions, join paths and the 16 agreed business definitions live in
[`semantic_layer.yaml`](../semantic_layer.yaml), because that file is also what the assistant is
told. The headline check: net revenue is **$3.50M** from **16,838** orders that were not cancelled,
the same as the e-commerce project.

## Patterns in the data

The generator builds in the patterns the e-commerce project analyses. The ones the example and
evaluation questions touch most:

| Pattern | Where it shows |
|---|---|
| Revenue grows from 2025 to 2026, with a holiday peak in November and December | Monthly revenue, year-on-year growth by category |
| Black Friday to Cyber Monday is the biggest weekend (`dim_date.is_peak_week`) | Peak-weekend revenue question |
| Lighting is returned about four times as often as other categories | Return rate by category |
| Remote regions (NU, YT, NT, NL) wait far longer for deliveries, and late orders get lower reviews | Delivery time by province, review score of late orders |
| About 3% of orders are cancelled; cancelled orders and returned lines count as 0 revenue | Every revenue question, and the "four ways to count sales" chart |
| Repeat customers place a large share of orders | Repeat customer rate, repeat revenue share, cohort retention |
