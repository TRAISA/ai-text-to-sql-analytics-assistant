-- dim_customer: one row per real person, not per account.
-- Data-quality fix: some shoppers opened a second account with the same email typed in a
-- different case or with stray spaces. Accounts are matched on the cleaned email, so a person's
-- orders, cohort and repeat status are counted once. No names or emails reach the marts.

-- Every account, with its cleaned email.
CREATE TABLE intermediate.customer_accounts AS
SELECT
    customer_id,
    LOWER(TRIM(email)) AS email_clean,
    city,
    province,
    created_at
FROM staging.customers;

CREATE TABLE marts.dim_customer AS
WITH first_account AS (
    -- Profile details come from the person's earliest account.
    SELECT DISTINCT ON (email_clean) email_clean, city, province
    FROM intermediate.customer_accounts
    ORDER BY email_clean, created_at
),
account_counts AS (
    SELECT email_clean, COUNT(*) AS account_count
    FROM intermediate.customer_accounts
    GROUP BY email_clean
),
first_order AS (
    -- A customer's cohort is the month of their first order that was not cancelled.
    SELECT a.email_clean, MIN(o.order_purchase_ts)::DATE AS first_order_date
    FROM staging.orders AS o
    JOIN intermediate.customer_accounts AS a USING (customer_id)
    WHERE o.order_status <> 'cancelled'
    GROUP BY a.email_clean
)
SELECT
    ROW_NUMBER() OVER (ORDER BY fa.email_clean)::INT     AS customer_key,
    MD5(fa.email_clean)                                  AS customer_unique_id,
    fa.city,
    fa.province,
    ac.account_count::INT                                AS account_count,
    fo.first_order_date,
    DATE_TRUNC('month', fo.first_order_date)::DATE       AS cohort_month
FROM first_account AS fa
JOIN account_counts AS ac USING (email_clean)
LEFT JOIN first_order AS fo USING (email_clean);


-- Account-to-person lookup used by the fact tables.
CREATE TABLE intermediate.customer_account_map AS
SELECT a.customer_id, d.customer_key
FROM intermediate.customer_accounts AS a
JOIN marts.dim_customer AS d ON d.customer_unique_id = MD5(a.email_clean);
