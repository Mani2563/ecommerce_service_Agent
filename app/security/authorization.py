import hmac
import os


def verify_admin_password(candidate: str) -> bool:
    """Verify the Super Admin password in constant time against ADMIN_PASSWORD."""
    expected = os.getenv("ADMIN_PASSWORD", "admin123")
    return hmac.compare_digest(candidate, expected)


def is_order_owned_by(order: dict | None, customer_id: str) -> bool:
    """Check whether a fetched order record belongs to the authenticated customer."""
    if not order:
        return False
    return str(order.get("customer_id", "")).strip() == customer_id.strip()
