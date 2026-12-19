from app.database.connection import ensure_chat_history_table, get_connection


def save_chat_message(customer_id: str, thread_id: str, role: str, content: str) -> None:
    """Persist a single user or assistant chat message to MySQL."""
    clean_role = role.strip().lower()
    if clean_role not in ("user", "assistant"):
        raise ValueError(f"Invalid chat role {role!r}; expected 'user' or 'assistant'.")

    ensure_chat_history_table()
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO chat_history (customer_id, thread_id, role, content)
                VALUES (%s, %s, %s, %s)
                """,
                (customer_id.strip(), thread_id.strip(), clean_role, content),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_customer_chat_history(customer_id: str, limit: int = 20) -> list[dict]:
    """Return the most recent chat messages for a customer ordered chronologically."""
    ensure_chat_history_table()
    safe_limit = max(1, int(limit))

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, customer_id, thread_id, role, content, created_at
                FROM (
                    SELECT id, customer_id, thread_id, role, content, created_at
                    FROM chat_history
                    WHERE customer_id = %s
                    ORDER BY id DESC
                    LIMIT %s
                ) AS recent
                ORDER BY id ASC
                """,
                (customer_id.strip(), safe_limit),
            )
            return list(cursor.fetchall())
    finally:
        conn.close()


def get_customer_sessions(customer_id: str, limit: int = 15) -> list[dict]:
    """Return a customer's saved chat threads ordered by most recently active."""
    ensure_chat_history_table()
    safe_limit = max(1, int(limit))
    clean_customer_id = customer_id.strip()

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    ch.thread_id,
                    COUNT(*) AS message_count,
                    MAX(ch.created_at) AS last_active,
                    MAX(ch.id) AS latest_id,
                    COALESCE(
                        (
                            SELECT c2.content
                            FROM chat_history c2
                            WHERE c2.customer_id = ch.customer_id
                              AND c2.thread_id = ch.thread_id
                              AND c2.role = 'user'
                            ORDER BY c2.id ASC
                            LIMIT 1
                        ),
                        'Conversation'
                    ) AS title
                FROM chat_history ch
                WHERE ch.customer_id = %s
                GROUP BY ch.customer_id, ch.thread_id
                ORDER BY latest_id DESC
                LIMIT %s
                """,
                (clean_customer_id, safe_limit),
            )
            return list(cursor.fetchall())
    finally:
        conn.close()


def get_thread_chat_history(
    customer_id: str, thread_id: str, limit: int = 50
) -> list[dict]:
    """Return chronological chat messages for one customer and thread_id."""
    ensure_chat_history_table()
    safe_limit = max(1, int(limit))

    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT id, customer_id, thread_id, role, content, created_at
                FROM (
                    SELECT id, customer_id, thread_id, role, content, created_at
                    FROM chat_history
                    WHERE customer_id = %s AND thread_id = %s
                    ORDER BY id DESC
                    LIMIT %s
                ) AS recent
                ORDER BY id ASC
                """,
                (customer_id.strip(), thread_id.strip(), safe_limit),
            )
            return list(cursor.fetchall())
    finally:
        conn.close()
