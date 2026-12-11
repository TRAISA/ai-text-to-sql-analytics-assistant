-- dim_payment_type: readable names for the payment methods in the gateway export.
CREATE TABLE marts.dim_payment_type AS
SELECT
    ROW_NUMBER() OVER (ORDER BY payment_type)::INT AS payment_type_key,
    payment_type,
    CASE payment_type WHEN 'credit_card' THEN 'Credit card' WHEN 'digital_wallet' THEN 'Digital wallet'
         WHEN 'gift_card' THEN 'Gift card' ELSE payment_type END AS payment_type_name
FROM (SELECT DISTINCT payment_type FROM staging.payments) AS types;
