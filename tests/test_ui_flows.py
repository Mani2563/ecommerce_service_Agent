import os
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from streamlit.testing.v1 import AppTest

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.integration
def test_all_primary_views_and_modals(temp_customer) -> None:
    customer, password, _email = temp_customer
    cid = customer["customer_id"]

    at = AppTest.from_file(str(PROJECT_ROOT / "frontend" / "app.py"), default_timeout=20)
    at.session_state["store_price_bounds"] = (800, 55000)
    at.session_state["store_price_range"] = (800, 55000)
    at.run()
    assert not at.exception, f"Initial storefront raised: {at.exception}"

    at.button(key="view_prod_PROD_01").click().run()
    assert not at.exception, f"Product Details dialog raised: {at.exception}"

    at.button(key="open_cart_dialog").click().run()
    assert not at.exception, f"Empty Cart dialog raised: {at.exception}"

    at.button(key="empty_cart_start_shopping").click().run()
    assert not at.exception
    assert at.session_state["active_dialog"] is None

    # Guest clicking 'Add to cart' must trigger the auth modal immediately
    at.button(key="add_cart_PROD_05").click().run()
    assert not at.exception
    assert at.session_state["active_dialog"] == "auth"
    assert at.session_state["carts"]["default"] == []
    assert at.session_state["pending_cart_addition"] is not None

    login_input = next(t for t in at.text_input if "Mobile number" in t.label)
    pw_input = next(t for t in at.text_input if t.label == "Password")
    login_input.set_value(customer["username"])
    pw_input.set_value(password)
    sign_in_btn = next(
        b for b in at.button if b.label == "Sign in" and "FormSubmitter" in str(b.key)
    )
    sign_in_btn.click().run()
    assert not at.exception
    assert at.session_state["customer"]["customer_id"] == cid
    assert len(at.session_state["carts"]["default"]) == 1
    assert at.session_state["carts"]["default"][0]["product_id"] == "PROD_05"

    at.button(key="side_nav_dashboard").click().run()
    assert not at.exception

    at.button(key="side_nav_orders").click().run()
    assert not at.exception

    at.button(key="logout_button").click().run()
    assert not at.exception
    assert at.session_state["customer"] is None

    at.button(key="open_auth_dialog").click().run()
    admin_pw_input = next(t for t in at.text_input if t.label == "Admin password")
    admin_pw_input.set_value(os.getenv("ADMIN_PASSWORD", "admin123"))
    admin_btn = next(
        b
        for b in at.button
        if "Super Admin" in str(b.label) and "FormSubmitter" in str(b.key)
    )
    admin_btn.click().run()
    assert not at.exception
    assert at.session_state["is_admin"] is True

    for section in ("Orders & status", "Support tickets", "Audit logs"):
        at.button(key=f"admin_side_{section}").click().run()
        assert not at.exception, f"Admin section {section} raised: {at.exception}"

    at.button(key="admin_logout_button").click().run()
    assert not at.exception
    assert at.session_state["is_admin"] is False


@pytest.mark.integration
def test_support_chat_dialog_with_mocked_groq(temp_customer) -> None:
    customer, password, _email = temp_customer

    at = AppTest.from_file(str(PROJECT_ROOT / "frontend" / "app.py"), default_timeout=20)
    at.session_state["store_price_bounds"] = (800, 55000)
    at.session_state["store_price_range"] = (800, 55000)
    at.run()

    at.button(key="open_support_chat").click().run()
    assert not at.exception
    assert at.session_state["active_dialog"] == "auth"

    login_input = next(t for t in at.text_input if "Mobile number" in t.label)
    pw_input = next(t for t in at.text_input if t.label == "Password")
    login_input.set_value(customer["username"])
    pw_input.set_value(password)
    sign_in_btn = next(
        b for b in at.button if b.label == "Sign in" and "FormSubmitter" in str(b.key)
    )

    mock_graph = object()
    mock_turn = AsyncMock(
        return_value=("Your latest order ORD_1001 is out for delivery.", [])
    )
    with (
        patch("frontend.views.chat_dialog.ensure_agent_graph", return_value=mock_graph),
        patch("frontend.views.chat_dialog.run_agent_turn", mock_turn),
        patch("frontend.session.save_chat_message"),
    ):
        sign_in_btn.click().run()
        assert not at.exception
        assert at.session_state["active_dialog"] == "chat"

        chat_input = at.text_input(key="dialog_chat_input")
        chat_input.set_value("Where is my order?")
        send_btn = next(
            b for b in at.button if b.label == "Send" and "FormSubmitter" in str(b.key)
        )
        send_btn.click().run()
        assert not at.exception
        mock_turn.assert_awaited_once()
        assert at.session_state["messages"][-1]["content"] == (
            "Your latest order ORD_1001 is out for delivery."
        )

        prev_tid = at.session_state["thread_id"]
        at.button(key="new_chat_session").click().run()
        assert not at.exception, f"New chat button raised: {at.exception}"
        assert at.session_state["thread_id"] != prev_tid
        assert at.session_state["session_selector"] == at.session_state["thread_id"]


@pytest.mark.integration
def test_add_to_cart_rejects_quantity_exceeding_stock(temp_customer) -> None:
    customer, _password, _email = temp_customer

    at = AppTest.from_file(str(PROJECT_ROOT / "frontend" / "app.py"), default_timeout=20)
    at.session_state["customer"] = customer
    at.session_state["store_price_bounds"] = (800, 55000)
    at.session_state["store_price_range"] = (800, 55000)
    at.run()

    qty_input = next(n for n in at.number_input if n.key == "qty_PROD_03")
    qty_input.set_value(1000)
    at.button(key="add_cart_PROD_03").click().run()

    assert not at.exception
    assert at.error, "Expected an inline error when qty exceeds stock."
    assert "only 50" in at.error[0].value.lower()
    assert at.session_state["carts"]["default"] == []
