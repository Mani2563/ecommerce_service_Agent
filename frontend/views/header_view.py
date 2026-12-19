import streamlit as st

from frontend.session import logout_session, total_cart_items


def render_customer_sidebar(customer: dict) -> None:
    """Render the dark navy customer navigation sidebar matching the dashboard theme."""
    with st.sidebar:
        st.markdown("### :material/shopping_bag: ShopEase")
        st.caption(f"{customer['name']} (`{customer['customer_id']}`)")

        st.space("small")
        active_page = st.session_state.get("active_page", "store")

        if st.button(
            "Dashboard",
            icon=":material/dashboard:",
            type="primary" if active_page == "dashboard" else "secondary",
            width="stretch",
            key="side_nav_dashboard",
        ):
            st.session_state["active_page"] = "dashboard"
            st.rerun()

        if st.button(
            "Shop storefront",
            icon=":material/storefront:",
            type="primary" if active_page == "store" else "secondary",
            width="stretch",
            key="side_nav_store",
        ):
            st.session_state["active_page"] = "store"
            st.rerun()

        if st.button(
            "My orders & tracking",
            icon=":material/local_shipping:",
            type="primary" if active_page == "orders" else "secondary",
            width="stretch",
            key="side_nav_orders",
        ):
            st.session_state["active_page"] = "orders"
            st.rerun()

        if st.button(
            f"Shopping cart ({total_cart_items()})",
            icon=":material/shopping_cart:",
            width="stretch",
            key="side_nav_cart",
        ):
            st.session_state["active_dialog"] = "cart"
            st.rerun()

        st.space("large")
        with st.container(border=True, key="sidebar_help_card"):
            st.markdown("**:material/smart_toy: Need help?**")
            st.caption("Chat with our AI assistant for tracking, returns, and rescheduling.")
            if st.button(
                "Start chat",
                icon=":material/arrow_forward:",
                type="primary",
                width="stretch",
                key="sidebar_start_chat",
            ):
                st.session_state["active_dialog"] = "chat"
                st.rerun()

        st.space("small")
        if st.button(
            "Sign out",
            icon=":material/logout:",
            width="stretch",
            key="sidebar_logout_btn",
        ):
            logout_session()
            st.rerun()


def render_portal_header(customer: dict | None) -> None:
    """Render the top bar (guest keeps Cart/Support/Sign in; signed-in uses sidebar nav)."""
    with st.container(key="portal_header"):
        if customer:
            left_col, chat_col, auth_col = st.columns(
                [6.4, 1.5, 1.4], vertical_alignment="center"
            )
            cart_col = None
        else:
            left_col, cart_col, chat_col, auth_col = st.columns(
                [5.4, 1.4, 1.65, 1.55], vertical_alignment="center"
            )

        with left_col:
            st.markdown("### :blue[:material/shopping_bag: ShopEase]")
            if customer:
                st.caption(
                    f"Signed in as **{customer['name']}** (`{customer['customer_id']}`)"
                )
            else:
                st.caption("Curated tech, audio & smart accessories")

        if cart_col is not None:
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
