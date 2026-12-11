"""Generate synthetic e-commerce data for MapleCart, a fictional Canadian home and lifestyle store.

In this portfolio scenario, Kolom.AI's BI team builds MapleCart's analytics. Every row is made up.
Some patterns are injected on purpose so the warehouse and dashboard have something real to find
(docs/data_dictionary.md lists them), and a few data-quality problems are injected so the
transforms have something to clean.

This is a copy of the generator from the e-commerce revenue and retention project, so this repo
stands alone. `python -m text_to_sql.warehouse` runs it and builds the warehouse.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
import pandas as pd
from faker import Faker

START = pd.Timestamp("2025-01-01")
END = pd.Timestamp("2026-11-30")  # last day with data (inclusive)

# Black Friday to Cyber Monday: the biggest sales weekend of the year.
PEAK_WEEKS = [
    (pd.Timestamp("2025-11-28"), pd.Timestamp("2025-12-01")),
    (pd.Timestamp("2026-11-27"), pd.Timestamp("2026-11-30")),
]

BASE_CUSTOMERS = 12_000  # customers at --scale 1.0
YEARLY_GROWTH = 0.02  # small trend in new customers; repeat purchases add most of the growth
LOYAL_SHARE = 0.22  # share of customers who keep coming back
CANCEL_RATE = 0.03
SPLIT_PAYMENT_RATE = 0.05
ZERO_PRICE_RATE = 0.002  # data-quality issue: order lines exported with a 0.00 price
DUPLICATE_ACCOUNT_RATE = 0.02  # data-quality issue: same person, second account, email in odd case
FREE_SHIPPING_THRESHOLD = 150.0


@dataclass(frozen=True)
class Province:
    weight: float  # share of customers
    transit_days: float  # typical days from order to delivery
    promised_days: int  # delivery estimate shown at checkout
    shipping_fee: float  # CAD, waived over the free-shipping threshold
    cities: tuple[str, ...]


PROVINCES: dict[str, Province] = {
    "ON": Province(
        0.400,
        3,
        5,
        9.99,
        ("Toronto", "Ottawa", "Mississauga", "Hamilton", "London", "Peterborough", "Kitchener"),
    ),
    "QC": Province(0.200, 4, 6, 9.99, ("Montreal", "Quebec City", "Laval", "Gatineau")),
    "BC": Province(0.140, 5, 7, 12.99, ("Vancouver", "Victoria", "Surrey", "Kelowna")),
    "AB": Province(0.110, 5, 7, 12.99, ("Calgary", "Edmonton", "Red Deer")),
    "MB": Province(0.040, 6, 8, 12.99, ("Winnipeg", "Brandon")),
    "SK": Province(0.030, 6, 8, 12.99, ("Saskatoon", "Regina")),
    "NS": Province(0.030, 6, 8, 14.99, ("Halifax", "Truro")),
    "NB": Province(0.020, 6, 8, 14.99, ("Moncton", "Fredericton", "Saint John")),
    "PE": Province(0.006, 7, 9, 14.99, ("Charlottetown",)),
    # Remote regions: deliveries take 2 to 3 times longer and often miss the estimate.
    "NL": Province(0.012, 11, 10, 19.99, ("St. John's", "Corner Brook")),
    "NT": Province(0.004, 13, 12, 24.99, ("Yellowknife",)),
    "YT": Province(0.004, 13, 12, 24.99, ("Whitehorse",)),
    "NU": Province(0.004, 15, 12, 24.99, ("Iqaluit",)),
}


@dataclass(frozen=True)
class Category:
    share: float  # share of order lines before seasonal effects
    n_products: int
    median_price: float  # CAD
    return_rate: float
    nouns: tuple[str, ...]


CATEGORIES: dict[str, Category] = {
    "Furniture": Category(
        0.13,
        40,
        260.0,
        0.04,
        (
            "Side Table",
            "Bookshelf",
            "Armchair",
            "Coffee Table",
            "Ottoman",
            "Bench",
            "Desk",
            "Dresser",
        ),
    ),
    "Kitchen": Category(
        0.23,
        50,
        42.0,
        0.03,
        (
            "Dutch Oven",
            "Knife Set",
            "Mixing Bowls",
            "Cutting Board",
            "Kettle",
            "Pour-Over Set",
            "Bakeware Set",
            "Utensil Crock",
        ),
    ),
    "Decor": Category(
        0.20,
        45,
        48.0,
        0.03,
        (
            "Throw Pillow",
            "Wall Mirror",
            "Vase",
            "Candle Set",
            "Picture Frame",
            "Wall Art",
            "Planter",
            "Area Rug",
        ),
    ),
    "Bedding": Category(
        0.16,
        40,
        95.0,
        0.03,
        ("Duvet Cover", "Sheet Set", "Quilt", "Pillow Pair", "Weighted Blanket", "Mattress Topper"),
    ),
    # Lighting has a quality problem: about 4x the return rate of other categories.
    "Lighting": Category(
        0.14,
        35,
        89.0,
        0.12,
        ("Floor Lamp", "Table Lamp", "Pendant Light", "String Lights", "Desk Lamp", "Wall Sconce"),
    ),
    "Outdoor": Category(
        0.14,
        40,
        135.0,
        0.03,
        (
            "Patio Chair",
            "Fire Pit",
            "Planter Box",
            "Hammock",
            "Outdoor Rug",
            "Bistro Set",
            "BBQ Tool Set",
        ),
    ),
}

PRODUCT_ADJECTIVES = (
    "Muskoka",
    "Harbour",
    "Prairie",
    "Laurentian",
    "Coastal",
    "Northern",
    "Cedar",
    "Birch",
    "Lakeside",
    "Granite",
    "Aurora",
    "Maple",
)
SELLER_PREFIXES = (
    "Northern",
    "Cedar",
    "Harbour",
    "Prairie",
    "Lantern",
    "Birchwood",
    "Stonefield",
    "Bluewater",
    "Tamarack",
    "Juniper",
)
SELLER_SUFFIXES = ("Home Co.", "Woodworks", "Textiles", "Supply", "Design Studio", "Goods")
SELLER_PROVINCES = {"ON": 0.45, "QC": 0.25, "BC": 0.20, "AB": 0.10}
EMAIL_DOMAINS = ("gmail.com", "outlook.com", "yahoo.ca", "hotmail.com", "icloud.com")
PAYMENT_TYPES = {"credit_card": 0.70, "digital_wallet": 0.22, "gift_card": 0.08}

# Demand by calendar month (December holidays, slow late winter).
MONTH_FACTOR = {
    1: 0.85,
    2: 0.80,
    3: 0.90,
    4: 0.95,
    5: 1.00,
    6: 1.00,
    7: 0.95,
    8: 0.95,
    9: 1.00,
    10: 1.05,
    11: 1.15,
    12: 1.45,
}
# Outdoor products sell in late spring and summer.
OUTDOOR_MONTH_FACTOR = {
    1: 0.35,
    2: 0.40,
    3: 0.70,
    4: 1.40,
    5: 2.40,
    6: 2.60,
    7: 2.30,
    8: 1.40,
    9: 0.90,
    10: 0.60,
    11: 0.40,
    12: 0.40,
}
# Share of orders placed in each hour of the day (lunch and evening peaks).
HOUR_WEIGHTS = np.array(
    [
        1,
        0.5,
        0.3,
        0.2,
        0.2,
        0.3,
        0.8,
        1.5,
        2.5,
        3.5,
        4,
        4.5,
        5.5,
        5.5,
        4.5,
        4,
        4,
        4.5,
        5.5,
        7,
        7.5,
        7,
        5,
        2.5,
    ]
)
# Review scores 1 to 5 for an on-time order with no returns.
BASE_REVIEW_PROBS = np.array([0.05, 0.05, 0.10, 0.25, 0.55])


def _in_peak_week(day: pd.Timestamp) -> bool:
    return any(start <= day <= end for start, end in PEAK_WEEKS)


def _in_holiday_rush(day: pd.Timestamp) -> bool:
    """Black Friday to 23 December: carriers are overloaded and deliveries slow down."""
    return any(
        start <= day <= pd.Timestamp(year=start.year, month=12, day=23) for start, _ in PEAK_WEEKS
    )


def _daily_weights(days: pd.DatetimeIndex) -> np.ndarray:
    """Probability of a new customer's first order landing on each day."""
    years_elapsed = (days - days[0]).days.to_numpy() / 365.0
    weights = 1.0 + YEARLY_GROWTH * years_elapsed
    weights *= days.month.map(MONTH_FACTOR).to_numpy()
    weights *= np.where(days.day_of_week >= 5, 1.1, 1.0)
    weights *= np.array([3.0 if _in_peak_week(d) else 1.0 for d in days])
    return weights / weights.sum()


