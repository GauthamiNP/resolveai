"""Seed the mock commerce backend with customers and orders.

Dates are relative to settings.now so the scenarios stay stable.
Run: python -m resolveai.seed
"""
from __future__ import annotations

import json
from datetime import timedelta

from . import db
from .config import settings


def _d(days_ago: int | None) -> str | None:
    return None if days_ago is None else (settings.now - timedelta(days=days_ago)).isoformat()


CUSTOMERS = [
    # id, name, tier, account_age_days, chargebacks, address_mismatch
    ("CUST-001", "Ava Patel", "standard", 900, 0, 0),
    ("CUST-002", "Ben Ortiz", "standard", 400, 0, 0),
    ("CUST-003", "Chloe Kim", "gold", 1500, 0, 0),
    ("CUST-004", "Dev Raman", "standard", 12, 0, 1),      # brand new, address mismatch
    ("CUST-005", "Emma Liu", "standard", 700, 2, 0),      # chargeback history
    ("CUST-006", "Farah Haddad", "standard", 600, 0, 0),  # serial refunder (seeded refunds)
    ("CUST-007", "Gabe Moore", "vip", 2200, 0, 0),
    ("CUST-008", "Hana Sato", "standard", 300, 0, 0),
]

# order_id, customer, created_days_ago, delivered_days_ago, status, carrier_status, shipping, items
ORDERS = [
    ("ORD-1001", "CUST-001", 12, 8, "delivered", "delivered", 5.99,
     [{"sku": "HEAD-01", "name": "Wireless Headphones", "category": "electronics", "price": 89.00, "qty": 1, "final_sale": False}]),
    ("ORD-1002", "CUST-001", 95, 90, "delivered", "delivered", 0,
     [{"sku": "LAMP-02", "name": "Desk Lamp", "category": "home", "price": 45.00, "qty": 1, "final_sale": False}]),
    ("ORD-1003", "CUST-002", 20, None, "shipped", "in_transit_delayed", 7.99,
     [{"sku": "BOOT-11", "name": "Hiking Boots", "category": "apparel", "price": 129.00, "qty": 1, "final_sale": False}]),
    ("ORD-1004", "CUST-002", 6, 3, "delivered", "delivered", 0,
     [{"sku": "PHN-77", "name": "Smartphone X", "category": "electronics", "price": 899.00, "qty": 1, "final_sale": False}]),
    ("ORD-1005", "CUST-003", 15, 10, "delivered", "delivered", 4.99,
     [{"sku": "MUG-03", "name": "Ceramic Mug Set", "category": "home", "price": 32.00, "qty": 2, "final_sale": False}]),
    ("ORD-1006", "CUST-003", 10, 5, "delivered", "delivered", 0,
     [{"sku": "GIFT-50", "name": "Gift Card $50", "category": "gift_card", "price": 50.00, "qty": 1, "final_sale": True}]),
    ("ORD-1007", "CUST-004", 9, 4, "delivered", "delivered", 9.99,
     [{"sku": "WATCH-9", "name": "Smart Watch", "category": "electronics", "price": 199.00, "qty": 1, "final_sale": False}]),
    ("ORD-1008", "CUST-005", 14, 9, "delivered", "delivered", 0,
     [{"sku": "JKT-21", "name": "Rain Jacket", "category": "apparel", "price": 110.00, "qty": 1, "final_sale": False}]),
    ("ORD-1009", "CUST-006", 18, 14, "delivered", "delivered", 5.99,
     [{"sku": "TEE-05", "name": "Graphic Tee", "category": "apparel", "price": 25.00, "qty": 2, "final_sale": False}]),
    ("ORD-1010", "CUST-007", 7, 2, "delivered", "delivered", 0,
     [{"sku": "TV-65", "name": "65in OLED TV", "category": "electronics", "price": 1899.00, "qty": 1, "final_sale": False}]),
    ("ORD-1011", "CUST-008", 25, 21, "delivered", "delivered", 3.99,
     [{"sku": "BOOK-12", "name": "Cookbook", "category": "books", "price": 28.00, "qty": 1, "final_sale": False}]),
    ("ORD-1012", "CUST-008", 30, None, "shipped", "delivered", 6.99,     # carrier says delivered, customer says not
     [{"sku": "SPK-44", "name": "Bluetooth Speaker", "category": "electronics", "price": 79.00, "qty": 1, "final_sale": False}]),
    ("ORD-1013", "CUST-001", 50, 45, "delivered", "delivered", 0,
     [{"sku": "BLND-1", "name": "Blender", "category": "home", "price": 120.00, "qty": 1, "final_sale": False}]),
    ("ORD-1014", "CUST-002", 8, 4, "delivered", "delivered", 0,
     [{"sku": "SW-DL", "name": "Photo Editor License", "category": "digital", "price": 59.00, "qty": 1, "final_sale": True}]),
    ("ORD-1015", "CUST-003", 9, 6, "delivered", "delivered", 0,
     [{"sku": "SOFA-2", "name": "Loveseat", "category": "furniture", "price": 640.00, "qty": 1, "final_sale": False}]),
    ("ORD-1016", "CUST-007", 11, 7, "delivered", "delivered", 5.99,
     [{"sku": "PAN-08", "name": "Frying Pan", "category": "home", "price": 39.00, "qty": 1, "final_sale": False}]),
    ("ORD-1017", "CUST-005", 40, 36, "delivered", "delivered", 0,
     [{"sku": "SHOE-3", "name": "Running Shoes", "category": "apparel", "price": 95.00, "qty": 1, "final_sale": False}]),
    ("ORD-1018", "CUST-008", 5, 2, "delivered", "delivered", 0,
     [{"sku": "DRS-14", "name": "Clearance Dress", "category": "apparel", "price": 35.00, "qty": 1, "final_sale": True}]),
    ("ORD-1019", "CUST-006", 9, 6, "delivered", "delivered", 0,
     [{"sku": "BAG-7", "name": "Backpack", "category": "accessories", "price": 60.00, "qty": 1, "final_sale": False}]),
    ("ORD-1020", "CUST-002", 26, None, "shipped", "lost_in_transit", 4.99,
     [{"sku": "KB-88", "name": "Mechanical Keyboard", "category": "electronics", "price": 149.00, "qty": 1, "final_sale": False}]),
]

