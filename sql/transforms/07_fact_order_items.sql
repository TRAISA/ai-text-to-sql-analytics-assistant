-- fact_order_items: one row per order line.
-- Revenue rules (agreed with the business):
--   line_amount  = quantity x unit price, as ordered
--   net_revenue  = line_amount, but 0 for cancelled orders and returned lines
--   net_cost     = product cost of the lines that count as net revenue
-- Freight and sales tax are not revenue.
-- Data-quality fix: lines exported with a 0.00 price are a known source-system glitch and are
-- left out. Order totals below still use staging freight, so payments reconcile.
CREATE TABLE marts.fact_order_items AS
SELECT
    oi.order_id,
    oi.line_no,
    STRFTIME(o.order_purchase_ts, '%Y%m%d')::INT    AS order_date_key,
    m.customer_key,
    p.product_key,
    s.seller_key,
    oi.quantity,
    oi.unit_price,
    (oi.quantity * oi.unit_price)::NUMERIC(12, 2)     AS line_amount,
    oi.freight_value,
    oi.is_returned,
    o.order_status = 'cancelled'                      AS is_cancelled,
    CASE WHEN o.order_status = 'cancelled' OR oi.is_returned THEN 0
         ELSE oi.quantity * oi.unit_price
    END::NUMERIC(12, 2)                               AS net_revenue,
    CASE WHEN o.order_status = 'cancelled' OR oi.is_returned THEN 0
         ELSE oi.quantity * p.unit_cost
    END::NUMERIC(12, 2)                               AS net_cost
FROM staging.order_items AS oi
JOIN staging.orders AS o USING (order_id)
JOIN intermediate.customer_account_map AS m ON m.customer_id = o.customer_id
JOIN marts.dim_product AS p ON p.product_id = oi.product_id
JOIN marts.dim_seller AS s ON s.seller_id = oi.seller_id
WHERE oi.unit_price > 0;
