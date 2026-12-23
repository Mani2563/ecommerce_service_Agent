from datetime import date, datetime, timedelta

from app.database.connection import (
    ensure_delivery_columns,
    get_connection,
    normalize_order_id,
)
from app.database.repositories.catalog_repo import restore_product_stock_for_order
from app.services.email_service import (
    build_reschedule_email,
    send_delivery_email,
    trigger_ofd_email_if_needed,
)


def confirm_delivery_availability(customer_id: str, order_id: str | int) -> str:
    """Mark an OUT_FOR_DELIVERY order as confirmed for delivery today."""
    ensure_delivery_columns()
    norm_order_id = normalize_order_id(order_id)
    clean_customer_id = customer_id.strip()

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT order_id, status FROM orders WHERE order_id = %s AND customer_id = %s FOR UPDATE",
                (norm_order_id, clean_customer_id),
            )
            order = cursor.fetchone()
            if not order:
                return "Order not found for your account."
            if order["status"] != "OUT_FOR_DELIVERY":
                return (
                    f"Cannot confirm delivery for {norm_order_id}: "
                    f"order status is '{order['status']}', not 'OUT_FOR_DELIVERY'."
                )

            cursor.execute(
                "UPDATE orders SET delivery_confirmed = TRUE WHERE order_id = %s AND customer_id = %s",
                (norm_order_id, clean_customer_id),
            )
        conn.commit()
        return f"Delivery confirmed for today on order {norm_order_id}."
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def reschedule_order_delivery(
    customer_id: str, order_id: str | int, new_date: str
) -> str:
    """Reschedule a SHIPPED or OUT_FOR_DELIVERY order to a future date and notify customer."""
    try:
        parsed_date = date.fromisoformat(str(new_date).strip())
    except ValueError:
        return "Invalid date format. Please use YYYY-MM-DD (e.g., 2026-12-05)."

    if parsed_date <= date.today():
        return "Rescheduled delivery date must be tomorrow or later."

    ensure_delivery_columns()
    norm_order_id = normalize_order_id(order_id)
    clean_customer_id = customer_id.strip()

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT o.order_id, o.customer_id, o.item_name, o.status,
                       c.email AS customer_email, c.name AS customer_name
                FROM orders o
                JOIN customers c ON c.customer_id = o.customer_id
                WHERE o.order_id = %s AND o.customer_id = %s
                FOR UPDATE
                """,
                (norm_order_id, clean_customer_id),
            )
            order = cursor.fetchone()
            if not order:
                return "Order not found for your account."

            if order["status"] not in ("SHIPPED", "OUT_FOR_DELIVERY", "RESCHEDULED"):
                return (
                    f"Rescheduling blocked: Order {norm_order_id} is in status "
                    f"'{order['status']}'. Delivery can only be rescheduled when an "
                    "order is SHIPPED, OUT_FOR_DELIVERY, or RESCHEDULED."
                )

            now = datetime.now().replace(microsecond=0)
            formatted_date = parsed_date.strftime("%Y-%m-%d")
            cursor.execute(
                """
                UPDATE orders
                SET rescheduled_date = %s,
                    status = 'RESCHEDULED',
                    delivery_confirmed = FALSE
                WHERE order_id = %s AND customer_id = %s
                """,
                (parsed_date, norm_order_id, clean_customer_id),
            )
            cursor.execute(
                """
                INSERT INTO shipment_events (
                    order_id, status, location, details, eta, updated_at
                )
                VALUES (%s, 'RESCHEDULED', %s, %s, %s, %s)
                """,
                (
                    norm_order_id,
                    "Customer Delivery Preferences",
                    f"Delivery rescheduled by customer to {formatted_date}.",
                    f"{formatted_date} by 18:00",
                    now,
                ),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    email_subject, email_body, email_html = build_reschedule_email(
        order, formatted_date
    )
    email_status = send_delivery_email(
        order["customer_email"], email_subject, email_body, html_body=email_html
    )
    return (
        f"Delivery for order {norm_order_id} ({order['item_name']}) has been "
        f"rescheduled to {formatted_date}. {email_status}."
    )


def get_customer_orders_with_tracking(customer_id: str) -> list[dict]:
    """Fetch a customer's orders newest-first with latest shipment location and ETA."""
    ensure_delivery_columns()
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    o.order_id,
                    o.customer_id,
                    o.item_name,
                    o.category,
                    o.amount,
                    o.status,
                    o.shipping_address,
                    o.order_date,
                    o.delivered_at,
                    o.return_window_days,
                    o.delivery_confirmed,
                    o.rescheduled_date,
                    se.location AS latest_location,
                    se.eta AS latest_eta,
                    se.details AS latest_details,
                    se.updated_at AS tracking_updated_at
                FROM orders o
                LEFT JOIN (
                    SELECT order_id, location, eta, details, updated_at
                    FROM (
                        SELECT
                            order_id,
                            location,
                            eta,
                            details,
                            updated_at,
                            ROW_NUMBER() OVER (
                                PARTITION BY order_id
                                ORDER BY updated_at DESC, event_id DESC
                            ) AS rn
                        FROM shipment_events
                    ) AS ranked_se
                    WHERE rn = 1
                ) AS se
                    ON se.order_id = o.order_id
                WHERE o.customer_id = %s
                ORDER BY o.order_date DESC
                """,
                (customer_id.strip(),),
            )
            return list(cursor.fetchall())
    finally:
        conn.close()


def sync_order_statuses() -> dict[str, int]:
    """Auto-progress orders after 24h (SHIPPED) and 48h (OUT_FOR_DELIVERY)."""
    ensure_delivery_columns()
    now = datetime.now().replace(microsecond=0)
    shipped_count = 0
    ofd_order_ids: list[str] = []

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT order_id, status, order_date
                FROM orders
                WHERE status IN ('PLACED', 'PACKED', 'SHIPPED')
                FOR UPDATE
                """
            )
            active_orders = cursor.fetchall()

            for order in active_orders:
                oid = order["order_id"]
                status = order["status"]
                elapsed = now - order["order_date"]

                if status in ("PLACED", "PACKED") and elapsed >= timedelta(hours=24):
                    cursor.execute(
                        "UPDATE orders SET status = 'SHIPPED' WHERE order_id = %s",
                        (oid,),
                    )
                    cursor.execute(
                        """
                        INSERT INTO shipment_events (
                            order_id, status, location, details, eta, updated_at
                        )
                        VALUES (%s, 'SHIPPED', %s, %s, %s, %s)
                        """,
                        (
                            oid,
                            "Regional Linehaul Transit Hub",
                            "Auto-progressed to SHIPPED after 24-hour dispatch window.",
                            (order["order_date"] + timedelta(days=2)).strftime(
                                "%Y-%m-%d 18:00"
                            ),
                            now,
                        ),
                    )
                    status = "SHIPPED"
                    shipped_count += 1

                if status == "SHIPPED" and elapsed >= timedelta(hours=48):
                    cursor.execute(
                        "UPDATE orders SET status = 'OUT_FOR_DELIVERY' WHERE order_id = %s",
                        (oid,),
                    )
                    cursor.execute(
                        """
                        INSERT INTO shipment_events (
                            order_id, status, location, details, eta, updated_at
                        )
                        VALUES (%s, 'OUT_FOR_DELIVERY', %s, %s, %s, %s)
                        """,
                        (
                            oid,
                            "Local City Delivery Hub",
                            "Auto-progressed to OUT_FOR_DELIVERY after 48 hours; assigned to delivery partner.",
                            f"Today by {(now + timedelta(hours=3)).strftime('%H:%M')}",
                            now,
                        ),
                    )
                    ofd_order_ids.append(oid)

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    emails_triggered = 0
    for oid in ofd_order_ids:
        if trigger_ofd_email_if_needed(oid) is not None:
            emails_triggered += 1

    return {
        "shipped": shipped_count,
        "out_for_delivery": len(ofd_order_ids),
        "emails_triggered": emails_triggered,
    }


