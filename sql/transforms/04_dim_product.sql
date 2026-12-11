-- dim_product: one row per SKU, pointing to its category (snowflake) and seller.
CREATE TABLE marts.dim_product AS
SELECT
    ROW_NUMBER() OVER (ORDER BY p.product_id)::INT AS product_key,
    p.product_id,
    p.sku,
    p.product_name,
    c.category_key,
    s.seller_key,
    p.list_price,
    p.unit_cost
FROM staging.products AS p
JOIN marts.dim_product_category AS c ON c.category_name = p.category
JOIN marts.dim_seller AS s ON s.seller_id = p.seller_id;
