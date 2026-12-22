import html
import os
import smtplib
from email.message import EmailMessage

from app.database.connection import (
    ensure_delivery_columns,
    ensure_email_notifications_table,
    get_connection,
    normalize_order_id,
)


def _portal_base_url() -> str:
    """Return the ShopEase portal base URL used for email action links."""
    base = os.getenv("PORTAL_URL") or os.getenv("FRONTEND_URL") or "http://127.0.0.1:3000"
    return base.strip().rstrip("/")


def send_delivery_email(
    to_email: str,
    subject: str,
    body: str,
    html_body: str | None = None,
) -> str:
    """Send a formal email via Gmail SMTP when configured, and always log to MySQL."""
    smtp_email = os.getenv("SMTP_EMAIL", "").strip()
    smtp_password = os.getenv("SMTP_APP_PASSWORD", "").strip()

    status_msg = "Email logged (demo mode)"
    if smtp_email and smtp_password:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = f"ShopEase Customer Care <{smtp_email}>"
        msg["To"] = to_email
        msg.set_content(body)
        if html_body:
            msg.add_alternative(html_body, subtype="html")
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=10) as server:
            server.login(smtp_email, smtp_password)
            server.send_message(msg)
        status_msg = f"Email sent to {to_email}"

    ensure_email_notifications_table()
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO email_notifications (customer_email, subject, body)
                VALUES (%s, %s, %s)
                """,
                (to_email.strip(), subject.strip(), body),
            )
        conn.commit()
        return status_msg
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _wrap_corporate_email_html(
    header_subtitle: str,
    greeting: str,
    intro_paragraph: str,
    rows: list[tuple[str, str]],
    cta_block_html: str,
    closing_note: str,
) -> str:
    """Render a clean, formal HTML email layout compatible with Gmail and Outlook."""
    rows_html = "".join(
        f"""
        <tr>
          <td style="padding:10px 14px;border-bottom:1px solid #E2E8F0;color:#64748B;font-size:13px;width:38%;">{html.escape(label)}</td>
          <td style="padding:10px 14px;border-bottom:1px solid #E2E8F0;color:#0F172A;font-size:13px;font-weight:600;">{html.escape(value)}</td>
        </tr>
        """
        for label, value in rows
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<body style="margin:0;padding:24px;background-color:#F8FAFC;font-family:Arial,Helvetica,sans-serif;color:#1E293B;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:600px;margin:0 auto;background:#FFFFFF;border:1px solid #E2E8F0;border-radius:12px;overflow:hidden;">
    <tr>
      <td style="background:#4F46E5;padding:20px 24px;color:#FFFFFF;">
        <div style="font-size:20px;font-weight:700;letter-spacing:0.2px;">ShopEase</div>
        <div style="font-size:13px;opacity:0.9;margin-top:4px;">{html.escape(header_subtitle)}</div>
      </td>
    </tr>
    <tr>
      <td style="padding:24px;">
        <p style="margin:0 0 14px 0;font-size:15px;color:#0F172A;">{html.escape(greeting)}</p>
        <p style="margin:0 0 18px 0;font-size:14px;line-height:1.6;color:#334155;">{html.escape(intro_paragraph)}</p>
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="border:1px solid #E2E8F0;border-radius:8px;border-collapse:collapse;margin-bottom:20px;">
          {rows_html}
        </table>
        {cta_block_html}
        <p style="margin:18px 0 0 0;font-size:13px;line-height:1.6;color:#475569;">{html.escape(closing_note)}</p>
        <p style="margin:18px 0 0 0;font-size:13px;color:#0F172A;">
          Warm regards,<br>
          <strong>ShopEase Logistics &amp; Customer Care</strong>
        </p>
      </td>
    </tr>
    <tr>
      <td style="background:#F1F5F9;padding:12px 24px;font-size:12px;color:#64748B;">
        This is an automated delivery notification from ShopEase Customer Portal.
      </td>
    </tr>
  </table>
</body>
</html>"""


