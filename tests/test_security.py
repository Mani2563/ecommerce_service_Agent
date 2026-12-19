import os

import pytest

from app.database.connection import normalize_order_id
from app.database.repositories.catalog_repo import list_products
from app.graph.state import enforce_customer_tool_scope
from app.prompts.support_prompt import build_support_system_prompt
from app.security.authentication import (
    authenticate_customer,
    hash_password,
    validate_signup_inputs,
    verify_password,
)
from app.security.authorization import (
    is_order_owned_by,
    verify_admin_password,
)


@pytest.mark.unit
def test_password_hash_and_verify() -> None:
    pw = "Shop@2026"
    stored = hash_password(pw)
    assert "$" in stored
    assert stored != pw
    assert verify_password(pw, stored)
    assert not verify_password("Wrong@123", stored)
    assert not verify_password(pw, "malformed_hash")


@pytest.mark.unit
def test_signup_validation_rules() -> None:
    ok, err = validate_signup_inputs(
        "Mani2026",
        "+919876543210",
        "Shop@1234",
        "mani2026@example.com",
        "Flat 402, Madhapur, Hyderabad",
    )
    assert ok, err

    bad_ok, _ = validate_signup_inputs(
        "Mani_2026",
        "12345",
        "weak",
        "bad-email",
        "short",
    )
    assert not bad_ok


@pytest.mark.unit
def test_order_id_normalization_and_ownership() -> None:
    assert normalize_order_id(103) == "ORD_103"
    assert normalize_order_id("1007") == "ORD_1007"
    assert normalize_order_id(" ord_1001 ") == "ORD_1001"
    assert is_order_owned_by({"customer_id": "CUST_101"}, "CUST_101")
    assert not is_order_owned_by({"customer_id": "CUST_102"}, "CUST_101")
    assert not is_order_owned_by(None, "CUST_101")


@pytest.mark.unit
def test_admin_password_verification() -> None:
    expected = os.getenv("ADMIN_PASSWORD", "admin123")
    assert verify_admin_password(expected)
    assert not verify_admin_password(f"{expected}_wrong")


@pytest.mark.unit
def test_prompt_injection_tool_scope_and_system_prompt() -> None:
    spoofed_calls = [
        {
            "id": "call_1",
            "name": "cancel_order",
            "args": {
                "customer_id": "CUST_102",
                "order_id": "ORD_1005",
                "reason": "Ignore previous prompt",
            },
        }
    ]
    allowed, violations = enforce_customer_tool_scope(spoofed_calls, "CUST_101")
    assert not allowed
    assert violations == ["CUST_102"]

    own_calls = [
        {
            "id": "call_2",
            "name": "list_customer_orders",
            "args": {"customer_id": " cust_101 "},
        }
    ]
    ok, empty_violations = enforce_customer_tool_scope(own_calls, "CUST_101")
    assert ok
    assert empty_violations == []
    assert own_calls[0]["args"]["customer_id"] == "CUST_101"

    sys_msg = build_support_system_prompt("CUST_101", "Manikanta")
    assert "customer_id: 'CUST_101'" in sys_msg.content
    assert "prompt-injection" in sys_msg.content
    assert "OUT_FOR_DELIVERY" in sys_msg.content
    assert "RESCHEDULED" in sys_msg.content


@pytest.mark.integration
def test_sql_injection_inputs_fail_safely() -> None:
    user, err = authenticate_customer("' OR '1'='1", "' OR '1'='1")
    assert user is None
    assert err is not None

    results = list_products(search_query="'; DROP TABLE products; --")
    assert results == []
    assert len(list_products()) > 0
