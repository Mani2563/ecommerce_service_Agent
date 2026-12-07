import re
import sys
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from backend.db_connection import (  
    CHAT_HISTORY_TABLE_DDL,
    DEFAULT_PRODUCTS,
    EMAIL_NOTIFICATIONS_TABLE_DDL,
    MYSQL_DATABASE,
    PRODUCTS_TABLE_DDL,
    get_connection,
)

TABLE_DROP_ORDER = (
    "products",
    "email_notifications",
    "chat_history",
    "support_tickets",
    "returns_refunds",
    "shipment_events",
    "orders",
    "customers",
)

TABLE_DEFINITIONS = (
    """
    CREATE TABLE customers (
        customer_id VARCHAR(32) PRIMARY KEY,
        name VARCHAR(120) NOT NULL,
        username VARCHAR(60) NULL UNIQUE,
        phone VARCHAR(20) NOT NULL UNIQUE,
        email VARCHAR(160) NOT NULL,
        default_address TEXT NOT NULL,
        password_hash VARCHAR(200) NULL,
        account_type VARCHAR(16) NOT NULL DEFAULT 'NORMAL'
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE orders (
        order_id VARCHAR(32) PRIMARY KEY,
        customer_id VARCHAR(32) NOT NULL,
        item_name VARCHAR(200) NOT NULL,
        category VARCHAR(80) NOT NULL,
        amount DECIMAL(10, 2) NOT NULL,
        status VARCHAR(40) NOT NULL,
        shipping_address TEXT NOT NULL,
        order_date DATETIME NOT NULL,
        delivered_at DATETIME NULL,
        return_window_days INT NOT NULL DEFAULT 7,
        delivery_confirmed BOOLEAN DEFAULT NULL,
        rescheduled_date DATE NULL,
        ofd_email_sent BOOLEAN NOT NULL DEFAULT FALSE,
        CONSTRAINT fk_orders_customer
            FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
            ON DELETE RESTRICT ON UPDATE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE shipment_events (
        event_id INT AUTO_INCREMENT PRIMARY KEY,
        order_id VARCHAR(32) NOT NULL,
        status VARCHAR(40) NOT NULL,
        location VARCHAR(160) NOT NULL,
        details TEXT NOT NULL,
        eta VARCHAR(80) NULL,
        updated_at DATETIME NOT NULL,
        CONSTRAINT fk_shipment_order
            FOREIGN KEY (order_id) REFERENCES orders(order_id)
            ON DELETE CASCADE ON UPDATE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE returns_refunds (
        refund_id VARCHAR(32) PRIMARY KEY,
        order_id VARCHAR(32) NOT NULL UNIQUE,
        customer_id VARCHAR(32) NOT NULL,
        request_type VARCHAR(40) NOT NULL,
        reason TEXT NOT NULL,
        amount DECIMAL(10, 2) NOT NULL,
        status VARCHAR(40) NOT NULL,
        created_at DATETIME NOT NULL,
        CONSTRAINT fk_refund_order
            FOREIGN KEY (order_id) REFERENCES orders(order_id)
            ON DELETE RESTRICT ON UPDATE CASCADE,
        CONSTRAINT fk_refund_customer
            FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
            ON DELETE RESTRICT ON UPDATE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE support_tickets (
        ticket_id VARCHAR(32) PRIMARY KEY,
        order_id VARCHAR(32) NULL,
        customer_id VARCHAR(32) NOT NULL,
        issue TEXT NOT NULL,
        priority VARCHAR(20) NOT NULL,
        status VARCHAR(40) NOT NULL,
        created_at DATETIME NOT NULL,
        CONSTRAINT fk_ticket_order
            FOREIGN KEY (order_id) REFERENCES orders(order_id)
            ON DELETE SET NULL ON UPDATE CASCADE,
        CONSTRAINT fk_ticket_customer
            FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
            ON DELETE RESTRICT ON UPDATE CASCADE
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    CHAT_HISTORY_TABLE_DDL,
    EMAIL_NOTIFICATIONS_TABLE_DDL,
)


def _validate_identifier(name: str) -> str:
    """Ensure the database name is a safe SQL identifier before interpolation."""
    if not re.fullmatch(r"[A-Za-z0-9_]+", name):
        raise ValueError(f"Unsafe MySQL database identifier: {name!r}")
    return name


def _build_seed_data(now: datetime) -> tuple[list[tuple], list[tuple], list[tuple]]:
    """Build deterministic customer, order, and shipment seed rows relative to now."""
    customers = [
        (
            "CUST_101",
            "Manikanta",
            "+91 6302747907",
            "manikantaanandam2563@gmail.com",
            "Flat 402, Sri Sai Residency, Madhapur, Hyderabad, Telangana 500081",
        ),
        (
            "CUST_102",
            "Priya Nair",
            "+91-9845012345",
            "priya.nair@example.in",
            "18, 12th Main Road, Indiranagar, Bengaluru, Karnataka 560038",
        ),
        (
            "CUST_103",
            "Rohan Kulkarni",
            "+91-9765432109",
            "rohan.kulkarni@example.in",
            "B-12, Kothrud Enclave, Paud Road, Pune, Maharashtra 411038",
        ),
    ]

    orders = [
        # Customer 1: PLACED (cancellable, address editable)
        (
            "ORD_1001",
            "CUST_101",
            "Logitech MX Master 3S Wireless Mouse",
            "Electronics",
            Decimal("8995.00"),
            "PLACED",
            "Flat 402, Sri Sai Residency, Madhapur, Hyderabad, Telangana 500081",
            now - timedelta(hours=3),
            None,
            7,
        ),
        # Customer 1: DELIVERED 4 days ago, Electronics, 7-day window (eligible for refund/replacement)
        (
            "ORD_1002",
            "CUST_101",
            "Sony WH-CH720N Noise Cancelling Headphones",
            "Electronics",
            Decimal("9490.00"),
            "DELIVERED",
            "Flat 402, Sri Sai Residency, Madhapur, Hyderabad, Telangana 500081",
            now - timedelta(days=7),
            now - timedelta(days=4),
            7,
        ),
        # Customer 1: SHIPPED (tracking available, cancellation & address change blocked)
        (
            "ORD_1003",
            "CUST_101",
            "Keychron K2 Pro Mechanical Keyboard",
            "Electronics",
            Decimal("10499.00"),
            "SHIPPED",
            "Plot 19, Financial District, Nanakramguda, Hyderabad, Telangana 500032",
            now - timedelta(days=2),
            None,
            7,
        ),
        # Customer 1: DELIVERED 22 days ago, Electronics, 7-day window (outside return window -> ticket escalation)
        (
            "ORD_1004",
            "CUST_101",
            "Samsung T7 1TB Portable SSD",
            "Electronics",
            Decimal("8299.00"),
            "DELIVERED",
            "Flat 402, Sri Sai Residency, Madhapur, Hyderabad, Telangana 500081",
            now - timedelta(days=26),
            now - timedelta(days=22),
            7,
        ),
        # Customer 2: OUT_FOR_DELIVERY (multi-user ownership + live delivery partner details)
        (
            "ORD_1005",
            "CUST_102",
            "Philips Air Fryer HD9200/90",
            "Home Appliances",
            Decimal("6999.00"),
            "OUT_FOR_DELIVERY",
            "18, 12th Main Road, Indiranagar, Bengaluru, Karnataka 560038",
            now - timedelta(days=2),
            None,
            7,
        ),
        # Customer 3: PACKED (cancellable, address editable)
        (
            "ORD_1006",
            "CUST_103",
            "Anker 65W GaN Prime Fast Charger",
            "Electronics",
            Decimal("3499.00"),
            "PACKED",
            "B-12, Kothrud Enclave, Paud Road, Pune, Maharashtra 411038",
            now - timedelta(days=1),
            None,
            7,
        ),
    ]

    shipment_events = [
        # ORD_1001 (PLACED)
        (
            "ORD_1001",
            "PLACED",
            "Hyderabad Fulfillment Center, Shamshabad",
            "Order confirmed and queued for warehouse picking (Delhivery AWB: DLH8841201).",
            (now + timedelta(days=3)).strftime("%Y-%m-%d 18:00"),
            now - timedelta(hours=3),
        ),
        # ORD_1002 (DELIVERED 4 days ago)
        (
            "ORD_1002",
            "SHIPPED",
            "Bhiwandi Mega Sortation Hub, Mumbai",
            "Dispatched via BlueDart Air Express (AWB: BD4490123).",
            "Delivered",
            now - timedelta(days=6),
        ),
        (
            "ORD_1002",
            "DELIVERED",
            "Madhapur Delivery Station, Hyderabad",
            "Delivered to customer in person; OTP verified at doorstep.",
            "Delivered",
            now - timedelta(days=4),
        ),
        # ORD_1003 (SHIPPED)
        (
            "ORD_1003",
            "PACKED",
            "Bengaluru Electronic City Warehouse",
            "Quality checked, sealed, and handed over to XpressBees Express.",
            (now + timedelta(days=1)).strftime("%Y-%m-%d 20:00"),
            now - timedelta(days=1, hours=12),
        ),
        (
            "ORD_1003",
            "SHIPPED",
            "Kurnool Linehaul Transit Hub, NH-44",
            "In transit toward Hyderabad Shamshabad Sortation Hub (AWB: XB7712098).",
            (now + timedelta(days=1)).strftime("%Y-%m-%d 20:00"),
            now - timedelta(hours=5),
        ),
        # ORD_1004 (DELIVERED 22 days ago)
        (
            "ORD_1004",
            "SHIPPED",
            "Chennai Guindy Hub, Tamil Nadu",
            "Dispatched via BlueDart Surface (AWB: BD3301984).",
            "Delivered",
            now - timedelta(days=24),
        ),
        (
            "ORD_1004",
            "DELIVERED",
            "Madhapur Delivery Station, Hyderabad",
            "Delivered to security desk as requested by recipient.",
            "Delivered",
            now - timedelta(days=22),
        ),
        # ORD_1005 (OUT_FOR_DELIVERY - Customer 2)
        (
            "ORD_1005",
            "SHIPPED",
            "Nelamangala Regional Hub, Bengaluru",
            "Arrived at city sortation facility via Shadowfax Express (AWB: SFX902341).",
            now.strftime("%Y-%m-%d 19:30"),
            now - timedelta(hours=10),
        ),
        (
            "ORD_1005",
            "OUT_FOR_DELIVERY",
            "Indiranagar Last-Mile Hub, Bengaluru",
            "Out for delivery with delivery partner Karthik R. (Phone: +91-9900112233, PIN required).",
            f"Today by { (now + timedelta(hours=3)).strftime('%H:%M') }",
            now - timedelta(hours=1),
        ),
        # ORD_1006 (PACKED - Customer 3)
        (
            "ORD_1006",
            "PLACED",
            "Pune Chakan Fulfillment Center",
            "Order confirmed and payment verified.",
            (now + timedelta(days=2)).strftime("%Y-%m-%d 18:00"),
            now - timedelta(days=1),
        ),
        (
            "ORD_1006",
            "PACKED",
            "Pune Chakan Fulfillment Center",
            "Packed and awaiting courier pickup by Ecom Express (AWB: ECO552109).",
            (now + timedelta(days=2)).strftime("%Y-%m-%d 18:00"),
            now - timedelta(hours=6),
        ),
    ]

    return customers, orders, shipment_events


def init_database() -> None:
    """Create the database, recreate all 5 tables, and seed test data."""
    db_name = _validate_identifier(MYSQL_DATABASE)

    # 1. Ensure database exists before connecting directly to it.
    server_conn = get_connection(include_db=False)
    try:
        with server_conn.cursor() as cursor:
            cursor.execute(
                f"CREATE DATABASE IF NOT EXISTS `{db_name}` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
        server_conn.commit()
    finally:
        server_conn.close()

    # 2. Drop, recreate tables, and seed inside a single transaction.
    now = datetime.now().replace(microsecond=0)
    customers, orders, shipment_events = _build_seed_data(now)

    conn = get_connection(include_db=True)
    try:
        with conn.cursor() as cursor:
            for table in TABLE_DROP_ORDER:
                cursor.execute(f"DROP TABLE IF EXISTS `{table}`")

            for ddl in TABLE_DEFINITIONS:
                cursor.execute(ddl)

            cursor.executemany(
                """
                INSERT INTO customers (customer_id, name, phone, email, default_address)
                VALUES (%s, %s, %s, %s, %s)
                """,
                customers,
            )
            cursor.executemany(
                """
                INSERT INTO orders (
                    order_id, customer_id, item_name, category, amount,
                    status, shipping_address, order_date, delivered_at, return_window_days
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                orders,
            )
            cursor.executemany(
                """
                INSERT INTO shipment_events (
                    order_id, status, location, details, eta, updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                shipment_events,
            )
            cursor.execute(PRODUCTS_TABLE_DDL)
            cursor.executemany(
                """
                INSERT INTO products (
                    product_id, name, slug, category, description, price, stock_quantity
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                DEFAULT_PRODUCTS,
            )

        conn.commit()
        print(
            f"Database '{db_name}' initialized and seeded successfully: "
            f"{len(customers)} customers, {len(orders)} orders, "
            f"{len(shipment_events)} shipment events."
        )
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    init_database()