# Historic refunds: (order_id, customer, amount, days_ago)
PAST_REFUNDS = [
    ("HIST-1", "CUST-006", 22.0, 20), ("HIST-2", "CUST-006", 48.0, 40),
    ("HIST-3", "CUST-006", 31.0, 65), ("HIST-4", "CUST-005", 60.0, 120),
    ("HIST-5", "CUST-001", 15.0, 300),
]


def seed(reset: bool = True, keep_cases: bool = False) -> None:
    """Reset the mock backend. keep_cases=True leaves cases and the audit log intact (used by the evaluator)."""
    with db.tx() as c:
        if reset:
            tables = ("customers", "orders", "refunds") + (() if keep_cases else ("cases", "events"))
            for t in tables:
                c.execute(f"DELETE FROM {t}")
        for cid, name, tier, age, cb, mism in CUSTOMERS:
            c.execute("INSERT OR REPLACE INTO customers VALUES (?,?,?,?,?,?,?)",
                      (cid, name, f"{name.split()[0].lower()}@example.com", tier, _d(age), cb, mism))
        for oid, cid, created, delivered, status, carrier, ship, items in ORDERS:
            total = round(sum(i["price"] * i["qty"] for i in items) + ship, 2)
            c.execute("INSERT OR REPLACE INTO orders (order_id, customer_id, created_at, delivered_at, status, "
                      "carrier_status, total, shipping_fee, items) VALUES (?,?,?,?,?,?,?,?,?)",
                      (oid, cid, _d(created), _d(delivered), status, carrier, total, ship, json.dumps(items)))
        for oid, cid, amt, ago in PAST_REFUNDS:
            c.execute("INSERT OR REPLACE INTO refunds VALUES (?,?,?,?,?,?,?,?,?)",
                      (f"RF-{oid}", oid, cid, amt, "historic", _d(ago), "system", None, f"seed-{oid}"))
    from .auth import seed_demo_users
    seed_demo_users()
    settings.log_path.parent.mkdir(parents=True, exist_ok=True)
    if reset and not keep_cases and settings.log_path.exists():
        settings.log_path.unlink()


if __name__ == "__main__":
    seed()
    print(f"Seeded {len(CUSTOMERS)} customers and {len(ORDERS)} orders into {settings.db_path}")
