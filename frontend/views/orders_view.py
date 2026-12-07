from datetime import date, timedelta

import streamlit as st

from backend.repositories.orders_repo import (
    confirm_delivery_availability,
    get_customer_orders_with_tracking,
    reschedule_order_delivery,
)
from frontend.styles import STATUS_BADGE_COLORS


def _render_out_for_delivery_actions(customer_id: str, order: dict) -> None:
    """Render delivery confirmation and date rescheduling controls for OUT_FOR_DELIVERY orders."""
    order_id = order["order_id"]
    if order.get("delivery_confirmed"):
        st.badge(
            "Delivery confirmed for today",
            icon=":material/check_circle:",
            color="green",
        )
        return

    st.info("Your order is Out for Delivery today! Are you available to receive it?")
    col_yes, col_resched = st.columns(2)

    if col_yes.button(
        "✅ Yes, Available",
        type="primary",
        width="stretch",
        key=f"confirm_del_{order_id}",
    ):
        msg = confirm_delivery_availability(customer_id, order_id)
        st.session_state[f"reschedule_open_{order_id}"] = False
        st.session_state["pending_toast"] = msg
        st.rerun()

    resched_key = f"reschedule_open_{order_id}"
    if col_resched.button(
        "📅 Reschedule Date",
        width="stretch",
        key=f"resched_toggle_{order_id}",
    ):
        st.session_state[resched_key] = not st.session_state.get(resched_key, False)
        st.rerun()

    if st.session_state.get(resched_key, False):
        tomorrow = date.today() + timedelta(days=1)
        date_col, btn_col = st.columns([2, 1], vertical_alignment="bottom")
        with date_col:
            chosen_date = st.date_input(
                "Choose a new delivery date",
                value=tomorrow,
                min_value=tomorrow,
                key=f"resched_date_{order_id}",
            )
        with btn_col:
            if st.button(
                "Confirm New Date",
                type="primary",
                width="stretch",
                key=f"resched_confirm_{order_id}",
            ):
                msg = reschedule_order_delivery(
                    customer_id, order_id, chosen_date.isoformat()
                )
                st.session_state[resched_key] = False
                st.session_state["pending_toast"] = msg
                st.rerun()


def render_orders_dashboard(customer_id: str) -> None:
    """Render full-width live order cards fetched fresh from MySQL on every rerun."""
    st.subheader("My Orders")
    if pending_action := st.session_state.pop("pending_delivery_action", None):
        target_oid = pending_action.get("order_id", "")
        action = pending_action.get("action", "")
        if action == "reschedule" and target_oid:
            st.session_state[f"reschedule_open_{target_oid}"] = True
            st.info(
                f"Select your preferred delivery date for Order **{target_oid}** below."
            )
        elif action == "confirm" and target_oid:
            st.info(
                f"Click **Yes, Available** on Order **{target_oid}** below to confirm today's delivery."
            )

    try:
        orders = get_customer_orders_with_tracking(customer_id)
    except Exception as exc:
        st.error(f"Could not load orders from MySQL: {exc}")
        return

    if not orders:
        st.info("You do not have any orders yet.")
        return

    st.caption(f"Showing {len(orders)} order(s), newest first")

    for order in orders:
        order_id = order["order_id"]
        with st.container(border=True, key=f"order_card_{order_id}"):
            top_left, top_right = st.columns([4.5, 1.5], vertical_alignment="center")
            with top_left:
                st.markdown(f"**{order['item_name']}**")
                st.caption(f"Order `{order_id}` · {order['category']}")
            with top_right:
                status = order["status"]
                badge_color = STATUS_BADGE_COLORS.get(status, "gray")
                with st.container(
                    key=f"status_badge_{order_id}", horizontal_alignment="right"
                ):
                    st.badge(status, color=badge_color)

            col_amount, col_date, col_addr = st.columns([1.2, 1.5, 2.5])
            with col_amount:
                st.markdown(f"**Amount:** ₹{order['amount']:,.2f}")
            with col_date:
                order_dt = order["order_date"]
                formatted_dt = (
                    order_dt.strftime("%d %b %Y, %I:%M %p")
                    if hasattr(order_dt, "strftime")
                    else str(order_dt)
                )
                st.markdown(f"**Ordered:** {formatted_dt}")
            with col_addr:
                st.markdown(f"**Shipping Address:** {order['shipping_address']}")

            latest_location = order.get("latest_location") or "Awaiting carrier scan"
            latest_eta = order.get("latest_eta") or "Pending"
            st.caption(f"Tracking: {latest_location} · ETA: {latest_eta}")

            if order.get("rescheduled_date"):
                resched = order["rescheduled_date"]
                resched_str = (
                    resched.strftime("%d %b %Y")
                    if hasattr(resched, "strftime")
                    else str(resched)
                )
                st.badge(
                    f"Rescheduled for {resched_str}",
                    icon=":material/event_available:",
                    color="orange",
                )

            if order["status"] == "OUT_FOR_DELIVERY":
                _render_out_for_delivery_actions(customer_id, order)
