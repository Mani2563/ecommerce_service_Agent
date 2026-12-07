import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

import pymysql
from mcp.server.fastmcp import FastMCP
from pydantic import Field

# Ensure project root resolves `backend.*` regardless of caller working directory.
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from backend.db_connection import get_connection, normalize_order_id  
from backend.repositories.orders_repo import reschedule_order_delivery  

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
    customer_id: Annotated[str, Field(min_length=1, description="Customer ID, e.g., 'CUST_101'")],
) -> str:
    """List all orders for a customer ordered from newest to oldest."""
    clean_customer_id = customer_id.strip()
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT order_id, item_name, amount, status, order_date
                FROM orders
                WHERE customer_id = %s
                ORDER BY order_date DESC
                """,
                (clean_customer_id,),
            )
            rows = cursor.fetchall()
    finally:
        conn.close()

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
def track_shipment(
    customer_id: Annotated[str, Field(min_length=1, description="Customer ID, e.g., 'CUST_101'")],
    order_id: Annotated[str | int, Field(description="Order ID, e.g., 'ORD_1003' or 1003")],
) -> str:
    """Track the latest shipment status, hub location, details, and ETA for an order."""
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
        for ev in events[1:]:
            lines.append(
                f"  * [{ev['updated_at']:%Y-%m-%d %H:%M}] {ev['status']} "
                f"at {ev['location']} — {ev['details']}"
            )
    return "\n".join(lines)


@mcp.tool()
def cancel_order(
    customer_id: Annotated[str, Field(min_length=1, description="Customer ID, e.g., 'CUST_101'")],
    order_id: Annotated[str | int, Field(description="Order ID, e.g., 'ORD_1001' or 1001")],
    reason: Annotated[str, Field(min_length=3, description="Customer reason for cancelling the order")],
) -> str:
    """Cancel an order only if it is still in PLACED or PACKED state."""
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
        return (
            f"Order {order['order_id']} ({order['item_name']}) has been cancelled. "
            f"Reason recorded: {clean_reason}"
        )
    except Exception:
        conn.rollback()
        logger.exception("Error cancelling order %s", order_id)
        raise
    finally:
        conn.close()


@mcp.tool()
def request_refund_or_replacement(
    customer_id: Annotated[str, Field(min_length=1, description="Customer ID, e.g., 'CUST_101'")],
    order_id: Annotated[str | int, Field(description="Order ID, e.g., 'ORD_1002' or 1002")],
    request_type: Annotated[Literal["REFUND", "REPLACEMENT"], Field(description="Type of request")],
    reason: Annotated[str, Field(min_length=3, description="Reason for refund or replacement")],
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
        conn.commit()
        return (
            f"{request_type} initiated for order {norm_order_id} ({order['item_name']}). "
            f"Refund ID: {refund_id}, Amount: Rs. {order['amount']:.2f}, Status: INITIATED."
        )
    except Exception:
        conn.rollback()
        logger.exception("Error processing %s for order %s", request_type, order_id)
        raise
    finally:
        conn.close()


@mcp.tool()
def update_address(
    customer_id: Annotated[str, Field(min_length=1, description="Customer ID, e.g., 'CUST_101'")],
    order_id: Annotated[str | int, Field(description="Order ID, e.g., 'ORD_1001' or 1001")],
    new_address: Annotated[str, Field(min_length=10, description="Complete new delivery address")],
) -> str:
    """Update the shipping address only if the order is still in PLACED or PACKED state."""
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
    customer_id: Annotated[str, Field(min_length=1, description="Customer ID, e.g., 'CUST_102'")],
    order_id: Annotated[str | int, Field(description="Order ID, e.g., 'ORD_1005' or 105")],
    new_date: Annotated[str, Field(min_length=10, description="New delivery date in YYYY-MM-DD format")],
) -> str:
    """Reschedule delivery for a SHIPPED or OUT_FOR_DELIVERY order to a future date."""
    return reschedule_order_delivery(customer_id, order_id, new_date)


if __name__ == "__main__":
    mcp.run(transport="stdio")
