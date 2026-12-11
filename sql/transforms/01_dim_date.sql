-- dim_date: one row per calendar day. It covers all of 2026 so that delivery estimates made
-- in late November still find their date.
CREATE TABLE marts.dim_date AS
SELECT
    STRFTIME(d, '%Y%m%d')::INT        AS date_key,
    d::DATE                            AS full_date,
    EXTRACT(YEAR FROM d)::INT          AS year,
    EXTRACT(QUARTER FROM d)::INT       AS quarter,
    EXTRACT(MONTH FROM d)::INT         AS month,
    STRFTIME(d, '%b')                  AS month_name,
    DATE_TRUNC('month', d)::DATE       AS month_start,
    DATE_TRUNC('week', d)::DATE        AS week_start,
    EXTRACT(ISODOW FROM d)::INT        AS day_of_week,  -- 1 = Monday
    STRFTIME(d, '%a')                  AS day_name,
    EXTRACT(ISODOW FROM d) IN (6, 7)   AS is_weekend,
    -- Black Friday to Cyber Monday, MapleCart's biggest sales weekend each year.
    (d::DATE BETWEEN DATE '2025-11-28' AND DATE '2025-12-01'
        OR d::DATE BETWEEN DATE '2026-11-27' AND DATE '2026-11-30') AS is_peak_week
FROM GENERATE_SERIES(DATE '2025-01-01', DATE '2026-12-31', INTERVAL '1 day') AS t(d);
