import streamlit as st

from app.database.repositories.catalog_repo import place_cart_order
from frontend.illustrations import get_empty_cart_image_path
from frontend.session import (
    clear_active_cart,
    close_active_dialog,
    get_active_cart,
    remove_from_cart,
)


@st.dialog("Your cart & checkout", width="large", on_dismiss=close_active_dialog)
def render_cart_dialog() -> None:
    """Render cart items, polished empty state, login gate, and verified checkout."""
    customer = st.session_state.get("customer")
    cart = get_active_cart()

    if not cart:
        _, mid_col, _ = st.columns([1.2, 1.4, 1.2])
        with mid_col:
            st.image(
                get_empty_cart_image_path(),
                width="stretch",
                alt="Empty shopping cart illustration",
            )
        st.markdown("### Your cart is empty", text_alignment="center")
        st.caption(
            "Looks like you haven't added anything yet. Browse the storefront to add items.",
            text_alignment="center",
        )
        with st.container(horizontal_alignment="center"):
            if st.button(
                "Start shopping",
                icon=":material/arrow_forward:",
                type="primary",
                key="empty_cart_start_shopping",
            ):
                close_active_dialog()
                st.session_state["active_page"] = "store"
                st.rerun()

        st.space("small")
        with st.container(key="trust_footer"):
            t1, t2, t3 = st.columns(3)
            with t1:
                st.markdown("**:material/local_shipping: Live tracking**")
                st.caption("Real-time hub & ETA updates")
            with t2:
                st.markdown("**:material/support_agent: 24/7 AI support**")
                st.caption("Instant help with orders & returns")
            with t3:
                st.markdown("**:material/autorenew: Easy returns**")
                st.caption("7-day window on electronics")
        return

    grand_total = 0.0
    for item in cart:
        line_total = float(item["price"]) * int(item["quantity"])
        grand_total += line_total
        with st.container(border=True, key=f"cart_item_{item['product_id']}"):
            c1, c2, c3 = st.columns([3.5, 1.5, 1.0], vertical_alignment="center")
            with c1:
                st.markdown(f"**{item['name']}**")
                st.caption(
                    f"{item['category']} · Qty: {item['quantity']} × ₹{item['price']:,.2f}"
                )
            with c2:
                st.markdown(f"**₹{line_total:,.2f}**")
            with c3:
                if st.button(
                    "",
                    icon=":material/delete:",
                    key=f"rm_cart_{item['product_id']}",
                ):
                    remove_from_cart(item["product_id"])
                    st.rerun(scope="fragment")

    st.space("small")
    st.markdown(f"### Cart total: ₹{grand_total:,.2f}")

    if not customer:
        st.info(
            "Please sign in or create an account to complete your order. Your cart items will stay saved.",
            icon=":material/lock:",
        )
        if st.button(
            "Sign in / sign up to place order",
            type="primary",
            width="stretch",
            key="cart_login_gate_btn",
        ):
            st.session_state["auth_notice"] = (
                "Sign in or create an account to complete your checkout."
            )
            st.session_state["post_login_dialog"] = "cart"
            st.session_state["active_dialog"] = "auth"
            st.rerun()
        return

    with st.form("cart_checkout_form", clear_on_submit=False):
        shipping_address = st.text_area(
            "Delivery address",
            value=customer.get("default_address", ""),
            height=75,
        )
        payment_amount = st.number_input(
            f"Enter exact cart total (₹{grand_total:,.2f}) to confirm payment",
            min_value=0.0,
            value=grand_total,
            step=100.0,
            format="%.2f",
        )
        placed = st.form_submit_button(
            "Confirm & place order", type="primary", width="stretch"
        )

    if placed:
        try:
            res = place_cart_order(
                customer_id=customer["customer_id"],
                cart_items=cart,
                shipping_address=shipping_address,
                payment_amount=float(payment_amount),
            )
        except ValueError as exc:
            st.error(str(exc))
        except Exception as exc:
            st.error(f"Could not place order: {exc}")
        else:
            clear_active_cart()
            st.session_state["active_dialog"] = None
            st.session_state["active_page"] = "orders"
            order_list = ", ".join(res["order_ids"])
            st.session_state["pending_toast"] = (
                f"Payment successful! Placed order(s): {order_list}."
            )
            st.rerun()
