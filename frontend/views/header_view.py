import streamlit as st

from frontend.session import logout_session, total_cart_items


def render_portal_header(customer: dict | None) -> None:
    """Render the top navigation bar with branding, view tabs, Cart, Support, and Auth."""
    with st.container(key="portal_header"):
        if customer:
            left_col, nav_col, cart_col, chat_col, auth_col = st.columns(
                [3.6, 2.3, 1.35, 1.6, 1.15], vertical_alignment="center"
            )
        else:
            left_col, cart_col, chat_col, auth_col = st.columns(
                [5.4, 1.4, 1.65, 1.55], vertical_alignment="center"
            )
            nav_col = None

        with left_col:
            st.markdown("### :indigo[:material/shopping_bag: ShopEase]")
            if customer:
                acct = customer.get("account_type", "NORMAL")
                acct_tag = " · :orange-badge[PRIME]" if acct == "PRIME" else ""
                st.caption(
                    f"Signed in as **{customer['name']}** (`{customer['customer_id']}`){acct_tag}"
                )
            else:
                st.caption("Curated tech, audio & smart accessories")

        if nav_col is not None:
            with nav_col:
                b_store, b_orders = st.columns(2)
                active_page = st.session_state.get("active_page", "store")
                if b_store.button(
                    "Store",
                    icon=":material/storefront:",
                    type="primary" if active_page == "store" else "secondary",
                    width="stretch",
                    key="nav_store_btn",
                ):
                    st.session_state["active_page"] = "store"
                    st.rerun()
                if b_orders.button(
                    "Orders",
                    icon=":material/inventory_2:",
                    type="primary" if active_page == "orders" else "secondary",
                    width="stretch",
                    key="nav_orders_btn",
                ):
                    st.session_state["active_page"] = "orders"
                    st.rerun()

        with cart_col:
            cart_count = total_cart_items()
            if st.button(
                f"Cart ({cart_count})",
                icon=":material/shopping_cart:",
                width="stretch",
                key="open_cart_dialog",
            ):
                st.session_state["active_dialog"] = "cart"
                st.rerun()

        with chat_col:
            if st.button(
                "Support",
                icon=":material/support_agent:",
                type="primary" if customer else "secondary",
                width="stretch",
                key="open_support_chat",
            ):
                if customer:
                    st.session_state["active_dialog"] = "chat"
                else:
                    st.session_state["auth_notice"] = (
                        "Please sign in first to chat with Support Assistant."
                    )
                    st.session_state["post_login_dialog"] = "chat"
                    st.session_state["active_dialog"] = "auth"
                st.rerun()

        with auth_col:
            if customer:
                if st.button(
                    "Logout",
                    icon=":material/logout:",
                    width="stretch",
                    key="logout_button",
                ):
                    logout_session()
                    st.rerun()
            else:
                if st.button(
                    "Sign in",
                    icon=":material/login:",
                    type="primary",
                    width="stretch",
                    key="open_auth_dialog",
                ):
                    st.session_state["auth_notice"] = None
                    st.session_state["post_login_dialog"] = None
                    st.session_state["active_dialog"] = "auth"
                    st.rerun()
