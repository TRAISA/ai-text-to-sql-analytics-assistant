-- fact_orders: one row per order, with totals, delivery performance and the review.
CREATE TABLE marts.fact_orders AS
WITH line_totals AS (
    SELECT
        order_id,
        COUNT(*)            AS line_count,
        SUM(quantity)       AS units,
        SUM(line_amount)    AS items_amount,
        SUM(net_revenue)    AS net_revenue,
        SUM(net_cost)       AS net_cost,
        BOOL_OR(is_returned) AS has_return
    FROM marts.fact_order_items
    GROUP BY order_id
),
freight AS (
    -- Taken from staging so freight on excluded zero-price lines is not lost.
    SELECT order_id, SUM(freight_value) AS freight_amount
    FROM staging.order_items
    GROUP BY order_id
),
payments AS (
    -- The main payment type is the one that paid the largest share of the order.
    SELECT
        order_id,
        SUM(payment_value) AS payment_total,
        (ARRAY_AGG(payment_type ORDER BY payment_value DESC, payment_seq))[1] AS main_payment_type
    FROM staging.payments
    GROUP BY order_id
),
latest_review AS (
    SELECT DISTINCT ON (order_id) order_id, review_score
    FROM staging.reviews
    ORDER BY order_id, review_date DESC
)
SELECT
    o.order_id,
    m.customer_key,
    STRFTIME(o.order_purchase_ts, '%Y%m%d')::INT               AS order_date_key,
    o.order_purchase_ts,
    o.order_status,
    pt.payment_type_key,
    COALESCE(l.line_count, 0)::INT                               AS line_count,
    COALESCE(l.units, 0)::INT                                    AS units,
    COALESCE(l.items_amount, 0)::NUMERIC(12, 2)                  AS items_amount,
    COALESCE(f.freight_amount, 0)::NUMERIC(12, 2)                AS freight_amount,
    COALESCE(p.payment_total, 0)::NUMERIC(12, 2)                 AS payment_total,
    COALESCE(l.net_revenue, 0)::NUMERIC(12, 2)                   AS net_revenue,
    COALESCE(l.net_cost, 0)::NUMERIC(12, 2)                      AS net_cost,
    COALESCE(l.has_return, FALSE)                                AS has_return,
    o.estimated_delivery_date,
    o.delivered_date,
    (o.delivered_date - o.order_purchase_ts::DATE)::INT          AS delivery_days,
    -- Late = delivered after the estimate shown at checkout. NULL until delivered.
    CASE WHEN o.delivered_date IS NOT NULL
         THEN o.delivered_date > o.estimated_delivery_date END   AS is_late,
    r.review_score,
    -- 1 = the customer's first order, 2 = their first repeat order, and so on.
    -- Cancelled orders do not count, so they get no number.
    CASE WHEN o.order_status <> 'cancelled' THEN
        ROW_NUMBER() OVER (PARTITION BY m.customer_key, o.order_status = 'cancelled'
                           ORDER BY o.order_purchase_ts, o.order_id)
    END::INT                                                     AS customer_order_number
FROM staging.orders AS o
JOIN intermediate.customer_account_map AS m ON m.customer_id = o.customer_id
LEFT JOIN line_totals AS l ON l.order_id = o.order_id
LEFT JOIN freight AS f ON f.order_id = o.order_id
LEFT JOIN payments AS p ON p.order_id = o.order_id
LEFT JOIN marts.dim_payment_type AS pt ON pt.payment_type = p.main_payment_type
LEFT JOIN latest_review AS r ON r.order_id = o.order_id;
