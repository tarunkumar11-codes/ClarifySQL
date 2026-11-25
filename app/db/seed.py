"""Seed a synthetic Indian e-commerce SQLite database for ClarifySQL.

The schema intentionally includes realistic business ambiguities (such as
gross vs net revenue, order_date vs delivery_date, customer city vs shipping
city, and multiple order statuses) plus dates spanning two Indian fiscal
years (FY 2024-25 and FY 2025-26) so the clarification engine has meaningful
interpretation differences to detect.
"""

from __future__ import annotations

import argparse
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

DEFAULT_DB_PATH = Path("data/shop.db")

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE customers (
    customer_id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    city TEXT NOT NULL,
    state TEXT NOT NULL,
    segment TEXT NOT NULL CHECK (segment IN ('Retail', 'Wholesale', 'VIP')),
    signup_date TEXT NOT NULL
);

CREATE TABLE products (
    product_id INTEGER PRIMARY KEY,
    product_name TEXT NOT NULL,
    category TEXT NOT NULL,
    sub_category TEXT NOT NULL,
    list_price REAL NOT NULL,
    cost_price REAL NOT NULL,
    stock_qty INTEGER NOT NULL
);

CREATE TABLE orders (
    order_id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL,
    order_date TEXT NOT NULL,
    delivery_date TEXT,
    status TEXT NOT NULL CHECK (
        status IN ('completed', 'delivered', 'returned', 'cancelled', 'pending')
    ),
    gross_amount REAL NOT NULL,
    discount_amount REAL NOT NULL,
    net_amount REAL NOT NULL,
    payment_method TEXT NOT NULL CHECK (
        payment_method IN ('UPI', 'Card', 'COD', 'NetBanking')
    ),
    shipping_city TEXT NOT NULL,
    FOREIGN KEY (customer_id) REFERENCES customers (customer_id)
);

CREATE TABLE order_items (
    item_id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL,
    product_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL,
    unit_price REAL NOT NULL,
    line_total REAL NOT NULL,
    FOREIGN KEY (order_id) REFERENCES orders (order_id),
    FOREIGN KEY (product_id) REFERENCES products (product_id)
);

