import re
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from app.database.connection import (  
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


def init_database() -> None:
    """Create the database, recreate all tables cleanly, and load catalog products."""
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

    # 2. Drop and recreate tables cleanly inside a single transaction.
    conn = get_connection(include_db=True)
    try:
        with conn.cursor() as cursor:
            for table in TABLE_DROP_ORDER:
                cursor.execute(f"DROP TABLE IF EXISTS `{table}`")

            for ddl in TABLE_DEFINITIONS:
                cursor.execute(ddl)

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
            f"Database '{db_name}' initialized cleanly "
            f"({len(DEFAULT_PRODUCTS)} catalog products ready; no static customers or orders)."
        )
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    init_database()
