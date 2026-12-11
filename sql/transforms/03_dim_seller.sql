-- dim_seller: the suppliers whose products MapleCart sells.
CREATE TABLE marts.dim_seller AS
SELECT
    ROW_NUMBER() OVER (ORDER BY seller_id)::INT AS seller_key,
    seller_id,
    seller_name,
    province
FROM staging.sellers;