CREATE TABLE returns (
    return_id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL,
    return_date TEXT NOT NULL,
    reason TEXT NOT NULL,
    refund_amount REAL NOT NULL,
    FOREIGN KEY (order_id) REFERENCES orders (order_id)
);
"""

# Synthetic Indian customer profiles (never real PII).
CUSTOMERS: list[tuple[str, str, str, str, str]] = [
    ("Aarav Sharma", "Mumbai", "Maharashtra", "VIP", "2024-01-15"),
    ("Priya Nair", "Bengaluru", "Karnataka", "VIP", "2024-02-10"),
    ("Rohan Verma", "Delhi", "Delhi", "Retail", "2024-03-05"),
    ("Ananya Iyer", "Chennai", "Tamil Nadu", "Wholesale", "2024-03-18"),
    ("Vikram Patel", "Ahmedabad", "Gujarat", "Wholesale", "2024-04-02"),
    ("Sneha Kulkarni", "Pune", "Maharashtra", "Retail", "2024-04-19"),
    ("Karthik Reddy", "Hyderabad", "Telangana", "VIP", "2024-05-11"),
    ("Meera Chatterjee", "Kolkata", "West Bengal", "Retail", "2024-06-08"),
    ("Aditya Joshi", "Jaipur", "Rajasthan", "Retail", "2024-06-25"),
    ("Divya Menon", "Bengaluru", "Karnataka", "Wholesale", "2024-07-14"),
    ("Siddharth Malhotra", "Delhi", "Delhi", "VIP", "2024-08-03"),
    ("Pooja Deshmukh", "Pune", "Maharashtra", "Retail", "2024-09-12"),
    ("Nikhil Gupta", "Mumbai", "Maharashtra", "Wholesale", "2024-10-04"),
    ("Kavya Krishnan", "Chennai", "Tamil Nadu", "Retail", "2024-11-19"),
    ("Arjun Mehta", "Ahmedabad", "Gujarat", "VIP", "2024-12-07"),
    ("Ritu Singhania", "Kolkata", "West Bengal", "Retail", "2025-01-09"),
    ("Manish Tiwari", "Jaipur", "Rajasthan", "Retail", "2025-02-14"),
    ("Neha Agarwal", "Delhi", "Delhi", "Wholesale", "2025-03-20"),
    ("Pranav Rao", "Hyderabad", "Telangana", "Retail", "2025-04-11"),
    ("Shruti Bansal", "Mumbai", "Maharashtra", "VIP", "2025-05-23"),
    ("Deepak Nambiar", "Bengaluru", "Karnataka", "Retail", "2025-07-06"),
    ("Ishita Kapoor", "Pune", "Maharashtra", "Retail", "2025-08-18"),
    ("Varun Bhatia", "Delhi", "Delhi", "Retail", "2025-10-02"),
    ("Tanvi Saxena", "Hyderabad", "Telangana", "Wholesale", "2025-11-28"),
]

# Synthetic Indian e-commerce catalog with INR prices.
PRODUCTS: list[tuple[str, str, str, float, float, int]] = [
    ("boAt Rockerz 450 Headphones", "Electronics", "Audio", 1999.0, 1150.0, 120),
    ("Noise ColorFit Pro Smartwatch", "Electronics", "Wearables", 3499.0, 2100.0, 85),
    ("Portronics Konnect USB-C Hub", "Electronics", "Accessories", 1299.0, 680.0, 200),
    ("Zebronics Mechanical Keyboard", "Electronics", "Peripherals", 2499.0, 1450.0, 65),
    ("Mi 20000mAh Power Bank", "Electronics", "Power", 2199.0, 1300.0, 140),
    ("Fabindia Cotton Kurta", "Fashion", "Ethnic Wear", 1799.0, 850.0, 90),
    ("Biba Printed Anarkali Set", "Fashion", "Ethnic Wear", 3299.0, 1650.0, 55),
    ("Allen Solly Formal Shirt", "Fashion", "Apparel", 2299.0, 1100.0, 110),
    ("Bata Leather Loafers", "Fashion", "Footwear", 2799.0, 1400.0, 75),
    ("Wildcraft 45L Rucksack", "Fashion", "Bags", 2999.0, 1550.0, 60),
    ("Prestige Induction Cooktop", "Home & Kitchen", "Appliances", 3699.0, 2200.0, 45),
    ("Milton Thermosteel Flask 1L", "Home & Kitchen", "Drinkware", 1099.0, 520.0, 180),
    ("Borosil Glass Tiffin Set", "Home & Kitchen", "Storage", 1499.0, 740.0, 130),
    ("Cello Opalware Dinner Set", "Home & Kitchen", "Dining", 2899.0, 1500.0, 50),
    ("Tata Tea Gold 1kg", "Groceries", "Beverages", 599.0, 390.0, 250),
    ("Fortune Basmati Rice 5kg", "Groceries", "Staples", 749.0, 510.0, 220),
    ("Organic India Tulsi Green Tea", "Groceries", "Beverages", 449.0, 240.0, 190),
    ("Amul Pure Ghee 1L", "Groceries", "Dairy", 699.0, 495.0, 160),
]

ALT_CITIES = [
    "Mumbai",
    "Bengaluru",
    "Delhi",
    "Hyderabad",
    "Pune",
    "Chennai",
    "Kolkata",
    "Ahmedabad",
    "Jaipur",
]

PAYMENT_METHODS = ["UPI", "Card", "COD", "NetBanking"]
RETURN_REASONS = [
    "Size mismatch",
    "Damaged in transit",
    "Defective item",
    "Changed mind",
]


def _make_email(name: str, idx: int) -> str:
    slug = name.lower().replace(" ", ".")
    return f"{slug}.{idx}@example.in"


def _seed_customers(conn: sqlite3.Connection) -> int:
    rows = [
        (i, name, _make_email(name, i), city, state, segment, signup_date)
        for i, (name, city, state, segment, signup_date) in enumerate(CUSTOMERS, start=1)
    ]
    conn.executemany(
        """
        INSERT INTO customers (
            customer_id, name, email, city, state, segment, signup_date
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )
    return len(rows)


