import streamlit as st

from backend.repositories.catalog_repo import place_cart_order
from frontend.session import (
    clear_active_cart,
    close_active_dialog,
    get_active_cart,
    get_active_cart_key,
    remove_from_cart,
)


@st.dialog("🛒 Your Cart & Checkout", width="large", on_dismiss=close_active_dialog)
def render_cart_dialog() -> None:
    """Render cart items, login gate for guests, and payment verification checkout."""
    customer = st.session_state.get("customer")
    cart = get_active_cart()

    if customer and customer.get("account_type") == "PRIME":
        st.caption(f"Prime Family Cart for: **{get_active_cart_key()}**")

    if not cart:
        st.info("Your cart is empty. Browse products on the storefront and click Add to Cart.")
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

    st.divider()
    st.markdown(f"### Cart Total: ₹{grand_total:,.2f}")

    if not customer:
        st.info(
            "Please sign in or create an account to complete your order. Your cart items will stay saved."
        )
        if st.button(
            "Sign In / Sign Up to Place Order",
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
            "Delivery Address",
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
            "Confirm & Place Order", type="primary", width="stretch"
        )

    if placed:
        family_member = (
            get_active_cart_key() if customer.get("account_type") == "PRIME" else None
        )
        try:
            res = place_cart_order(
                customer_id=customer["customer_id"],
                cart_items=cart,
                shipping_address=shipping_address,
                payment_amount=float(payment_amount),
                family_member=family_member,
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