def _make_sellers(rng: np.random.Generator) -> pd.DataFrame:
    names = [f"{p} {s}" for p in SELLER_PREFIXES for s in SELLER_SUFFIXES]
    chosen = sorted(rng.choice(names, size=40, replace=False))
    provinces = rng.choice(list(SELLER_PROVINCES), size=40, p=list(SELLER_PROVINCES.values()))
    return pd.DataFrame(
        {
            "seller_id": [f"SELL-{i:03d}" for i in range(1, 41)],
            "seller_name": chosen,
            "province": provinces,
        }
    )


def _make_products(rng: np.random.Generator, sellers: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for cat_name, cat in CATEGORIES.items():
        names = [f"{a} {n}" for a in PRODUCT_ADJECTIVES for n in cat.nouns]
        chosen = rng.choice(names, size=cat.n_products, replace=False)
        prices = np.exp(rng.normal(np.log(cat.median_price), 0.45, size=cat.n_products))
        prices = np.maximum(np.round(prices) - 0.01, 4.99)  # retail-style prices like 49.99
        margins = rng.uniform(0.35, 0.55, size=cat.n_products)
        # A few best-sellers in each category, a long tail of slow sellers.
        popularity = 1.0 / np.arange(1, cat.n_products + 1) ** 0.8
        rng.shuffle(popularity)
        for i in range(cat.n_products):
            rows.append(
                {
                    "sku": f"MC-{cat_name[:3].upper()}-{i + 1:04d}",
                    "product_name": str(chosen[i]),
                    "category": cat_name,
                    "list_price": float(prices[i]),
                    "unit_cost": round(float(prices[i]) * (1 - margins[i]), 2),
                    "seller_id": str(rng.choice(sellers["seller_id"])),
                    "_popularity": popularity[i],
                }
            )
    products = pd.DataFrame(rows)
    products.insert(0, "product_id", [f"PROD-{i:04d}" for i in range(1, len(products) + 1)])
    return products


def _make_customers(rng: np.random.Generator, fake: Faker, n: int) -> pd.DataFrame:
    days = pd.date_range(START, END, freq="D")
    first_dates = days[rng.choice(len(days), size=n, p=_daily_weights(days))]
    codes = list(PROVINCES)
    weights = np.array([PROVINCES[c].weight for c in codes])
    provinces = rng.choice(codes, size=n, p=weights / weights.sum())
    first_names = [fake.first_name() for _ in range(n)]
    last_names = [fake.last_name() for _ in range(n)]

    def email(i: int) -> str:
        local = re.sub(r"[^a-z]", "", f"{first_names[i]}.{last_names[i]}".lower())
        return f"{local}{i + 1}@{EMAIL_DOMAINS[i % len(EMAIL_DOMAINS)]}"

    return pd.DataFrame(
        {
            "customer_id": [f"CUST-{i:06d}" for i in range(1, n + 1)],
            "email": [email(i) for i in range(n)],
            "first_name": first_names,
            "last_name": last_names,
            "city": [str(rng.choice(PROVINCES[p].cities)) for p in provinces],
            "province": provinces,
            "first_order_date": first_dates,
            "is_loyal": rng.random(n) < LOYAL_SHARE,
        }
    )


def _maybe_pull_into_peak(rng: np.random.Generator, day: pd.Timestamp) -> pd.Timestamp:
    """Shoppers who would buy in early November often wait for Black Friday deals."""
    for start, end in PEAK_WEEKS:
        if start.year == day.year and day.month == 11 and day < start and rng.random() < 0.4:
            return start + pd.Timedelta(days=int(rng.integers(0, (end - start).days + 1)))
    return day


def _make_orders(rng: np.random.Generator, customers: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for cust in customers.itertuples(index=False):
        n_orders = 1 + (rng.poisson(2.2) if cust.is_loyal else int(rng.random() < 0.12))
        gap_mean = 70 if cust.is_loyal else 120
        day = cust.first_order_date
        for k in range(n_orders):
            if k > 0:
                day = day + pd.Timedelta(days=7 + int(rng.exponential(gap_mean)))
                if day > END:
                    break
                day = _maybe_pull_into_peak(rng, day)
            rows.append((cust.customer_id, day))
    orders = pd.DataFrame(rows, columns=["customer_id", "order_date"])
    hours = rng.choice(24, size=len(orders), p=HOUR_WEIGHTS / HOUR_WEIGHTS.sum())
    seconds = rng.integers(0, 3600, size=len(orders))
    orders["order_purchase_ts"] = (
        orders["order_date"] + pd.to_timedelta(hours, unit="h") + pd.to_timedelta(seconds, unit="s")
    )
    orders = orders.sort_values(["order_purchase_ts", "customer_id"], ignore_index=True)
    orders.insert(0, "order_id", [f"ORD-{i:06d}" for i in range(1, len(orders) + 1)])
    return orders


def _add_duplicate_accounts(
    rng: np.random.Generator, customers: pd.DataFrame, orders: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Some repeat customers sign up again with the same email typed in a different case."""
    counts = orders["customer_id"].value_counts()
    eligible = np.array(sorted(counts[counts >= 2].index))
    n_dup = min(round(len(customers) * DUPLICATE_ACCOUNT_RATE), len(eligible))
    chosen = sorted(rng.choice(eligible, size=n_dup, replace=False))
    by_id = customers.set_index("customer_id")
    new_rows, next_id = [], len(customers) + 1
    for cid in chosen:
        dup_id = f"CUST-{next_id:06d}"
        next_id += 1
        original = by_id.loc[cid]
        variant = rng.integers(0, 3)
        email = (
            original["email"].upper()
            if variant == 0
            else original["email"].capitalize()
            if variant == 1
            else f" {original['email']} "
        )
        new_rows.append({**original.to_dict(), "customer_id": dup_id, "email": email})
        later = orders.index[(orders["customer_id"] == cid)][1:]
        moved = [i for i in later if rng.random() < 0.6] or [later[0]]
        orders.loc[moved, "customer_id"] = dup_id
    customers = pd.concat([customers, pd.DataFrame(new_rows)], ignore_index=True)
    return customers, orders


def _product_probs_by_month(products: pd.DataFrame) -> dict[int, np.ndarray]:
    """Chance of each product being picked for an order line, for each calendar month."""
    probs = {}
    for month in range(1, 13):
        cat_weight = products["category"].map(
            lambda c, m=month: (
                CATEGORIES[c].share * (OUTDOOR_MONTH_FACTOR[m] if c == "Outdoor" else 1.0)
            )
        )
        within = products["_popularity"] / products.groupby("category")["_popularity"].transform(
            "sum"
        )
        p = (cat_weight * within).to_numpy()
        probs[month] = p / p.sum()
    return probs


def _discount(rng: np.random.Generator, day: pd.Timestamp) -> float:
    if _in_peak_week(day) and rng.random() < 0.7:
        return 0.80  # Black Friday deals
    if day.month == 12 and day.day >= 26 and rng.random() < 0.5:
        return 0.85  # Boxing Week
    if rng.random() < 0.08:
        return 0.90  # newsletter coupon
    return 1.0


def _make_order_items(
    rng: np.random.Generator,
    orders: pd.DataFrame,
    products: pd.DataFrame,
    province_of: dict[str, str],
) -> tuple[pd.DataFrame, pd.Series]:
    probs = _product_probs_by_month(products)
    rows, freight_by_order = [], {}
    for order in orders.itertuples(index=False):
        n_lines = min(5, 1 + rng.poisson(0.8))
        picks = rng.choice(
            len(products), size=n_lines, replace=False, p=probs[order.order_date.month]
        )
        lines = []
        for idx in picks:
            product = products.iloc[idx]
            qty = 1
            if product["category"] in ("Kitchen", "Decor"):
                qty += int(rng.random() < 0.2) + int(rng.random() < 0.06)
            price = round(product["list_price"] * _discount(rng, order.order_date), 2)
            if rng.random() < ZERO_PRICE_RATE:
                price = 0.0
            lines.append([product["product_id"], product["seller_id"], qty, price])
        items_total = sum(q * p for _, _, q, p in lines)
        fee = PROVINCES[province_of[order.customer_id]].shipping_fee
        freight = 0.0 if items_total >= FREE_SHIPPING_THRESHOLD else fee
        freight_by_order[order.order_id] = freight
        # Split the order's freight across its lines, the last line takes the rounding cents.
        share = round(freight / len(lines), 2)
        for line_no, (pid, sid, qty, price) in enumerate(lines, start=1):
            line_freight = (
                share if line_no < len(lines) else round(freight - share * (len(lines) - 1), 2)
            )
            rows.append(
                {
                    "order_id": order.order_id,
                    "line_no": line_no,
                    "product_id": pid,
                    "seller_id": sid,
                    "quantity": qty,
                    "unit_price": price,
                    "freight_value": line_freight,
                }
            )
    return pd.DataFrame(rows), pd.Series(freight_by_order)


def _fulfil_orders(
    rng: np.random.Generator, orders: pd.DataFrame, province_of: dict[str, str]
) -> pd.DataFrame:
    statuses, estimated, delivered = [], [], []
    for order in orders.itertuples(index=False):
        prov = PROVINCES[province_of[order.customer_id]]
        estimated.append(order.order_date + pd.Timedelta(days=prov.promised_days))
        if rng.random() < CANCEL_RATE:
            statuses.append("cancelled")
            delivered.append(pd.NaT)
            continue
        delay = int(rng.integers(1, 4)) if _in_holiday_rush(order.order_date) else 0
        transit = max(1, round(prov.transit_days * rng.lognormal(0, 0.25)) + delay)
        arrival = order.order_date + pd.Timedelta(days=transit)
        if arrival > END:
            statuses.append("shipped")  # still in transit when the data ends
            delivered.append(pd.NaT)
        else:
            statuses.append("delivered")
            delivered.append(arrival)
    orders = orders.copy()
    orders["order_status"] = statuses
    orders["estimated_delivery_date"] = estimated
    orders["delivered_date"] = delivered
    return orders


def _mark_returns(
    rng: np.random.Generator, items: pd.DataFrame, orders: pd.DataFrame, products: pd.DataFrame
) -> pd.DataFrame:
    delivered = set(orders.loc[orders["order_status"] == "delivered", "order_id"])
    category = items["product_id"].map(products.set_index("product_id")["category"])
    rate = category.map(lambda c: CATEGORIES[c].return_rate).to_numpy()
    items = items.copy()
    items["is_returned"] = items["order_id"].isin(delivered).to_numpy() & (
        rng.random(len(items)) < rate
    )
    return items


def _make_payments(
    rng: np.random.Generator, orders: pd.DataFrame, items: pd.DataFrame, freight: pd.Series
) -> pd.DataFrame:
    items_total = (items["quantity"] * items["unit_price"]).groupby(items["order_id"]).sum()
    rows = []
    types, weights = list(PAYMENT_TYPES), list(PAYMENT_TYPES.values())
    for order in orders.itertuples(index=False):
        if order.order_status == "cancelled":
            continue  # payment was voided before capture
        total = round(float(items_total[order.order_id] + freight[order.order_id]), 2)
        if rng.random() < SPLIT_PAYMENT_RATE and total > 30:
            gift = float(min(rng.choice([25.0, 50.0, 100.0]), total - 5))
            rows.append((order.order_id, 1, "gift_card", gift))
            rows.append((order.order_id, 2, "credit_card", round(total - gift, 2)))
        else:
            rows.append((order.order_id, 1, str(rng.choice(types, p=weights)), total))
    return pd.DataFrame(rows, columns=["order_id", "payment_seq", "payment_type", "payment_value"])


def _make_reviews(
    rng: np.random.Generator, orders: pd.DataFrame, items: pd.DataFrame
) -> pd.DataFrame:
    returned_orders = set(items.loc[items["is_returned"], "order_id"])
    rows = []
    for order in orders.itertuples(index=False):
        if order.order_status != "delivered":
            continue
        late = order.delivered_date > order.estimated_delivery_date
        if rng.random() > (0.75 if late else 0.60):  # unhappy customers review more often
            continue
        score = int(rng.choice(5, p=BASE_REVIEW_PROBS)) + 1
        if late:
            score -= int(rng.choice(4, p=[0.15, 0.35, 0.35, 0.15]))
        if order.order_id in returned_orders and rng.random() < 0.5:
            score -= 1
        review_date = order.delivered_date + pd.Timedelta(days=int(rng.integers(1, 11)))
        if review_date > END:
            continue
        rows.append((order.order_id, max(score, 1), review_date))
    reviews = pd.DataFrame(rows, columns=["order_id", "review_score", "review_date"])
    reviews.insert(0, "review_id", [f"REV-{i:06d}" for i in range(1, len(reviews) + 1)])
    return reviews


def generate(seed: int = 42, scale: float = 1.0) -> dict[str, pd.DataFrame]:
    """Build every MapleCart table. The same seed and scale always give the same data."""
    rng = np.random.default_rng(seed)
    fake = Faker("en_CA")
    fake.seed_instance(seed)

    sellers = _make_sellers(rng)
    products = _make_products(rng, sellers)
    customers = _make_customers(rng, fake, n=max(50, round(BASE_CUSTOMERS * scale)))
    orders = _make_orders(rng, customers)
    customers, orders = _add_duplicate_accounts(rng, customers, orders)
    province_of = dict(zip(customers["customer_id"], customers["province"], strict=True))

    items, freight = _make_order_items(rng, orders, products, province_of)
    orders = _fulfil_orders(rng, orders, province_of)
    items = _mark_returns(rng, items, orders, products)
    payments = _make_payments(rng, orders, items, freight)
    reviews = _make_reviews(rng, orders, items)

    # Each account is created a few minutes before its first order.
    first_ts = orders.groupby("customer_id")["order_purchase_ts"].min()
    minutes_before = pd.to_timedelta(rng.integers(2, 30, size=len(customers)), unit="m")
    customers["created_at"] = customers["customer_id"].map(first_ts) - minutes_before

    # Date-only columns are written as plain dates (missing dates stay empty).
    for col in ("estimated_delivery_date", "delivered_date"):
        orders[col] = orders[col].dt.strftime("%Y-%m-%d")
    reviews["review_date"] = reviews["review_date"].dt.strftime("%Y-%m-%d")

    return {
        "customers": customers[
            ["customer_id", "email", "first_name", "last_name", "city", "province", "created_at"]
        ],
        "sellers": sellers,
        "products": products.drop(columns="_popularity"),
        "orders": orders[
            [
                "order_id",
                "customer_id",
                "order_purchase_ts",
                "order_status",
                "estimated_delivery_date",
                "delivered_date",
            ]
        ],
        "order_items": items,
        "payments": payments,
        "reviews": reviews,
    }
