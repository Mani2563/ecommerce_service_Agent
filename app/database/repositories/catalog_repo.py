import re
import uuid
from datetime import datetime, timedelta
from decimal import Decimal

from app.database.connection import (
    ensure_delivery_columns,
    ensure_products_table,
    get_connection,
)

_ITEM_QTY_PATTERN = re.compile(r"^(?P<name>.+?)\s*\(x(?P<qty>\d+)\)$")


def parse_order_item_quantity(item_name: str) -> tuple[str, int]:
    """Parse an order's item_name label back into (product_name, quantity)."""
    clean = str(item_name or "").strip()
    match = _ITEM_QTY_PATTERN.match(clean)
    if match:
        return match.group("name").strip(), max(1, int(match.group("qty")))
    return clean, 1


def restore_product_stock_for_order(cursor, item_name: str) -> int:
    """Increment products.stock_quantity when an order is cancelled or refunded."""
    product_name, qty = parse_order_item_quantity(item_name)
    if not product_name or qty <= 0:
        return 0
    cursor.execute(
        """
        UPDATE products
        SET stock_quantity = stock_quantity + %s
        WHERE LOWER(name) = LOWER(%s)
        """,
        (qty, product_name),
    )
    return qty if cursor.rowcount > 0 else 0


def get_product_categories() -> list[str]:
    """Return sorted distinct product categories prefixed with 'All'."""
    ensure_products_table()
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("SELECT DISTINCT category FROM products ORDER BY category ASC")
            return ["All", *[row["category"] for row in cursor.fetchall()]]
    finally:
        conn.close()


def get_price_bounds() -> tuple[int, int]:
    """Return dynamic (min_price, max_price) integers across all products in MySQL."""
    ensure_products_table()
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    FLOOR(MIN(price)) AS min_price,
                    CEIL(MAX(price)) AS max_price
                FROM products
                """
            )
            row = cursor.fetchone()
            if not row or row["min_price"] is None or row["max_price"] is None:
                return 0, 1000
            return int(row["min_price"]), int(row["max_price"])
    finally:
        conn.close()


def list_products(
    search_query: str = "",
    category: str = "All",
    min_price: float | None = None,
    max_price: float | None = None,
    in_stock_only: bool = False,
) -> list[dict]:
    """Query the product catalog with search, category, price range, and stock filters."""
    ensure_products_table()
    conditions: list[str] = []
    params: list = []

    clean_search = search_query.strip()
    if clean_search:
        like_term = f"%{clean_search}%"
        conditions.append("(name LIKE %s OR description LIKE %s OR category LIKE %s)")
        params.extend([like_term, like_term, like_term])

    if category and category != "All":
        conditions.append("category = %s")
        params.append(category)

    if min_price is not None:
        conditions.append("price >= %s")
        params.append(Decimal(str(min_price)))

    if max_price is not None:
        conditions.append("price <= %s")
        params.append(Decimal(str(max_price)))

    if in_stock_only:
        conditions.append("stock_quantity > 0")

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT product_id, name, slug, category, description, price, stock_quantity
                FROM products
                {where_sql}
                ORDER BY price ASC, name ASC
                """,
                tuple(params),
            )
            return list(cursor.fetchall())
    finally:
        conn.close()


def _next_order_id(cursor) -> str:
    """Generate the next sequential ORD_xxxx ID."""
    cursor.execute("SELECT order_id FROM orders WHERE order_id LIKE 'ORD_%'")
    max_num = 1000
    for row in cursor.fetchall():
        suffix = str(row["order_id"])[4:]
        if suffix.isdigit():
            max_num = max(max_num, int(suffix))
    return f"ORD_{max_num + 1}"


def place_cart_order(
    customer_id: str,
    cart_items: list[dict],
    shipping_address: str,
    payment_amount: float,
) -> dict:
    """Verify payment & stock, decrement inventory, and create MySQL orders atomically."""
    if not cart_items:
        raise ValueError("Your cart is empty.")

    clean_address = shipping_address.strip()
    if len(clean_address) < 8:
        raise ValueError("Please provide a complete shipping address.")

    ensure_products_table()
    ensure_delivery_columns()

    now = datetime.now().replace(microsecond=0)
    eta = (now + timedelta(days=3)).strftime("%Y-%m-%d 18:00")

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            expected_total = Decimal("0.00")
            verified_lines: list[tuple[dict, int, Decimal]] = []

            for item in cart_items:
                pid = str(item["product_id"]).strip()
                qty = int(item["quantity"])
                if qty <= 0:
                    raise ValueError("Quantity must be at least 1.")

                cursor.execute(
                    """
                    SELECT product_id, name, category, price, stock_quantity
                    FROM products
                    WHERE product_id = %s
                    FOR UPDATE
                    """,
                    (pid,),
                )
                product = cursor.fetchone()
                if not product:
                    raise ValueError(f"Product '{pid}' no longer exists.")
                if product["stock_quantity"] < qty:
                    raise ValueError(
                        f"Only {product['stock_quantity']} unit(s) of {product['name']} available."
                    )

                line_total = Decimal(product["price"]) * qty
                expected_total += line_total
                verified_lines.append((product, qty, line_total))

            paid = Decimal(str(payment_amount)).quantize(Decimal("0.01"))
            if paid != expected_total.quantize(Decimal("0.01")):
                raise ValueError(
                    f"Payment failed! Expected exact total Rs. {expected_total:,.2f}, got Rs. {paid:,.2f}."
                )

            created_order_ids: list[str] = []
            next_num_base = int(_next_order_id(cursor)[4:])

            for idx, (product, qty, line_total) in enumerate(verified_lines):
                cursor.execute(
                    """
                    UPDATE products
                    SET stock_quantity = stock_quantity - %s
                    WHERE product_id = %s AND stock_quantity >= %s
                    """,
                    (qty, product["product_id"], qty),
                )
                if cursor.rowcount == 0:
                    raise ValueError(f"Insufficient stock for {product['name']}.")

                order_id = f"ORD_{next_num_base + idx}"
                item_label = (
                    f"{product['name']} (x{qty})" if qty > 1 else product["name"]
                )
                cursor.execute(
                    """
                    INSERT INTO orders (
                        order_id, customer_id, item_name, category, amount,
                        status, shipping_address, order_date, delivered_at, return_window_days
                    )
                    VALUES (%s, %s, %s, %s, %s, 'PLACED', %s, %s, NULL, 7)
                    """,
                    (
                        order_id,
                        customer_id.strip(),
                        item_label,
                        product["category"],
                        line_total,
                        clean_address,
                        now,
                    ),
                )
                cursor.execute(
                    """
                    INSERT INTO shipment_events (
                        order_id, status, location, details, eta, updated_at
                    )
                    VALUES (%s, 'PLACED', %s, %s, %s, %s)
                    """,
                    (
                        order_id,
                        "Hyderabad Fulfillment Center, Shamshabad",
                        f"Order confirmed via ShopEase Storefront (AWB: DLH{uuid.uuid4().hex[:7].upper()}).",
                        eta,
                        now,
                    ),
                )
                created_order_ids.append(order_id)

        conn.commit()
        return {
            "order_ids": created_order_ids,
            "total": float(expected_total),
            "items_count": sum(q for _, q, _ in verified_lines),
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
