from datetime import date, timedelta

import streamlit as st

from app.database.repositories.orders_repo import (
    confirm_delivery_availability,
    get_customer_orders_with_tracking,
    reschedule_order_delivery,
)
from frontend.illustrations import get_empty_cart_image_path, get_order_stepper_html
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

    st.info(
        "Your order is out for delivery today! Are you available to receive it?",
        title="Delivery today",
        icon=":material/local_shipping:",
    )
    col_yes, col_resched = st.columns(2)

    if col_yes.button(
        "Yes, I am available",
        icon=":material/check_circle:",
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
        "Reschedule date",
        icon=":material/calendar_month:",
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
                "Confirm new date",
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


def _render_empty_orders_state() -> None:
    """Render Panel 8 empty state when a customer has no orders yet."""
    _, mid_col, _ = st.columns([1.2, 1.4, 1.2])
    with mid_col:
        st.image(
            get_empty_cart_image_path(),
            width="stretch",
            alt="Empty orders illustration",
        )
    st.markdown("### No orders placed yet", text_alignment="center")
    st.caption(
        "Once you place an order, live tracking milestones and delivery controls appear here.",
        text_alignment="center",
    )
    with st.container(horizontal_alignment="center"):
        if st.button(
            "Start shopping",
            icon=":material/arrow_forward:",
            type="primary",
            key="empty_orders_shop_btn",
        ):
            st.session_state["active_page"] = "store"
            st.rerun()


def render_customer_dashboard(customer: dict) -> None:
    """Render Panel 2: Customer Dashboard overview with KPI cards, recent orders, and latest tracker."""
    st.subheader(f"Welcome back, {customer['name']}!", anchor=False)
    st.caption("Here is a live summary of your ShopEase orders and deliveries.")

    try:
        orders = get_customer_orders_with_tracking(customer["customer_id"])
    except Exception as exc:
        st.error(f"Could not load dashboard metrics from MySQL: {exc}")
        return

    total_orders = len(orders)
    total_spent = sum(
        float(o["amount"]) for o in orders if o["status"] != "CANCELLED"
    )
    active_count = sum(
        1
        for o in orders
        if o["status"] in ("PLACED", "PACKED", "SHIPPED", "OUT_FOR_DELIVERY", "RESCHEDULED")
    )

    k1, k2, k3 = st.columns(3)
    with k1:
        with st.container(key="kpi_blue"):
            st.metric("Total orders", total_orders, border=False)
    with k2:
        with st.container(key="kpi_green"):
            st.metric("Total spent", f"₹{total_spent:,.0f}", border=False)
    with k3:
        with st.container(key="kpi_violet"):
            st.metric("Active shipments", active_count, border=False)

    st.space("small")

    if not orders:
        _render_empty_orders_state()
        return

    left_col, right_col = st.columns([1.35, 1.2], gap="large")
    with left_col:
        with st.container(border=True, key="dashboard_recent_card"):
            h_col, btn_col = st.columns([3, 1.3], vertical_alignment="center")
            with h_col:
                st.markdown("**Recent orders**")
            with btn_col:
                if st.button(
                    "View all",
                    icon=":material/arrow_forward:",
                    type="tertiary",
                    width="stretch",
                    key="dash_view_all_orders",
                ):
                    st.session_state["active_page"] = "orders"
                    st.rerun()

            for order in orders[:4]:
                oid = order["order_id"]
                status = order["status"]
                badge_color = STATUS_BADGE_COLORS.get(status, "gray")
                r1, r2, r3 = st.columns([2.4, 1.4, 1.0], vertical_alignment="center")
                with r1:
                    st.markdown(f"**{order['item_name']}**")
                    st.caption(f"#{oid}")
                with r2:
                    st.badge(status, color=badge_color)
                with r3:
                    st.markdown(f"**₹{order['amount']:,.0f}**", text_alignment="right")

    with right_col:
        latest = orders[0]
        with st.container(border=True, key=f"order_card_dash_{latest['order_id']}"):
            st.markdown(f"**Live tracking · #{latest['order_id']}**")
            st.caption(latest["item_name"])
            st.html(get_order_stepper_html(latest["status"]))
            latest_loc = latest.get("latest_location") or "Awaiting carrier scan"
            latest_eta = latest.get("latest_eta") or "Pending"
            st.caption(f"Hub: {latest_loc} · ETA: {latest_eta}")
            if latest["status"] == "OUT_FOR_DELIVERY":
                _render_out_for_delivery_actions(customer["customer_id"], latest)


def render_orders_dashboard(customer_id: str) -> None:
    """Render full-width live order cards with visual 4-step tracking fetched fresh from MySQL."""
    st.subheader("My orders & tracking", icon=":material/local_shipping:", anchor=False)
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
                f"Click **Yes, I am available** on Order **{target_oid}** below to confirm today's delivery."
            )

    try:
        orders = get_customer_orders_with_tracking(customer_id)
    except Exception as exc:
        st.error(f"Could not load orders from MySQL: {exc}")
        return

    if not orders:
        _render_empty_orders_state()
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

            # Panel 6: Visual 4-Step Tracking Stepper
            st.html(get_order_stepper_html(status))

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
                st.markdown(f"**Shipping address:** {order['shipping_address']}")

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
