import os
import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import AsyncMock, patch

from dotenv import load_dotenv
from streamlit.testing.v1 import AppTest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(PROJECT_ROOT / ".env")

from app.database.connection import get_connection  # noqa: E402
from app.security.authentication import signup_customer  # noqa: E402


def _create_temp_customer() -> tuple[dict, str]:
    tag = uuid.uuid4().hex[:6].upper()
    username = f"UiTest{tag}"
    phone = f"93{int(tag, 16) % 90000000 + 10000000}"
    password = f"Shop@1{tag[:4]}"
    customer = signup_customer(
        username=username,
        mobile_number=phone,
        password=password,
        email=f"uitest{tag.lower()}@example.com",
        address="Flat 101, Madhapur, Hyderabad 500081",
    )
    return customer, password


def _delete_temp_customer(customer_id: str) -> None:
    conn = get_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute("DELETE FROM chat_history WHERE customer_id = %s", (customer_id,))
            cursor.execute("DELETE FROM customers WHERE customer_id = %s", (customer_id,))
        conn.commit()
    finally:
        conn.close()


class StreamlitUIFlowTests(unittest.TestCase):
    def test_all_primary_views_and_modals(self) -> None:
        customer, password = _create_temp_customer()
        cid = customer["customer_id"]
        try:
            at = AppTest.from_file(str(PROJECT_ROOT / "frontend" / "app.py"), default_timeout=20)
            at.session_state["store_price_bounds"] = (800, 55000)
            at.session_state["store_price_range"] = 60000
            at.run()
            self.assertFalse(at.exception, f"Initial storefront raised: {at.exception}")

            at.button(key="view_prod_PROD_01").click().run()
            self.assertFalse(at.exception, f"Product Details dialog raised: {at.exception}")

            at.button(key="open_cart_dialog").click().run()
            self.assertFalse(at.exception, f"Empty Cart dialog raised: {at.exception}")

            at.button(key="empty_cart_start_shopping").click().run()
            self.assertFalse(at.exception)
            self.assertIsNone(at.session_state["active_dialog"])

            # Guest clicking 'Add to cart' must trigger the auth modal immediately
            at.button(key="add_cart_PROD_05").click().run()
            self.assertFalse(at.exception)
            self.assertEqual(at.session_state["active_dialog"], "auth")
            self.assertEqual(at.session_state["carts"]["default"], [])
            self.assertIsNotNone(at.session_state["pending_cart_addition"])

            login_input = next(t for t in at.text_input if "Mobile number" in t.label)
            pw_input = next(t for t in at.text_input if t.label == "Password")
            login_input.set_value(customer["username"])
            pw_input.set_value(password)
            sign_in_btn = next(
                b for b in at.button if b.label == "Sign in" and "FormSubmitter" in str(b.key)
            )
            sign_in_btn.click().run()
            self.assertFalse(at.exception)
            self.assertEqual(at.session_state["customer"]["customer_id"], cid)
            self.assertEqual(len(at.session_state["carts"]["default"]), 1)
            self.assertEqual(at.session_state["carts"]["default"][0]["product_id"], "PROD_05")

            at.button(key="side_nav_dashboard").click().run()
            self.assertFalse(at.exception)

            at.button(key="side_nav_orders").click().run()
            self.assertFalse(at.exception)

            at.button(key="logout_button").click().run()
            self.assertFalse(at.exception)
            self.assertIsNone(at.session_state["customer"])

            at.button(key="open_auth_dialog").click().run()
            admin_pw_input = next(t for t in at.text_input if t.label == "Admin password")
            admin_pw_input.set_value(os.getenv("ADMIN_PASSWORD", "admin123"))
            admin_btn = next(
                b
                for b in at.button
                if "Super Admin" in str(b.label) and "FormSubmitter" in str(b.key)
            )
            admin_btn.click().run()
            self.assertFalse(at.exception)
            self.assertTrue(at.session_state["is_admin"])

            for section in ("Orders & status", "Support tickets", "Audit logs"):
                at.button(key=f"admin_side_{section}").click().run()
                self.assertFalse(at.exception, f"Admin section {section} raised: {at.exception}")

            at.button(key="admin_logout_button").click().run()
            self.assertFalse(at.exception)
            self.assertFalse(at.session_state["is_admin"])
        finally:
            _delete_temp_customer(cid)

    def test_support_chat_dialog_with_mocked_agent(self) -> None:
        customer, password = _create_temp_customer()
        cid = customer["customer_id"]
        try:
            at = AppTest.from_file(str(PROJECT_ROOT / "frontend" / "app.py"), default_timeout=20)
            at.session_state["store_price_bounds"] = (800, 55000)
            at.session_state["store_price_range"] = 60000
            at.run()

            at.button(key="open_support_chat").click().run()
            self.assertFalse(at.exception)
            self.assertEqual(at.session_state["active_dialog"], "auth")

            login_input = next(t for t in at.text_input if "Mobile number" in t.label)
            pw_input = next(t for t in at.text_input if t.label == "Password")
            login_input.set_value(customer["username"])
            pw_input.set_value(password)
            sign_in_btn = next(
                b for b in at.button if b.label == "Sign in" and "FormSubmitter" in str(b.key)
            )

            mock_graph = object()
            mock_turn = AsyncMock(return_value=("Your latest order ORD_1001 is out for delivery.", []))
            with (
                patch("frontend.views.chat_dialog.ensure_agent_graph", return_value=mock_graph),
                patch("frontend.views.chat_dialog.run_agent_turn", mock_turn),
                patch("frontend.session.save_chat_message"),
            ):
                sign_in_btn.click().run()
                self.assertFalse(at.exception)
                self.assertEqual(at.session_state["active_dialog"], "chat")

                chat_input = at.text_input(key="dialog_chat_input")
                chat_input.set_value("Where is my order?")
                send_btn = next(
                    b for b in at.button if b.label == "Send" and "FormSubmitter" in str(b.key)
                )
                send_btn.click().run()
                self.assertFalse(at.exception)
                mock_turn.assert_awaited_once()
                self.assertEqual(
                    at.session_state["messages"][-1]["content"],
                    "Your latest order ORD_1001 is out for delivery.",
                )

                prev_tid = at.session_state["thread_id"]
                at.button(key="new_chat_session").click().run()
                self.assertFalse(at.exception, f"New chat button raised: {at.exception}")
                self.assertNotEqual(at.session_state["thread_id"], prev_tid)
                self.assertEqual(at.session_state["session_selector"], at.session_state["thread_id"])
        finally:
            _delete_temp_customer(cid)

    def test_add_to_cart_rejects_quantity_exceeding_stock(self) -> None:
        customer, _password = _create_temp_customer()
        cid = customer["customer_id"]
        try:
            at = AppTest.from_file(str(PROJECT_ROOT / "frontend" / "app.py"), default_timeout=20)
            at.session_state["customer"] = customer
            at.session_state["store_price_bounds"] = (800, 55000)
            at.session_state["store_price_range"] = 60000
            at.run()

            qty_input = next(n for n in at.number_input if n.key == "qty_PROD_03")
            qty_input.set_value(1000)
            at.button(key="add_cart_PROD_03").click().run()

            self.assertFalse(at.exception)
            self.assertTrue(at.error, "Expected an inline error when qty exceeds stock.")
            self.assertIn("only 50", at.error[0].value.lower())
            self.assertEqual(at.session_state["carts"]["default"], [])
        finally:
            _delete_temp_customer(cid)


if __name__ == "__main__":
    unittest.main()
