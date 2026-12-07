import sys
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(dotenv_path=PROJECT_ROOT / ".env")

st.set_page_config(
    page_title="ShopEase Store & Support Portal",
    page_icon=":material/shopping_bag:",
    layout="wide",
    initial_sidebar_state="collapsed",
)

from frontend.session import init_session_state, run_startup_sync  
from frontend.styles import CUSTOM_CSS  
from frontend.views.admin_view import render_admin_portal  
from frontend.views.cart_dialog import render_cart_dialog  
from frontend.views.chat_dialog import render_support_chat_dialog  
from frontend.views.header_view import render_portal_header  
from frontend.views.login_view import render_auth_dialog  
from frontend.views.orders_view import render_orders_dashboard  
from frontend.views.storefront_view import render_storefront  


def _handle_email_query_params(customer: dict | None) -> None:
    """Capture ?order_id=...&action=confirm|reschedule links clicked from delivery emails."""
    qp_oid = st.query_params.get("order_id")
    qp_action = st.query_params.get("action")
    if not qp_oid or qp_action not in {"confirm", "reschedule"}:
        return

    st.session_state["pending_delivery_action"] = {
        "order_id": str(qp_oid).strip().upper(),
        "action": str(qp_action).strip().lower(),
    }
    st.query_params.clear()
    if customer:
        st.session_state["active_page"] = "orders"
    else:
        st.session_state["auth_notice"] = (
            f"Please sign in to submit your delivery response for Order #{qp_oid}."
        )
        st.session_state["post_login_page"] = "orders"
        st.session_state["active_dialog"] = "auth"


def main() -> None:
    """Route between Public Storefront, My Orders, Super Admin, and active modals."""
    st.html(CUSTOM_CSS)
    init_session_state()
    run_startup_sync()

    if toast_msg := st.session_state.pop("pending_toast", None):
        st.toast(toast_msg, icon=":material/check_circle:")

    if st.session_state["is_admin"]:
        render_admin_portal()
        return

    customer = st.session_state["customer"]
    _handle_email_query_params(customer)
    render_portal_header(customer)
    st.space("small")

    if customer and st.session_state.get("active_page") == "orders":
        render_orders_dashboard(customer["customer_id"])
    else:
        render_storefront(customer)

    active_dialog = st.session_state.get("active_dialog")
    if active_dialog == "auth":
        render_auth_dialog()
    elif active_dialog == "cart":
        render_cart_dialog()
    elif active_dialog == "chat" and customer:
        render_support_chat_dialog(customer)


if __name__ == "__main__":
    main()