def _seed_products(conn: sqlite3.Connection) -> int:
    rows = [
        (i, name, cat, subcat, list_p, cost_p, stock)
        for i, (name, cat, subcat, list_p, cost_p, stock) in enumerate(PRODUCTS, start=1)
    ]
    conn.executemany(
        """
        INSERT INTO products (
            product_id, product_name, category, sub_category,
            list_price, cost_price, stock_qty
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )
    return len(rows)


def _generate_order_dates(rng: random.Random) -> list[date]:
    """Generate 90 order dates spanning FY 2024-25 and FY 2025-26.

    Includes late-March boundary orders so order_date vs delivery_date
    crosses the April 1 Indian fiscal-year boundary.
    """
    dates: list[date] = [
        # Boundary dates in late March (FY 2024-25) delivered in April (FY 2025-26)
        date(2025, 3, 29),
        date(2025, 3, 30),
        date(2025, 3, 31),
        # Boundary dates in late March (FY 2025-26)
        date(2026, 3, 28),
        date(2026, 3, 30),
    ]
    fy25_start = date(2024, 4, 1)
    fy26_end = date(2026, 3, 31)
    span_days = (fy26_end - fy25_start).days
    while len(dates) < 90:
        dates.append(fy25_start + timedelta(days=rng.randint(0, span_days)))
    dates.sort()
    return dates


def _seed_orders_and_items(
    conn: sqlite3.Connection, rng: random.Random
) -> tuple[int, int, int]:
    order_dates = _generate_order_dates(rng)
    orders_rows: list[tuple[object, ...]] = []
    items_rows: list[tuple[object, ...]] = []
    returns_rows: list[tuple[object, ...]] = []

    item_id = 1
    return_id = 1

    for order_id, order_dt in enumerate(order_dates, start=1):
        cust_idx = rng.randint(1, len(CUSTOMERS))
        cust_city = CUSTOMERS[cust_idx - 1][2 - 1]  # index 1 is city
        # ~20% of orders ship to a different city (gift / workplace orders).
        if rng.random() < 0.20:
            shipping_city = rng.choice([c for c in ALT_CITIES if c != cust_city])
        else:
            shipping_city = cust_city

        # Ensure late-March boundary orders are completed/delivered in April.
        if order_dt.month == 3 and order_dt.day >= 28:
            status = "delivered"
            delivery_dt = (order_dt + timedelta(days=4)).isoformat()
        else:
            status = rng.choices(
                ["completed", "delivered", "returned", "cancelled", "pending"],
                weights=[0.42, 0.30, 0.11, 0.10, 0.07],
                k=1,
            )[0]
            if status in ("cancelled", "pending"):
                delivery_dt = None
            else:
                delivery_dt = (order_dt + timedelta(days=rng.randint(2, 7))).isoformat()

        # 1 to 3 distinct items per order
        num_items = rng.randint(1, 3)
        chosen_products = rng.sample(range(1, len(PRODUCTS) + 1), k=num_items)

        gross_amount = 0.0
        for prod_id in chosen_products:
            _, _, _, list_price, _, _ = PRODUCTS[prod_id - 1]
            qty = rng.randint(1, 4)
            # Small seasonal price variation from catalog list_price
            unit_price = round(list_price * rng.choice([0.95, 1.0, 1.0]), 2)
            line_total = round(unit_price * qty, 2)
            gross_amount += line_total
            items_rows.append(
                (item_id, order_id, prod_id, qty, unit_price, line_total)
            )
            item_id += 1

        gross_amount = round(gross_amount, 2)
        discount_pct = rng.choice([0.0, 0.05, 0.10, 0.15])
        discount_amount = round(gross_amount * discount_pct, 2)
        net_amount = round(gross_amount - discount_amount, 2)
        payment = rng.choices(PAYMENT_METHODS, weights=[0.48, 0.25, 0.17, 0.10], k=1)[0]

        orders_rows.append(
            (
                order_id,
                cust_idx,
                order_dt.isoformat(),
                delivery_dt,
                status,
                gross_amount,
                discount_amount,
                net_amount,
                payment,
                shipping_city,
            )
        )

        if status == "returned":
            ret_dt = (order_dt + timedelta(days=rng.randint(8, 16))).isoformat()
            reason = rng.choice(RETURN_REASONS)
            returns_rows.append((return_id, order_id, ret_dt, reason, net_amount))
            return_id += 1

    conn.executemany(
        """
        INSERT INTO orders (
            order_id, customer_id, order_date, delivery_date, status,
            gross_amount, discount_amount, net_amount, payment_method, shipping_city
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        orders_rows,
    )
    conn.executemany(
        """
        INSERT INTO order_items (
            item_id, order_id, product_id, quantity, unit_price, line_total
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        items_rows,
    )
    conn.executemany(
        """
        INSERT INTO returns (
            return_id, order_id, return_date, reason, refund_amount
        ) VALUES (?, ?, ?, ?, ?)
        """,
        returns_rows,
    )
    return len(orders_rows), len(items_rows), len(returns_rows)


def seed_database(
    db_path: str | Path = DEFAULT_DB_PATH,
    *,
    reset: bool = True,
    seed: int = 42,
) -> dict[str, int]:
    """Create and populate the SQLite e-commerce database.

    Args:
        db_path: Target SQLite file path. Parent directories are created.
        reset: If True, remove any existing file at ``db_path`` before seeding.
        seed: Random seed for reproducible synthetic rows.

    Returns:
        Mapping of table name to inserted row count.
    """
    target = Path(db_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if reset and target.exists():
        target.unlink()

    rng = random.Random(seed)
    conn = sqlite3.connect(target)
    try:
        conn.executescript(SCHEMA_SQL)
        n_customers = _seed_customers(conn)
        n_products = _seed_products(conn)
        n_orders, n_items, n_returns = _seed_orders_and_items(conn, rng)
        conn.commit()
    finally:
        conn.close()

    return {
        "customers": n_customers,
        "products": n_products,
        "orders": n_orders,
        "order_items": n_items,
        "returns": n_returns,
    }


def main() -> None:
    """CLI entry point to seed ``data/shop.db``."""
    parser = argparse.ArgumentParser(description="Seed ClarifySQL sample database.")
    parser.add_argument(
        "--db-path",
        type=Path,
        default=DEFAULT_DB_PATH,
        help="Path to the SQLite database file (default: data/shop.db).",
    )
    args = parser.parse_args()
    counts = seed_database(args.db_path, reset=True)
    summary = ", ".join(f"{table}={count}" for table, count in counts.items())
    print(f"Seeded {args.db_path}: {summary}")


if __name__ == "__main__":
    main()
