import hashlib
import hmac
import os
import re

from backend.db_connection import ensure_customer_auth_columns, get_connection


def hash_password(password: str) -> str:
    """Hash a password with a per-user random salt using PBKDF2-HMAC-SHA256."""
    salt = os.urandom(16).hex()
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000
    ).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    if "$" not in stored_hash:
        return False
    salt, expected_digest = stored_hash.split("$", 1)
    actual_digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000
    ).hex()
    return hmac.compare_digest(actual_digest, expected_digest)


def validate_signup_inputs(
    username: str,
    mobile_number: str,
    password: str,
    email: str,
    address: str,
) -> tuple[bool, str]:
    """Validate customer signup fields using the Ecommerce validation rules."""
    clean_user = username.strip()
    clean_mobile = mobile_number.strip()
    clean_email = email.strip()
    clean_address = address.strip()

    if not clean_user or not clean_user.isalnum():
        return False, "Username must contain only alphabets and numbers."

    valid_mobile = (
        (len(clean_mobile) == 10 and clean_mobile.isdigit())
        or (
            clean_mobile.startswith("+91")
            and len(clean_mobile) == 13
            and clean_mobile[-10:].isdigit()
        )
    )
    if not valid_mobile:
        return False, "Invalid mobile number (use 10 digits or +91XXXXXXXXXX)."

    if not (8 <= len(password) <= 13):
        return False, "Password length should be between 8 and 13 characters."

    has_lower = any(ch.islower() for ch in password)
    has_upper = any(ch.isupper() for ch in password)
    has_digit = any(ch.isdigit() for ch in password)
    has_special = any(not ch.isalnum() for ch in password)
    if not has_lower:
        return False, "Password must have at least one lowercase letter."
    if not has_upper:
        return False, "Password must have at least one uppercase letter."
    if not has_digit:
        return False, "Password must have at least one digit."
    if not has_special:
        return False, "Password must have at least one special character."

    if clean_email.count("@") != 1:
        return False, "Please enter a valid email address."
    local_part, domain_ext = clean_email.split("@", 1)
    if not local_part.isalnum():
        return False, "Email username before '@' should be alphanumeric."
    if "." not in domain_ext:
        return False, "Email domain must contain a '.' (e.g., example.com)."
    domain, extension = domain_ext.rsplit(".", 1)
    if not domain.replace(".", "").isalnum():
        return False, "Email domain should contain letters or digits only."
    if not extension.isalpha():
        return False, "Email extension should contain alphabets only."

    if len(clean_address) < 8:
        return False, "Please enter a complete delivery address."

    return True, ""


def _next_customer_id(cursor) -> str:
    """Generate the next sequential CUST_xxx ID."""
    cursor.execute("SELECT customer_id FROM customers WHERE customer_id LIKE 'CUST_%'")
    max_num = 100
    for row in cursor.fetchall():
        suffix = str(row["customer_id"])[5:]
        if suffix.isdigit():
            max_num = max(max_num, int(suffix))
    return f"CUST_{max_num + 1}"


def signup_customer(
    username: str,
    mobile_number: str,
    password: str,
    email: str,
    address: str,
    account_type: str = "NORMAL",
) -> dict:
    """Validate and register a new Normal or Prime customer in MySQL."""
    ok, error_msg = validate_signup_inputs(
        username, mobile_number, password, email, address
    )
    if not ok:
        raise ValueError(error_msg)

    clean_user = username.strip()
    clean_mobile = mobile_number.strip()
    clean_email = email.strip()
    clean_address = address.strip()
    clean_type = "PRIME" if account_type.strip().upper() == "PRIME" else "NORMAL"
    last_10 = re.sub(r"\D", "", clean_mobile)[-10:]

    ensure_customer_auth_columns()
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT customer_id, account_type
                FROM customers
                WHERE phone = %s
                   OR RIGHT(REPLACE(REPLACE(REPLACE(phone, '+', ''), '-', ''), ' ', ''), 10) = %s
                LIMIT 1
                """,
                (clean_mobile, last_10),
            )
            if existing_mobile := cursor.fetchone():
                raise ValueError(
                    f"Mobile number already exists in a {existing_mobile['account_type']} account. Please login."
                )

            cursor.execute(
                "SELECT customer_id FROM customers WHERE LOWER(username) = LOWER(%s) LIMIT 1",
                (clean_user,),
            )
            if cursor.fetchone():
                raise ValueError("Username already exists; please choose another username.")

            cursor.execute(
                "SELECT customer_id FROM customers WHERE LOWER(email) = LOWER(%s) LIMIT 1",
                (clean_email,),
            )
            if cursor.fetchone():
                raise ValueError("Email already exists in an account. Please login.")

            customer_id = _next_customer_id(cursor)
            stored_phone = f"+91-{last_10}"
            pw_hash = hash_password(password)
            cursor.execute(
                """
                INSERT INTO customers (
                    customer_id, name, username, phone, email,
                    default_address, password_hash, account_type
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    customer_id,
                    clean_user,
                    clean_user,
                    stored_phone,
                    clean_email,
                    clean_address,
                    pw_hash,
                    clean_type,
                ),
            )
        conn.commit()
        return {
            "customer_id": customer_id,
            "name": clean_user,
            "username": clean_user,
            "phone": stored_phone,
            "email": clean_email,
            "default_address": clean_address,
            "account_type": clean_type,
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def authenticate_customer(identifier: str, password: str = "") -> tuple[dict | None, str | None]:
    """Authenticate by Customer ID, username, or mobile number (+ password when set)."""
    raw = identifier.strip()
    if not raw:
        return None, "Please enter your Mobile Number, Username, or Customer ID."

    digits_only = re.sub(r"\D", "", raw)
    last_10 = digits_only[-10:] if len(digits_only) >= 10 else ""

    ensure_customer_auth_columns()
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT customer_id, name, username, phone, email,
                       default_address, password_hash, account_type
                FROM customers
                WHERE UPPER(customer_id) = UPPER(%s)
                   OR LOWER(COALESCE(username, '')) = LOWER(%s)
                   OR phone = %s
                   OR (%s != '' AND RIGHT(REPLACE(REPLACE(REPLACE(phone, '+', ''), '-', ''), ' ', ''), 10) = %s)
                LIMIT 1
                """,
                (raw, raw, raw, last_10, last_10),
            )
            row = cursor.fetchone()
    finally:
        conn.close()

    if not row:
        return None, "Account not found. Check your mobile number, username, or Customer ID."

    stored_hash = row.pop("password_hash", None)
    if stored_hash:
        if not password or not verify_password(password, stored_hash):
            return None, "Incorrect password for this account."

    return row, None