def admin_update_order_status(
    order_id: str | int,
    new_status: str,
    location: str = "Central Operations Hub",
    details: str = "Status updated by Super Admin.",
) -> dict:
    """Update an order's status, record a shipment event, and trigger OFD email if needed."""
    allowed_statuses = (
        "PLACED",
        "PACKED",
        "SHIPPED",
        "OUT_FOR_DELIVERY",
        "DELIVERED",
        "CANCELLED",
    )
    clean_status = new_status.strip().upper()
    if clean_status not in allowed_statuses:
        raise ValueError(f"Unsupported order status: {new_status!r}")

    ensure_delivery_columns()
    norm_order_id = normalize_order_id(order_id)
    now = datetime.now().replace(microsecond=0)
    clean_location = location.strip() or "Central Operations Hub"
    clean_details = details.strip() or f"Status updated to {clean_status} by Super Admin."

    eta_map = {
        "PLACED": (now + timedelta(days=3)).strftime("%Y-%m-%d 18:00"),
        "PACKED": (now + timedelta(days=2)).strftime("%Y-%m-%d 18:00"),
        "SHIPPED": (now + timedelta(days=1)).strftime("%Y-%m-%d 20:00"),
        "OUT_FOR_DELIVERY": f"Today by {(now + timedelta(hours=3)).strftime('%H:%M')}",
        "DELIVERED": "Delivered",
        "CANCELLED": "Cancelled",
    }

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT order_id, status, item_name FROM orders WHERE order_id = %s FOR UPDATE",
                (norm_order_id,),
            )
            existing_order = cursor.fetchone()
            if not existing_order:
                raise ValueError(f"Order '{norm_order_id}' not found.")

            if clean_status == "DELIVERED":
                cursor.execute(
                    "UPDATE orders SET status = %s, delivered_at = %s WHERE order_id = %s",
                    (clean_status, now, norm_order_id),
                )
            elif clean_status == "OUT_FOR_DELIVERY" and existing_order["status"] != "OUT_FOR_DELIVERY":
                cursor.execute(
                    "UPDATE orders SET status = %s, delivery_confirmed = NULL WHERE order_id = %s",
                    (clean_status, norm_order_id),
                )
            else:
                cursor.execute(
                    "UPDATE orders SET status = %s WHERE order_id = %s",
                    (clean_status, norm_order_id),
                )
                if clean_status == "CANCELLED" and existing_order["status"] not in (
                    "CANCELLED",
                    "RETURN_INITIATED",
                ):
                    restore_product_stock_for_order(cursor, existing_order["item_name"])

            cursor.execute(
                """
                INSERT INTO shipment_events (
                    order_id, status, location, details, eta, updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (
                    norm_order_id,
                    clean_status,
                    clean_location,
                    clean_details,
                    eta_map[clean_status],
                    now,
                ),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    email_status = None
    if clean_status == "OUT_FOR_DELIVERY":
        email_status = trigger_ofd_email_if_needed(norm_order_id)

    return {
        "order_id": norm_order_id,
        "status": clean_status,
        "email_status": email_status,
    }


def get_all_orders() -> list[dict]:
    """Fetch all orders across customers for the Super Admin portal."""
    ensure_delivery_columns()
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    o.order_id,
                    o.customer_id,
                    c.name AS customer_name,
                    c.email AS customer_email,
                    o.item_name,
                    o.category,
                    o.amount,
                    o.status,
                    o.order_date,
                    o.delivered_at,
                    o.delivery_confirmed,
                    o.rescheduled_date,
                    o.ofd_email_sent
                FROM orders o
                JOIN customers c ON c.customer_id = o.customer_id
                ORDER BY o.order_date DESC
                """
            )
            rows = list(cursor.fetchall())
            for row in rows:
                resched = row.get("rescheduled_date")
                confirmed = row.get("delivery_confirmed")
                if resched or row["status"] == "RESCHEDULED":
                    resched_str = (
                        resched.strftime("%Y-%m-%d")
                        if hasattr(resched, "strftime")
                        else str(resched or "")
                    )
                    row["customer_response"] = (
                        f"Rescheduled to {resched_str}" if resched_str else "Rescheduled"
                    )
                elif confirmed == 1:
                    row["customer_response"] = "Available Today"
                elif confirmed == 0 and confirmed is not None:
                    row["customer_response"] = "Not Available"
                elif row["status"] == "OUT_FOR_DELIVERY":
                    row["customer_response"] = "Awaiting Response"
                else:
                    row["customer_response"] = "—"
                row["ofd_email_status"] = "Sent" if row.get("ofd_email_sent") else "Not Sent"
            return rows
    finally:
        conn.close()


def get_refund_logs(limit: int = 100) -> list[dict]:
    """Return recent return and refund request audit logs."""
    safe_limit = max(1, int(limit))
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    r.refund_id,
                    r.order_id,
                    r.customer_id,
                    c.name AS customer_name,
                    o.item_name,
                    r.request_type,
                    r.reason,
                    r.amount,
                    r.status,
                    r.created_at
                FROM returns_refunds r
                JOIN customers c ON c.customer_id = r.customer_id
                JOIN orders o ON o.order_id = r.order_id
                ORDER BY r.created_at DESC
                LIMIT %s
                """,
                (safe_limit,),
            )
            return list(cursor.fetchall())
    finally:
        conn.close()
