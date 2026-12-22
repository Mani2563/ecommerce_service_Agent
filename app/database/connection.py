import os
import ssl
from pathlib import Path

import pymysql
from dotenv import load_dotenv
from pymysql.cursors import DictCursor

# Load .env from the project root (mcp-agent-demo/.env) regardless of working directory.
_ENV_PATH = Path(__file__).resolve().parents[2] / ".env"
load_dotenv(dotenv_path=_ENV_PATH)

MYSQL_HOST = os.getenv("MYSQL_HOST", "")
MYSQL_PORT = int(os.getenv("MYSQL_PORT", "3306"))
MYSQL_USER = os.getenv("MYSQL_USER", "")
MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD", "")
MYSQL_DATABASE = os.getenv("MYSQL_DATABASE", "")
MYSQL_SSL = os.getenv("MYSQL_SSL", "false").strip().lower() in {"1", "true", "yes"}
MYSQL_SSL_CA = os.getenv("MYSQL_SSL_CA", "").strip()

CHAT_HISTORY_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS chat_history (
    id INT AUTO_INCREMENT PRIMARY KEY,
    customer_id VARCHAR(32) NOT NULL,
    thread_id VARCHAR(64) NOT NULL,
    role ENUM('user', 'assistant') NOT NULL,
    content TEXT NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_chat_customer_created (customer_id, id),
    CONSTRAINT fk_chat_customer
        FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
        ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""

EMAIL_NOTIFICATIONS_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS email_notifications (
    id INT AUTO_INCREMENT PRIMARY KEY,
    customer_email VARCHAR(160) NOT NULL,
    subject VARCHAR(255) NOT NULL,
    body TEXT NOT NULL,
    sent_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""

PRODUCTS_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS products (
    product_id VARCHAR(32) PRIMARY KEY,
    name VARCHAR(160) NOT NULL,
    slug VARCHAR(80) NOT NULL UNIQUE,
    category VARCHAR(80) NOT NULL,
    description TEXT NOT NULL,
    price DECIMAL(10, 2) NOT NULL,
    stock_quantity INT NOT NULL DEFAULT 0
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""

DEFAULT_PRODUCTS = (
    ("PROD_01", "Laptop", "laptop", "Electronics", "15.6-inch FHD laptop with 16GB RAM and 512GB NVMe SSD.", 55000.00, 10),
    ("PROD_02", "Smartphone", "smartphone", "Mobile & Tablets", "6.5-inch AMOLED 5G smartphone with 128GB storage.", 25000.00, 25),
    ("PROD_03", "Headphones", "headphones", "Audio", "Wireless over-ear headphones with deep bass and 30h battery.", 2000.00, 50),
    ("PROD_04", "Keyboard", "keyboard", "Accessories", "Responsive wireless keyboard with quiet tactile keys.", 1500.00, 30),
    ("PROD_05", "Mouse", "mouse", "Accessories", "Ergonomic 1600 DPI wireless optical mouse.", 800.00, 40),
    ("PROD_06", "Monitor", "monitor", "Electronics", "24-inch IPS Full HD monitor with ultra-thin bezels.", 12000.00, 15),
    ("PROD_07", "Printer", "printer", "Office", "All-in-one Wi-Fi color inkjet printer for home and office.", 8000.00, 8),
    ("PROD_08", "Tablet", "tablet", "Mobile & Tablets", "11-inch HD tablet with stylus support and all-day battery.", 18000.00, 12),
    ("PROD_09", "Speaker", "speaker", "Audio", "Portable Bluetooth speaker with 360-degree stereo sound.", 3500.00, 20),
    ("PROD_10", "Smartwatch", "smartwatch", "Wearables", "AMOLED fitness smartwatch with heart-rate and SpO2 tracking.", 7000.00, 18),
)

_chat_table_initialized = False
_delivery_columns_initialized = False
_email_table_initialized = False
_products_table_initialized = False
_customer_auth_columns_initialized = False


def normalize_order_id(order_id: str | int) -> str:
    """Normalize order IDs like 'ORD_1003' or 1003 to the DB key format."""
    raw = str(order_id).strip().upper()
    if raw.startswith("ORD_"):
        return raw
    if raw.isdigit():
        return f"ORD_{int(raw)}"
    return raw


def get_connection(include_db: bool = True) -> pymysql.connections.Connection:
    """Create a MySQL connection configured with DictCursor and manual commits."""
    params: dict = {
        "host": MYSQL_HOST,
        "port": MYSQL_PORT,
        "user": MYSQL_USER,
        "password": MYSQL_PASSWORD,
        "charset": "utf8mb4",
        "cursorclass": DictCursor,
        "autocommit": False,
    }
    if include_db:
        params["database"] = MYSQL_DATABASE
    if MYSQL_SSL:
        ca_path = MYSQL_SSL_CA
        if ca_path and not Path(ca_path).is_absolute():
            ca_path = str(_ENV_PATH.parent / ca_path)
        params["ssl"] = (
            ssl.create_default_context(cafile=ca_path)
            if ca_path
            else ssl.create_default_context()
        )
    return pymysql.connect(**params)


def ensure_chat_history_table() -> None:
    """Create chat_history automatically if missing without wiping existing tables."""
    global _chat_table_initialized
    if _chat_table_initialized:
        return

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(CHAT_HISTORY_TABLE_DDL)
        conn.commit()
        _chat_table_initialized = True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def ensure_delivery_columns() -> None:
    """Safely add delivery confirmation/rescheduling/OFD columns to orders if missing."""
    global _delivery_columns_initialized
    if _delivery_columns_initialized:
        return

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT COLUMN_NAME
                FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_SCHEMA = %s
                  AND TABLE_NAME = 'orders'
                  AND COLUMN_NAME IN ('delivery_confirmed', 'rescheduled_date', 'ofd_email_sent')
                """,
                (MYSQL_DATABASE,),
            )
            existing = {row["COLUMN_NAME"] for row in cursor.fetchall()}
            if "delivery_confirmed" not in existing:
                cursor.execute(
                    "ALTER TABLE orders ADD COLUMN delivery_confirmed BOOLEAN DEFAULT NULL"
                )
            if "rescheduled_date" not in existing:
                cursor.execute(
                    "ALTER TABLE orders ADD COLUMN rescheduled_date DATE NULL"
                )
            if "ofd_email_sent" not in existing:
                cursor.execute(
                    "ALTER TABLE orders ADD COLUMN ofd_email_sent BOOLEAN NOT NULL DEFAULT FALSE"
                )
        conn.commit()
        _delivery_columns_initialized = True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def ensure_email_notifications_table() -> None:
    """Create email_notifications table automatically if missing."""
    global _email_table_initialized
    if _email_table_initialized:
        return

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(EMAIL_NOTIFICATIONS_TABLE_DDL)
        conn.commit()
        _email_table_initialized = True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def ensure_products_table() -> None:
    """Create products table if missing and seed the default 10 products if empty."""
    global _products_table_initialized
    if _products_table_initialized:
        return

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(PRODUCTS_TABLE_DDL)
            cursor.execute("SELECT COUNT(*) AS cnt FROM products")
            if cursor.fetchone()["cnt"] == 0:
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
        _products_table_initialized = True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def ensure_customer_auth_columns() -> None:
    """Safely add username, password_hash, and account_type columns to customers."""
    global _customer_auth_columns_initialized
    if _customer_auth_columns_initialized:
        return

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT COLUMN_NAME
                FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_SCHEMA = %s
                  AND TABLE_NAME = 'customers'
                  AND COLUMN_NAME IN ('username', 'password_hash', 'account_type')
                """,
                (MYSQL_DATABASE,),
            )
            existing = {row["COLUMN_NAME"] for row in cursor.fetchall()}
            if "username" not in existing:
                cursor.execute(
                    "ALTER TABLE customers ADD COLUMN username VARCHAR(60) NULL UNIQUE"
                )
            if "password_hash" not in existing:
                cursor.execute(
                    "ALTER TABLE customers ADD COLUMN password_hash VARCHAR(200) NULL"
                )
            if "account_type" not in existing:
                cursor.execute(
                    "ALTER TABLE customers ADD COLUMN account_type VARCHAR(16) NOT NULL DEFAULT 'NORMAL'"
                )
        conn.commit()
        _customer_auth_columns_initialized = True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
