-- dim_product_category: snowflaked out of dim_product, so category attributes live in one place.
CREATE TABLE marts.dim_product_category AS
SELECT
    ROW_NUMBER() OVER (ORDER BY category)::INT AS category_key,
    category                                   AS category_name
FROM (SELECT DISTINCT category FROM staging.products) AS categories;