def build_ofd_email(order: dict) -> tuple[str, str, str]:
    """Build formal subject, plain-text body, and HTML body for Out-for-Delivery."""
    portal_url = _portal_base_url()
    oid = str(order["order_id"])
    confirm_url = f"{portal_url}/?order_id={oid}&action=confirm"
    reschedule_url = f"{portal_url}/?order_id={oid}&action=reschedule"
    amount_str = f"Rs. {float(order['amount']):,.2f}"

    subject = f"ShopEase Delivery Update: Order #{oid} is Out for Delivery Today"
    plain_body = (
        f"Dear {order['customer_name']},\n\n"
        f"We are pleased to inform you that your ShopEase order #{oid} ({order['item_name']}) "
        "is Out for Delivery today with our local courier partner.\n\n"
        "Order Details:\n"
        f"- Order ID: #{oid}\n"
        f"- Item: {order['item_name']}\n"
        f"- Order Amount: {amount_str}\n"
        f"- Delivery Address: {order['shipping_address']}\n"
        "- Expected Delivery Window: Today, 9:00 AM - 8:00 PM\n\n"
        "Action Required — Please share your availability:\n"
        f"1. Available today? Confirm here: {confirm_url}\n"
        f"2. Need another day? Select a reschedule date here: {reschedule_url}\n\n"
        "Your response will be recorded immediately for our dispatch team.\n\n"
        "Warm regards,\n"
        "ShopEase Logistics & Customer Care"
    )
    cta_html = f"""
        <div style="margin:20px 0;">
          <a href="{html.escape(confirm_url)}" style="display:inline-block;background:#4F46E5;color:#FFFFFF;text-decoration:none;font-size:14px;font-weight:600;padding:11px 18px;border-radius:8px;margin-right:10px;">Confirm Available Today</a>
          <a href="{html.escape(reschedule_url)}" style="display:inline-block;background:#FFFFFF;color:#4F46E5;text-decoration:none;font-size:14px;font-weight:600;padding:10px 18px;border:1px solid #4F46E5;border-radius:8px;">Reschedule Delivery Date</a>
        </div>
    """
    html_body = _wrap_corporate_email_html(
        header_subtitle="Order Dispatch & Delivery Notification",
        greeting=f"Dear {order['customer_name']},",
        intro_paragraph=(
            f"Your ShopEase order #{oid} is currently out for delivery today with our local "
            "delivery partner. Please confirm whether you will be available to receive the "
            "shipment today, or choose a convenient future date if you prefer to reschedule."
        ),
        rows=[
            ("Order ID", f"#{oid}"),
            ("Item", str(order["item_name"])),
            ("Order Amount", amount_str),
            ("Delivery Address", str(order["shipping_address"])),
            ("Delivery Window", "Today, 9:00 AM - 8:00 PM"),
        ],
        cta_block_html=cta_html,
        closing_note=(
            "Once you submit your choice in the ShopEase Customer Portal, your preference is "
            "stored immediately for our operations team."
        ),
    )
    return subject, plain_body, html_body


def build_reschedule_email(order: dict, new_date: str) -> tuple[str, str, str]:
    """Build formal subject, plain-text body, and HTML body for Rescheduled orders."""
    portal_url = _portal_base_url()
    oid = str(order["order_id"])
    subject = f"ShopEase Delivery Rescheduled: Order #{oid} Moved to {new_date}"
    plain_body = (
        f"Dear {order['customer_name']},\n\n"
        f"As requested, we have updated the delivery schedule for your ShopEase order #{oid} "
        f"({order['item_name']}).\n\n"
        "Updated Delivery Summary:\n"
        f"- Order ID: #{oid}\n"
        f"- Item: {order['item_name']}\n"
        f"- New Scheduled Date: {new_date}\n"
        f"- Status: RESCHEDULED\n\n"
        f"You can view your updated order status anytime in the ShopEase portal: {portal_url}\n\n"
        "Warm regards,\n"
        "ShopEase Logistics & Customer Care"
    )
    cta_html = f"""
        <div style="margin:20px 0;">
          <a href="{html.escape(portal_url)}" style="display:inline-block;background:#4F46E5;color:#FFFFFF;text-decoration:none;font-size:14px;font-weight:600;padding:11px 18px;border-radius:8px;">View Order in ShopEase Portal</a>
        </div>
    """
    html_body = _wrap_corporate_email_html(
        header_subtitle="Delivery Reschedule Confirmation",
        greeting=f"Dear {order['customer_name']},",
        intro_paragraph=(
            f"We have recorded your reschedule request for order #{oid}. Your updated "
            "delivery preference has been saved for our dispatch team."
        ),
        rows=[
            ("Order ID", f"#{oid}"),
            ("Item", str(order["item_name"])),
            ("New Delivery Date", new_date),
            ("Order Status", "RESCHEDULED"),
        ],
        cta_block_html=cta_html,
        closing_note="If you need any further changes, please visit My Orders or contact Support.",
    )
    return subject, plain_body, html_body


def trigger_ofd_email_if_needed(order_id: str | int) -> str | None:
    """Send/log an Out-for-Delivery email once per order (guarded by ofd_email_sent)."""
    ensure_delivery_columns()
    norm_order_id = normalize_order_id(order_id)

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT o.order_id, o.item_name, o.amount, o.shipping_address, o.ofd_email_sent,
                       c.email AS customer_email, c.name AS customer_name
                FROM orders o
                JOIN customers c ON c.customer_id = o.customer_id
                WHERE o.order_id = %s
                FOR UPDATE
                """,
                (norm_order_id,),
            )
            row = cursor.fetchone()
            if not row or row["ofd_email_sent"]:
                return None

            subject, plain_body, html_body = build_ofd_email(row)
            email_status = send_delivery_email(
                row["customer_email"], subject, plain_body, html_body=html_body
            )
            cursor.execute(
                "UPDATE orders SET ofd_email_sent = TRUE WHERE order_id = %s",
                (row["order_id"],),
            )
        conn.commit()
        return email_status
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_email_logs(limit: int = 100) -> list[dict]:
    """Return recent email notification audit logs."""
    ensure_email_notifications_table()
    safe_limit = max(1, int(limit))
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, customer_email, subject, body, sent_at
                FROM email_notifications
                ORDER BY id DESC
                LIMIT %s
                """,
                (safe_limit,),
            )
            return list(cursor.fetchall())
    finally:
        conn.close()
