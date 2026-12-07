import os

import streamlit as st

from backend.repositories.orders_repo import sync_order_statuses
from backend.services.auth_service import authenticate_customer, signup_customer
from frontend.session import close_active_dialog, login_customer


@st.dialog("Account Access", width="medium", on_dismiss=close_active_dialog)
def render_auth_dialog() -> None:
    """Render the Customer Login, Sign Up (Normal/Prime), and Super Admin modal."""
    if notice := st.session_state.get("auth_notice"):
        st.info(notice)

    tab_login, tab_signup, tab_admin = st.tabs(
        ["Customer Login", "Sign Up (Normal / Prime)", "Super Admin"]
    )

    with tab_login:
        with st.form("customer_login_form", clear_on_submit=False):
            identifier = st.text_input(
                "Mobile Number, Username, or Customer ID",
                placeholder="e.g., 9876543210, CUST_101, or your username",
            )
            password = st.text_input(
                "Password",
                type="password",
                placeholder="Required for signed-up accounts; optional for demo CUST_101–103",
            )
            submitted = st.form_submit_button(
                "Sign In", type="primary", width="stretch"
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

        st.caption(
            "Demo accounts: `CUST_101` (`9876543210`), "
            "`CUST_102` (`9845012345`), `CUST_103` (`9765432109`)."
        )

    with tab_signup:
        with st.form("customer_signup_form", clear_on_submit=False):
            username = st.text_input(
                "Username (alphanumeric only)",
                placeholder="e.g., Aarav2026",
            )
            mobile = st.text_input(
                "Mobile Number",
                placeholder="10 digits or +91XXXXXXXXXX",
            )
            email = st.text_input(
                "Email Address",
                placeholder="e.g., aarav@example.com",
            )
            password = st.text_input(
                "Password (8–13 chars: upper, lower, digit, special char)",
                type="password",
                placeholder="e.g., Shop@1234",
            )
            account_type = st.segmented_control(
                "Account Type",
                options=["NORMAL", "PRIME"],
                default="NORMAL",
            )
            address = st.text_area(
                "Delivery Address",
                placeholder="Flat 201, Jubilee Hills, Hyderabad, Telangana 500033",
                height=75,
            )
            signup_submitted = st.form_submit_button(
                "Create Account & Sign In", type="primary", width="stretch"
            )

        if signup_submitted:
            try:
                new_customer = signup_customer(
                    username=username,
                    mobile_number=mobile,
                    password=password,
                    email=email,
                    address=address,
                    account_type=account_type or "NORMAL",
                )
            except ValueError as exc:
                st.error(str(exc))
            except Exception as exc:
                st.error(f"Signup failed: {exc}")
            else:
                st.session_state["pending_toast"] = (
                    f"{new_customer['account_type']} account {new_customer['customer_id']} created!"
                )
                login_customer(new_customer)
                st.rerun()

    with tab_admin:
        with st.form("admin_login_form", clear_on_submit=False):
            admin_password = st.text_input(
                "Admin Password",
                type="password",
                placeholder="Enter Super Admin password",
            )
            admin_submitted = st.form_submit_button(
                "Sign In as Super Admin", type="primary", width="stretch"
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
