import logging
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

import pymysql
from mcp.server.fastmcp import FastMCP
from pydantic import Field

# Ensure project root resolves `app.*` regardless of caller working directory.
_PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from app.database.connection import get_connection, normalize_order_id  
from app.database.repositories.catalog_repo import restore_product_stock_for_order
from app.database.repositories.orders_repo import reschedule_order_delivery  

# Route all logs to stderr; stdout is reserved strictly for MCP JSON-RPC frames.
logging.basicConfig(
    level=logging.INFO,
    stream=sys.stderr,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("OrdersLogisticsServer")

mcp = FastMCP("OrdersLogisticsServer")

EDITABLE_STATUSES = ("PLACED", "PACKED")
IN_TRANSIT_STATUSES = ("SHIPPED", "OUT_FOR_DELIVERY")


def _fetch_owned_order(
    cursor: pymysql.cursors.DictCursor,
    customer_id: str,
    order_id: str | int,
    for_update: bool = False,
) -> dict | None:
    """Fetch an order only if it belongs to customer_id."""
    norm_order_id = normalize_order_id(order_id)
    lock_clause = " FOR UPDATE" if for_update else ""
    cursor.execute(
        f"SELECT * FROM orders WHERE order_id = %s AND customer_id = %s{lock_clause}",
        (norm_order_id, customer_id.strip()),
    )
    return cursor.fetchone()


@mcp.tool()
def list_customer_orders(
    customer_id: Annotated[str, Field(min_length=1, description="Customer ID, e.g. CUST_101")],
) -> str:
    """List up to 10 most recent orders for a customer."""
    clean_customer_id = customer_id.strip()
    t_sql = time.perf_counter()
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT order_id, item_name, amount, status, order_date
                FROM orders
                WHERE customer_id = %s
                ORDER BY order_date DESC
                LIMIT 10
                """,
                (clean_customer_id,),
            )
            rows = cursor.fetchall()
    finally:
        conn.close()
    logger.info("sql tool=list_customer_orders elapsed=%.4fs rows=%d", time.perf_counter() - t_sql, len(rows))

    if not rows:
        return f"No orders found for customer '{clean_customer_id}'."

    lines = [f"Orders for {clean_customer_id}:"]
    for row in rows:
        lines.append(
            f"- {row['order_id']} | {row['item_name']} | "
            f"Rs. {row['amount']:.2f} | Status: {row['status']} | "
            f"Ordered: {row['order_date']:%Y-%m-%d %H:%M}"
        )
    return "\n".join(lines)


@mcp.tool()
def get_order_details(
    customer_id: Annotated[str, Field(min_length=1, description="Customer ID, e.g. CUST_101")],
    order_id: Annotated[
        str | int | None,
        Field(
            default=None,
            description="Specific Order ID (e.g. ORD_1003), or omit for the latest order",
        ),
    ] = None,
) -> str:
    """Get product, status, delivery ETA, and return eligibility for a specific or latest order."""
    clean_customer_id = customer_id.strip()
    has_order_id = order_id is not None and str(order_id).strip() != ""
    t_sql = time.perf_counter()
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            if has_order_id:
                order = _fetch_owned_order(cursor, clean_customer_id, order_id)  # type: ignore[arg-type]
                if not order:
                    return "Order not found for your account."
            else:
                cursor.execute(
                    """
                    SELECT *
                    FROM orders
                    WHERE customer_id = %s
                    ORDER BY order_date DESC, CAST(SUBSTRING(order_id, 5) AS UNSIGNED) DESC, order_id DESC
                    LIMIT 1
                    """,
                    (clean_customer_id,),
                )
                order = cursor.fetchone()
                if not order:
                    return f"No orders found for customer '{clean_customer_id}'."

            cursor.execute(
                """
                SELECT status, location, details, eta, updated_at
                FROM shipment_events
                WHERE order_id = %s
                ORDER BY updated_at DESC, event_id DESC
                LIMIT 1
                """,
                (order["order_id"],),
            )
            latest_event = cursor.fetchone()
    finally:
        conn.close()

    logger.info(
        "sql tool=get_order_details elapsed=%.4fs order_id=%s",
        time.perf_counter() - t_sql,
        order["order_id"],
    )

    allowed_days = int(order["return_window_days"])
    status = order["status"]
    if status == "DELIVERED" and order["delivered_at"] is not None:
        days_elapsed = max(0, (datetime.now().replace(microsecond=0) - order["delivered_at"]).days)
        if days_elapsed <= allowed_days:
            days_left = allowed_days - days_elapsed
            return_info = (
                f"Eligible for return/replacement ({days_left} day(s) left in "
                f"{allowed_days}-day window; delivered {order['delivered_at']:%Y-%m-%d})."
            )
        else:
            return_info = (
                f"Delivered {days_elapsed} day(s) ago, which exceeds the {allowed_days}-day "
                "return window (requires a human-reviewed support escalation ticket)."
            )
    elif status in ("RETURN_INITIATED", "REPLACEMENT_INITIATED", "CANCELLED"):
        return_info = f"Not returnable (order is currently '{status}')."
    else:
        return_info = (
            f"Returns/replacements are allowed within {allowed_days} days AFTER delivery "
            f"(currently '{status}', so not yet returnable)."
        )

    eta_text = (latest_event["eta"] or "N/A") if latest_event else "N/A"
    location_text = latest_event["location"] if latest_event else "Pending dispatch"
    details_text = latest_event["details"] if latest_event else "Order confirmed."

    return (
        f"Order: {order['order_id']} | Product: {order['item_name']} ({order['category']}) | "
        f"Amount: Rs. {order['amount']:.2f} | Status: {status} | "
        f"Ordered: {order['order_date']:%Y-%m-%d %H:%M}\n"
        f"Delivery ETA: {eta_text} | Location: {location_text} | Details: {details_text}\n"
        f"Return Window: {return_info}"
    )


@mcp.tool()
def track_shipment(
    customer_id: Annotated[str, Field(min_length=1, description="Customer ID")],
    order_id: Annotated[str | int, Field(description="Order ID, e.g. ORD_1003")],
) -> str:
    """Track shipment status, location, details, and ETA for an order."""
    t_sql = time.perf_counter()
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            order = _fetch_owned_order(cursor, customer_id, order_id)
            if not order:
                return "Order not found for your account."

            cursor.execute(
                """
                SELECT status, location, details, eta, updated_at
                FROM shipment_events
                WHERE order_id = %s
                ORDER BY updated_at DESC, event_id DESC
                """,
                (order["order_id"],),
            )
            events = cursor.fetchall()
    finally:
        conn.close()
    logger.info("sql tool=track_shipment elapsed=%.4fs events=%d", time.perf_counter() - t_sql, len(events))

    if not events:
        return (
            f"Order {order['order_id']} ({order['item_name']}) is currently "
            f"'{order['status']}'. No shipment tracking events recorded yet."
        )

    latest = events[0]
    lines = [
        f"Tracking for {order['order_id']} ({order['item_name']}):",
        f"- Current Status: {latest['status']}",
        f"- Location: {latest['location']}",
        f"- Details: {latest['details']}",
        f"- ETA: {latest['eta'] or 'N/A'}",
        f"- Last Updated: {latest['updated_at']:%Y-%m-%d %H:%M}",
    ]
    if len(events) > 1:
        lines.append("History:")
        for ev in events[1:4]:
            lines.append(
                f"  * [{ev['updated_at']:%Y-%m-%d %H:%M}] {ev['status']} "
                f"at {ev['location']} — {ev['details']}"
            )
    return "\n".join(lines)


@mcp.tool()
def cancel_order(
    customer_id: Annotated[str, Field(min_length=1, description="Customer ID")],
    order_id: Annotated[str | int, Field(description="Order ID")],
    reason: Annotated[str, Field(min_length=3, description="Cancellation reason")],
) -> str:
    """Cancel an order only in PLACED or PACKED state."""
    clean_reason = reason.strip()
    if len(clean_reason) < 3:
        return "Cancellation blocked: please provide a valid cancellation reason."

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            order = _fetch_owned_order(cursor, customer_id, order_id, for_update=True)
            if not order:
                return "Order not found for your account."

            status = order["status"]
            if status == "CANCELLED":
                return "Order is already cancelled."

            if status in IN_TRANSIT_STATUSES:
                return (
                    f"Cancellation blocked: Order {order['order_id']} is already '{status}' "
                    "and in transit, so it cannot be cancelled. Please refuse delivery at the "
                    "doorstep when the delivery partner arrives."
                )

            if status == "DELIVERED":
                return (
                    f"Cancellation blocked: Order {order['order_id']} has already been DELIVERED "
                    "and cannot be cancelled. Please request a return or replacement instead."
                )

            if status not in EDITABLE_STATUSES:
                return (
                    f"Cancellation blocked: Order {order['order_id']} is in status '{status}' "
                    "and cannot be cancelled."
                )

            now = datetime.now().replace(microsecond=0)
            cursor.execute(
                "UPDATE orders SET status = 'CANCELLED' WHERE order_id = %s AND customer_id = %s",
                (order["order_id"], order["customer_id"]),
            )
            restored_qty = restore_product_stock_for_order(cursor, order["item_name"])
            cursor.execute(
                """
                INSERT INTO shipment_events (order_id, status, location, details, eta, updated_at)
                VALUES (%s, 'CANCELLED', %s, %s, %s, %s)
                """,
                (
                    order["order_id"],
                    "Customer Support Portal",
                    f"Order cancelled by customer. Reason: {clean_reason}",
                    "Cancelled",
                    now,
                ),
            )
        conn.commit()
        stock_note = (
            f" Restored {restored_qty} unit(s) to product inventory."
            if restored_qty > 0
            else ""
        )
        return (
            f"Order {order['order_id']} ({order['item_name']}) has been cancelled. "
            f"Reason recorded: {clean_reason}.{stock_note}"
        )
    except Exception:
        conn.rollback()
        logger.exception("Error cancelling order %s", order_id)
        raise
    finally:
        conn.close()


@mcp.tool()
def request_refund_or_replacement(
    customer_id: Annotated[str, Field(min_length=1, description="Customer ID")],
    order_id: Annotated[str | int, Field(description="Order ID")],
    request_type: Annotated[Literal["REFUND", "REPLACEMENT"], Field(description="REFUND or REPLACEMENT")],
    reason: Annotated[str, Field(min_length=3, description="Reason for request")],
) -> str:
    """Request a refund or replacement for a delivered order within its return window."""
    clean_reason = reason.strip()
    if len(clean_reason) < 3:
        return "Request blocked: please provide a valid reason for the refund or replacement."

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            order = _fetch_owned_order(cursor, customer_id, order_id, for_update=True)
            if not order:
                return "Order not found for your account."

            norm_order_id = order["order_id"]

            # Idempotency check: return existing request if already initiated.
            cursor.execute(
                "SELECT refund_id, request_type, status FROM returns_refunds WHERE order_id = %s",
                (norm_order_id,),
            )
            existing = cursor.fetchone()
            if existing:
                return (
                    f"A {existing['request_type']} request already exists for order {norm_order_id}: "
                    f"Refund ID {existing['refund_id']} (Status: {existing['status']})."
                )

            if order["status"] != "DELIVERED" or order["delivered_at"] is None:
                return "Refund/replacement is only available for delivered orders."

            now = datetime.now().replace(microsecond=0)
            days_elapsed = (now - order["delivered_at"]).days
            allowed_days = int(order["return_window_days"])
            if days_elapsed > allowed_days:
                return (
                    f"Refund/replacement blocked: Order {norm_order_id} was delivered "
                    f"{days_elapsed} days ago, which exceeds the {allowed_days}-day return window. "
                    "Please offer a support escalation ticket instead."
                )

            refund_id = f"REF-{norm_order_id}"
            new_order_status = (
                "RETURN_INITIATED" if request_type == "REFUND" else "REPLACEMENT_INITIATED"
            )

            try:
                cursor.execute(
                    """
                    INSERT INTO returns_refunds (
                        refund_id, order_id, customer_id, request_type,
                        reason, amount, status, created_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, 'INITIATED', %s)
                    """,
                    (
                        refund_id,
                        norm_order_id,
                        order["customer_id"],
                        request_type,
                        clean_reason,
                        order["amount"],
                        now,
                    ),
                )
            except pymysql.err.IntegrityError:
                conn.rollback()
                cursor.execute(
                    "SELECT refund_id, request_type, status FROM returns_refunds WHERE order_id = %s",
                    (norm_order_id,),
                )
                dup = cursor.fetchone()
                if dup:
                    return (
                        f"A {dup['request_type']} request already exists for order {norm_order_id}: "
                        f"Refund ID {dup['refund_id']} (Status: {dup['status']})."
                    )
                raise

            cursor.execute(
                "UPDATE orders SET status = %s WHERE order_id = %s AND customer_id = %s",
                (new_order_status, norm_order_id, order["customer_id"]),
            )
            restored_qty = (
                restore_product_stock_for_order(cursor, order["item_name"])
                if request_type == "REFUND"
                else 0
            )
        conn.commit()
        stock_note = (
            f" Restored {restored_qty} returned unit(s) to product inventory."
            if restored_qty > 0
            else ""
        )
        return (
            f"{request_type} initiated for order {norm_order_id} ({order['item_name']}). "
            f"Refund ID: {refund_id}, Amount: Rs. {order['amount']:.2f}, Status: INITIATED.{stock_note}"
        )
    except Exception:
        conn.rollback()
        logger.exception("Error processing %s for order %s", request_type, order_id)
        raise
    finally:
        conn.close()


@mcp.tool()
def update_address(
    customer_id: Annotated[str, Field(min_length=1, description="Customer ID")],
    order_id: Annotated[str | int, Field(description="Order ID")],
    new_address: Annotated[str, Field(min_length=10, description="New shipping address")],
) -> str:
    """Update shipping address if order is in PLACED or PACKED state."""
    clean_address = new_address.strip()
    if len(clean_address) < 10:
        return "Address update blocked: please provide a complete shipping address."

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            order = _fetch_owned_order(cursor, customer_id, order_id, for_update=True)
            if not order:
                return "Order not found for your account."

            status = order["status"]
            if status not in EDITABLE_STATUSES:
                return (
                    f"Address update blocked: Order {order['order_id']} is in status '{status}'. "
                    "Shipping address cannot be changed once an order is shipped, out for delivery, "
                    "delivered, or no longer active."
                )

            cursor.execute(
                "UPDATE orders SET shipping_address = %s WHERE order_id = %s AND customer_id = %s",
                (clean_address, order["order_id"], order["customer_id"]),
            )
        conn.commit()
        return (
            f"Shipping address updated for order {order['order_id']} to: {clean_address}"
        )
    except Exception:
        conn.rollback()
        logger.exception("Error updating address for order %s", order_id)
        raise
    finally:
        conn.close()


@mcp.tool()
def reschedule_delivery(
    customer_id: Annotated[str, Field(min_length=1, description="Customer ID")],
    order_id: Annotated[str | int, Field(description="Order ID")],
    new_date: Annotated[str, Field(min_length=10, description="Future date YYYY-MM-DD")],
) -> str:
    """Reschedule delivery for a SHIPPED or OUT_FOR_DELIVERY order."""
    return reschedule_order_delivery(customer_id, order_id, new_date)


if __name__ == "__main__":
    mcp.run(transport="stdio")
