import os

import streamlit as st

from app.database.repositories.orders_repo import sync_order_statuses
from app.security.authentication import authenticate_customer, signup_customer
from frontend.illustrations import get_auth_bag_image_path
from frontend.session import close_active_dialog, login_customer


@st.dialog("Account access", width="large", on_dismiss=close_active_dialog)
def render_auth_dialog() -> None:
    """Render a split-screen Welcome + Customer Login, Sign Up, and Super Admin modal."""
    if notice := st.session_state.get("auth_notice"):
        st.info(notice, icon=":material/info:")

    left_panel, right_panel = st.columns([1.05, 1.55], gap="large")

    with left_panel:
        with st.container(key="auth_welcome_panel"):
            st.markdown("#### :material/shopping_bag: ShopEase")
            st.markdown("## Welcome back!")
            st.caption(
                "Sign in to track live shipments, confirm or reschedule deliveries, "
                "and chat with our AI support assistant."
            )
            st.image(
                get_auth_bag_image_path(),
                width="stretch",
                alt="ShopEase shopping bag welcome illustration",
            )
            st.caption("Create a free account in the Sign up tab to start shopping.")

    with right_panel:
        tab_login, tab_signup, tab_admin = st.tabs(
            ["Customer login", "Sign up", "Super admin"]
        )

        with tab_login:
            with st.form("customer_login_form", clear_on_submit=False):
                identifier = st.text_input(
                    "Mobile number, username, or Customer ID",
                    placeholder="Enter mobile number, username, or Customer ID",
                )
                password = st.text_input(
                    "Password",
                    type="password",
                    placeholder="Enter your password",
                )
                submitted = st.form_submit_button(
                    "Sign in", type="primary", width="stretch"
                )

            if submitted:
                try:
                    sync_order_statuses()
                    customer, err = authenticate_customer(identifier, password)
                except Exception as exc:
                    st.error(f"Database error while signing in: {exc}")
                else:
                    if customer:
                        login_customer(customer)
                        st.rerun()
                    else:
                        st.error(err or "Login failed.")

            st.caption("New to ShopEase? Use the Sign up tab above to register.")

        with tab_signup:
            with st.form("customer_signup_form", clear_on_submit=False):
                username = st.text_input(
                    "Username (alphanumeric only)",
                    placeholder="e.g., Aarav2026",
                )
                mobile = st.text_input(
                    "Mobile number",
                    placeholder="10 digits or +91XXXXXXXXXX",
                )
                email = st.text_input(
                    "Email address",
                    placeholder="e.g., aarav@example.com",
                )
                password = st.text_input(
                    "Password (8–13 chars: upper, lower, digit, special char)",
                    type="password",
                    placeholder="e.g., Shop@1234",
                )
                address = st.text_area(
                    "Delivery address",
                    placeholder="Flat 201, Jubilee Hills, Hyderabad, Telangana 500033",
                    height=75,
                )
                signup_submitted = st.form_submit_button(
                    "Create account & sign in", type="primary", width="stretch"
                )

            if signup_submitted:
                try:
                    new_customer = signup_customer(
                        username=username,
                        mobile_number=mobile,
                        password=password,
                        email=email,
                        address=address,
                    )
                except ValueError as exc:
                    st.error(str(exc))
                except Exception as exc:
                    st.error(f"Signup failed: {exc}")
                else:
                    st.session_state["pending_toast"] = (
                        f"Account {new_customer['customer_id']} created!"
                    )
                    login_customer(new_customer)
                    st.rerun()

        with tab_admin:
            with st.form("admin_login_form", clear_on_submit=False):
                admin_password = st.text_input(
                    "Admin password",
                    type="password",
                    placeholder="Enter Super Admin password",
                )
                admin_submitted = st.form_submit_button(
                    "Sign in as Super Admin", type="primary", width="stretch"
                )

            if admin_submitted:
                expected_password = os.getenv("ADMIN_PASSWORD", "admin123")
                if admin_password == expected_password:
                    try:
                        sync_order_statuses()
                    except Exception:
                        pass
                    st.session_state["customer"] = None
                    st.session_state["active_dialog"] = None
                    st.session_state["is_admin"] = True
                    st.rerun()
                else:
                    st.error("Invalid Super Admin password.")
