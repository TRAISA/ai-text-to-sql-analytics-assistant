-- Staging layer: raw MapleCart tables, loaded as-is from the generator.
-- Column types are enforced here. Cleaning and modelling happen in sql/transforms.

DROP SCHEMA IF EXISTS staging CASCADE;
CREATE SCHEMA staging;

CREATE TABLE staging.customers (
    customer_id  TEXT PRIMARY KEY,
    email        TEXT NOT NULL,
    first_name   TEXT,
    last_name    TEXT,
    city         TEXT,
    province     CHAR(2),
    created_at   TIMESTAMP
);

CREATE TABLE staging.sellers (
    seller_id    TEXT PRIMARY KEY,
    seller_name  TEXT NOT NULL,
    province     CHAR(2)
);

CREATE TABLE staging.products (
    product_id    TEXT PRIMARY KEY,
    sku           TEXT NOT NULL,
    product_name  TEXT NOT NULL,
    category      TEXT NOT NULL,
    list_price    NUMERIC(10, 2) NOT NULL,
    unit_cost     NUMERIC(10, 2) NOT NULL,
    seller_id     TEXT NOT NULL
);

CREATE TABLE staging.orders (
    order_id                 TEXT PRIMARY KEY,
    customer_id              TEXT NOT NULL,
    order_purchase_ts        TIMESTAMP NOT NULL,
    order_status             TEXT NOT NULL,
    estimated_delivery_date  DATE,
    delivered_date           DATE
);

CREATE TABLE staging.order_items (
    order_id       TEXT NOT NULL,
    line_no        SMALLINT NOT NULL,
    product_id     TEXT NOT NULL,
    seller_id      TEXT NOT NULL,
    quantity       SMALLINT NOT NULL,
    unit_price     NUMERIC(10, 2) NOT NULL,
    freight_value  NUMERIC(10, 2) NOT NULL,
    is_returned    BOOLEAN NOT NULL,
    PRIMARY KEY (order_id, line_no)
);

CREATE TABLE staging.payments (
    order_id       TEXT NOT NULL,
    payment_seq    SMALLINT NOT NULL,
    payment_type   TEXT NOT NULL,
    payment_value  NUMERIC(10, 2) NOT NULL,
    PRIMARY KEY (order_id, payment_seq)
);

CREATE TABLE staging.reviews (
    review_id     TEXT PRIMARY KEY,
    order_id      TEXT NOT NULL,
    review_score  SMALLINT NOT NULL,
    review_date   DATE
);
