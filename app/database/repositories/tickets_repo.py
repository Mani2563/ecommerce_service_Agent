from app.database.connection import get_connection


def get_all_tickets() -> list[dict]:
    """Fetch all support tickets ordered with OPEN tickets first."""
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    t.ticket_id,
                    t.order_id,
                    t.customer_id,
                    c.name AS customer_name,
                    c.email AS customer_email,
                    t.issue,
                    t.priority,
                    t.status,
                    t.created_at
                FROM support_tickets t
                JOIN customers c ON c.customer_id = t.customer_id
                ORDER BY FIELD(t.status, 'OPEN', 'RESOLVED'), t.created_at DESC
                """
            )
            return list(cursor.fetchall())
    finally:
        conn.close()


def resolve_ticket(ticket_id: str) -> str:
    """Mark an OPEN support ticket as RESOLVED."""
    clean_ticket_id = ticket_id.strip()
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "UPDATE support_tickets SET status = 'RESOLVED' WHERE ticket_id = %s",
                (clean_ticket_id,),
            )
            if cursor.rowcount == 0:
                raise ValueError(f"Ticket '{clean_ticket_id}' not found.")
        conn.commit()
        return f"Ticket {clean_ticket_id} marked as RESOLVED."
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
