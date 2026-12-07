import logging
import re
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from pydantic import Field

# Ensure project root resolves `backend.*` regardless of caller working directory.
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from backend.db_connection import get_connection  

# Route all logs to stderr; stdout is reserved strictly for MCP JSON-RPC frames.
logging.basicConfig(
    level=logging.INFO,
    stream=sys.stderr,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("SupportPolicyServer")

mcp = FastMCP("SupportPolicyServer")

STORE_POLICIES: dict[str, dict[str, object]] = {
    "returns": {
        "title": "Returns & Replacements",
        "keywords": ("return", "returns", "replacement", "replace", "exchange", "electronics", "apparel", "window"),
        "rule": (
            "Electronics have a 7-day return/replacement window from delivery; "
            "Apparel has a 14-day return/replacement window; items outside the "
            "return window require a human-reviewed escalation ticket."
        ),
    },
    "cancellation": {
        "title": "Order Cancellation",
        "keywords": ("cancel", "cancellation", "placed", "packed", "refuse"),
        "rule": (
            "Orders can only be cancelled while in PLACED or PACKED status. "
            "Once SHIPPED or OUT_FOR_DELIVERY, cancellation is blocked and the "
            "customer should refuse delivery at the doorstep."
        ),
    },
    "refunds": {
        "title": "Refund Processing",
        "keywords": ("refund", "refunds", "wallet", "payment", "money", "duplicate"),
        "rule": (
            "Approved refunds are processed within 3-5 business days to the original "
            "payment method or instantly to Store Wallet. Duplicate refunds for the "
            "same order are not allowed."
        ),
    },
    "shipping": {
        "title": "Shipping & Address Changes",
        "keywords": ("ship", "shipping", "delivery", "address", "eta", "transit"),
        "rule": (
            "Standard delivery takes 2-4 business days; shipping address updates "
            "are only allowed before the order is SHIPPED."
        ),
    },
}


def _normalize_order_id(order_id: str | int) -> str:
    """Normalize order IDs like 'ORD_1004', 1004, or 104 to the DB key format."""
    raw = str(order_id).strip().upper()
    if raw.startswith("ORD_"):
        return raw
    if raw.isdigit():
        num = int(raw)
        if 100 <= num < 200:
            return f"ORD_{1000 + (num - 100)}"
        return f"ORD_{num}"
    return raw


@mcp.tool()
def search_store_policy(
    topic: Annotated[str, Field(min_length=1, description="Policy topic or keywords, e.g., 'electronics return'")],
) -> str:
    """Search store policies for returns, cancellation, refunds, or shipping."""
    clean_topic = topic.strip().lower()
    tokens = set(re.findall(r"[a-z0-9]+", clean_topic))

    matches: list[str] = []
    for key, section in STORE_POLICIES.items():
        keywords = set(section["keywords"])  # type: ignore[arg-type]
        rule_text = str(section["rule"])
        if key in clean_topic or (tokens & keywords) or (clean_topic and clean_topic in rule_text.lower()):
            matches.append(f"[{section['title']}]\n{rule_text}")

    if matches:
        return "\n\n".join(matches)

    summary_lines = [
        f"No exact match for '{topic.strip()}'. Here are all store policy categories:"
    ]
    for key, section in STORE_POLICIES.items():
        summary_lines.append(f"- {section['title']} ({key}): {section['rule']}")
    return "\n".join(summary_lines)


@mcp.tool()
def create_support_ticket(
    customer_id: Annotated[str, Field(min_length=1, description="Customer ID, e.g., 'CUST_101'")],
    issue: Annotated[str, Field(min_length=5, description="Clear summary of the issue to escalate")],
    order_id: Annotated[
        str | int | None,
        Field(default=None, description="Optional Order ID if the ticket relates to a specific order"),
    ] = None,
    priority: Annotated[
        Literal["LOW", "MEDIUM", "HIGH"],
        Field(default="MEDIUM", description="Escalation priority level"),
    ] = "MEDIUM",
) -> str:
    """Create a human-reviewed support escalation ticket in MySQL."""
    clean_customer_id = customer_id.strip()
    clean_issue = issue.strip()
    if len(clean_issue) < 5:
        return "Ticket creation blocked: please provide a clearer issue description."

    norm_order_id: str | None = None
    if order_id is not None and str(order_id).strip() != "":
        norm_order_id = _normalize_order_id(order_id)

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT customer_id FROM customers WHERE customer_id = %s",
                (clean_customer_id,),
            )
            if not cursor.fetchone():
                return f"Customer '{clean_customer_id}' not found."

            if norm_order_id is not None:
                cursor.execute(
                    "SELECT order_id FROM orders WHERE order_id = %s AND customer_id = %s",
                    (norm_order_id, clean_customer_id),
                )
                if not cursor.fetchone():
                    return "Order not found for your account."

            ticket_id = f"TKT-{uuid.uuid4().hex[:6].upper()}"
            now = datetime.now().replace(microsecond=0)
            cursor.execute(
                """
                INSERT INTO support_tickets (
                    ticket_id, order_id, customer_id, issue, priority, status, created_at
                )
                VALUES (%s, %s, %s, %s, %s, 'OPEN', %s)
                """,
                (ticket_id, norm_order_id, clean_customer_id, clean_issue, priority, now),
            )
        conn.commit()
        order_note = f" for order {norm_order_id}" if norm_order_id else ""
        return (
            f"Support ticket {ticket_id} created{order_note} with priority {priority} "
            "and status OPEN. A human support specialist will review it within our SLA."
        )
    except Exception:
        conn.rollback()
        logger.exception("Error creating support ticket for %s", clean_customer_id)
        raise
    finally:
        conn.close()


@mcp.resource("store://policies/summary")
def get_policy_summary() -> str:
    """Read-only summary of support hours, escalation SLAs, and core store rules."""
    return (
        "Store Support & Policy Summary\n"
        "- Support Hours: Monday to Saturday, 9:00 AM - 9:00 PM IST\n"
        "- Escalation SLA: 24 hours for HIGH priority tickets; 48 hours for MEDIUM/LOW priority tickets\n"
        "- Returns & Replacements: 7 days from delivery for Electronics, 14 days for Apparel; "
        "expired requests require a support escalation ticket\n"
        "- Cancellations & Address Changes: Allowed only in PLACED or PACKED status; "
        "refuse delivery at doorstep if already SHIPPED or OUT_FOR_DELIVERY\n"
        "- Refunds: 3-5 business days to original payment method or instant to Store Wallet; "
        "one refund/replacement request per order"
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")
