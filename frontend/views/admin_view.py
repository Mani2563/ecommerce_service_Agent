from collections import defaultdict

import pandas as pd
import streamlit as st

from app.database.repositories.catalog_repo import list_products
from app.database.repositories.orders_repo import (
    admin_update_order_status,
    get_all_orders,
    get_refund_logs,
    sync_order_statuses,
)
from app.database.repositories.tickets_repo import get_all_tickets, resolve_ticket
from app.services.email_service import get_email_logs
from frontend.session import logout_session
from frontend.styles import PRIORITY_BADGE_COLORS, STATUS_BADGE_COLORS


def _render_admin_sidebar() -> str:
    """Render Panel 4's dark navy Admin sidebar and return active section key."""
    with st.sidebar:
        st.markdown("### :material/shield_person: ShopEase Admin")
        st.caption("Operations, fulfillment & SLA control")
        st.space("small")

        section = st.session_state.get("admin_section", "Overview")
        nav_items = [
            ("Overview", ":material/dashboard:"),
            ("Orders & status", ":material/inventory_2:"),
            ("Support tickets", ":material/confirmation_number:"),
            ("Audit logs", ":material/receipt_long:"),
        ]
        for label, icon in nav_items:
            if st.button(
                label,
                icon=icon,
                type="primary" if section == label else "secondary",
                width="stretch",
                key=f"admin_side_{label}",
            ):
                st.session_state["admin_section"] = label
                st.rerun()

        st.space("large")
        if st.button(
            "Sync order timers",
            icon=":material/sync:",
            width="stretch",
            key="admin_side_sync",
        ):
            stats = sync_order_statuses()
            st.session_state["pending_toast"] = (
                f"Synced orders: {stats['shipped']} shipped, "
                f"{stats['out_for_delivery']} out for delivery, "
                f"{stats['emails_triggered']} email(s) triggered."
            )
            st.rerun()

        if st.button(
            "Sign out",
            icon=":material/logout:",
            width="stretch",
            key="admin_side_logout",
        ):
            logout_session()
            st.rerun()

    return st.session_state.get("admin_section", "Overview")


def _build_sales_chart_df(orders: list[dict]) -> pd.DataFrame:
    """Aggregate non-cancelled order revenue by calendar day for ECharts."""
    by_day: dict[str, float] = defaultdict(float)
    for order in orders:
        if order.get("status") == "CANCELLED":
            continue
        dt = order.get("order_date")
        day_label = dt.strftime("%Y-%m-%d") if hasattr(dt, "strftime") else str(dt)[:10]
        by_day[day_label] += float(order.get("amount", 0.0))

    sorted_days = sorted(by_day.items())
    return pd.DataFrame(
        [{"Date": day, "Sales": round(total, 2)} for day, total in sorted_days]
    )


def _build_stock_chart_df() -> pd.DataFrame:
    """Return remaining stock quantity per catalog product for the Admin bar chart."""
    products = list_products()
    rows = sorted(
        [
            {"Item": p["name"], "Quantity": int(p["stock_quantity"])}
            for p in products
        ],
        key=lambda item: item["Quantity"],
    )
    return pd.DataFrame(rows)


def _render_orders_table_and_controls(orders: list[dict]) -> None:
    """Render full interactive orders table and status mutation panel."""
    st.dataframe(
        orders,
        width="stretch",
        hide_index=True,
        column_order=[
            "order_id",
            "customer_name",
            "item_name",
            "status",
            "customer_response",
            "rescheduled_date",
            "ofd_email_status",
            "amount",
            "order_date",
        ],
        column_config={
            "order_id": st.column_config.TextColumn("Order ID"),
            "customer_name": st.column_config.TextColumn("Customer"),
            "item_name": st.column_config.TextColumn("Item"),
            "status": st.column_config.TextColumn("Status"),
            "customer_response": st.column_config.TextColumn("Customer Response"),
            "rescheduled_date": st.column_config.DateColumn("Rescheduled Date"),
            "ofd_email_status": st.column_config.TextColumn("OFD Email"),
            "amount": st.column_config.NumberColumn("Amount (₹)", format="₹%.2f"),
            "order_date": st.column_config.DatetimeColumn("Order Date"),
        },
        alt="All customer orders and delivery availability responses across ShopEase",
    )

    with st.container(border=True, key="admin_status_panel"):
        st.subheader("Update order status", anchor=False)
        order_lookup = {o["order_id"]: o for o in orders}
        col_oid, col_status = st.columns(2)
        with col_oid:
            selected_oid = st.selectbox(
                "Select order",
                options=list(order_lookup.keys()),
                format_func=lambda oid: (
                    f"{oid} — {order_lookup[oid]['customer_name']} "
                    f"({order_lookup[oid]['status']})"
                ),
                key="admin_order_select",
            )
        with col_status:
            status_options = [
                "PLACED",
                "PACKED",
                "SHIPPED",
                "OUT_FOR_DELIVERY",
                "DELIVERED",
                "CANCELLED",
            ]
            current_status = order_lookup[selected_oid]["status"]
            default_idx = (
                status_options.index(current_status)
                if current_status in status_options
                else 0
            )
            new_status = st.selectbox(
                "New status",
                options=status_options,
                index=default_idx,
                key="admin_status_select",
            )

        col_loc, col_det = st.columns(2)
        with col_loc:
            location = st.text_input(
                "Hub / location",
                value="Central Dispatch Hub",
                key="admin_location_input",
            )
        with col_det:
            details = st.text_input(
                "Tracking details",
                value="Updated by Super Admin",
                key="admin_details_input",
            )

        if st.button(
            "Update status",
            type="primary",
            key="admin_update_status_btn",
        ):
            try:
                res = admin_update_order_status(
                    selected_oid, new_status, location, details
                )
            except Exception as exc:
                st.error(f"Failed to update order status: {exc}")
            else:
                toast_text = f"Order {res['order_id']} updated to {res['status']}."
                if res.get("email_status"):
                    toast_text += f" Out-for-Delivery email: {res['email_status']}."
                st.session_state["pending_toast"] = toast_text
                st.rerun()


def render_admin_portal() -> None:
    """Render Panel 4: Dark-sidebar Super Admin Operations, Analytics, Tickets, and Logs."""
    section = _render_admin_sidebar()

    with st.container(key="portal_header"):
        left_col, sync_col, logout_col = st.columns(
            [6, 2, 1], vertical_alignment="center"
        )
        with left_col:
            st.markdown("### :blue[:material/admin_panel_settings: Admin dashboard]")
            st.caption("Manage store orders, delivery responses, tickets, and audit logs")
        with sync_col:
            if st.button(
                "Sync order timers",
                icon=":material/sync:",
                width="stretch",
                key="admin_sync_orders",
            ):
                stats = sync_order_statuses()
                st.session_state["pending_toast"] = (
                    f"Synced orders: {stats['shipped']} shipped, "
                    f"{stats['out_for_delivery']} out for delivery, "
                    f"{stats['emails_triggered']} email(s) triggered."
                )
                st.rerun()
        with logout_col:
            if st.button("Logout", width="stretch", key="admin_logout_button"):
                logout_session()
                st.rerun()

    st.space("small")

    orders = get_all_orders()

    if section == "Overview":
        if not orders:
            st.info("No orders found in database.")
        else:
            total_sales = sum(
                float(o["amount"]) for o in orders if o["status"] != "CANCELLED"
            )
            ofd_count = sum(1 for o in orders if o["status"] == "OUT_FOR_DELIVERY")
            responded_count = sum(
                1
                for o in orders
                if o.get("customer_response") == "Available Today"
                or str(o.get("customer_response", "")).startswith("Rescheduled")
            )

            m1, m2, m3, m4 = st.columns(4)
            with m1:
                with st.container(key="kpi_blue"):
                    st.metric("Total sales", f"₹{total_sales:,.0f}", border=False)
            with m2:
                with st.container(key="kpi_green"):
                    st.metric("Total orders", len(orders), border=False)
            with m3:
                with st.container(key="kpi_violet"):
                    st.metric("Out for delivery", ofd_count, border=False)
            with m4:
                with st.container(key="kpi_amber"):
                    st.metric("Customer responses", responded_count, border=False)

            st.space("small")
            chart_col, activity_col = st.columns([1.65, 1.0], gap="large")
            with chart_col:
                with st.container(border=True, key="admin_chart_card"):
                    st.markdown("**Sales overview**")
                    chart_df = _build_sales_chart_df(orders)
                    if not chart_df.empty:
                        st.echarts_chart(
                            {
                                "tooltip": {"trigger": "axis"},
                                "dataset": {"source": chart_df},
                                "xAxis": {"type": "category"},
                                "yAxis": {"type": "value"},
                                "series": [
                                    {
                                        "type": "line",
                                        "smooth": True,
                                        "areaStyle": {"opacity": 0.16},
                                        "encode": {"x": "Date", "y": "Sales"},
                                    }
                                ],
                            },
                            height=250,
                            key="admin_sales_echarts",
                            alt="Daily order sales trend across ShopEase",
                        )
                    else:
                        st.caption("No active sales data to plot yet.")

                st.space("small")
                with st.container(border=True, key="admin_stock_chart_card"):
                    st.markdown("**Inventory stock remaining**")
                    stock_df = _build_stock_chart_df()
                    if not stock_df.empty:
                        st.echarts_chart(
                            {
                                "tooltip": {"trigger": "axis"},
                                "dataset": {"source": stock_df},
                                "xAxis": {
                                    "type": "category",
                                    "axisLabel": {"rotate": 30, "interval": 0},
                                },
                                "yAxis": {"type": "value", "name": "Qty"},
                                "grid": {"bottom": 62},
                                "series": [
                                    {
                                        "type": "bar",
                                        "name": "Quantity left",
                                        "encode": {"x": "Item", "y": "Quantity"},
                                    }
                                ],
                            },
                            height=250,
                            key="admin_stock_echarts",
                            alt="Remaining stock quantity for each product in ShopEase inventory",
                        )
                    else:
                        st.caption("No products found in catalog.")

            with activity_col:
                with st.container(border=True, key="admin_activity_card"):
                    st.markdown("**Recent activities**")
                    st.caption(f"Latest {len(orders)} order(s) · scroll for older activity")
                    with st.container(height=550, border=False):
                        for order in orders:
                            oid = order["order_id"]
                            st.markdown(
                                f"Order **`{oid}`** · {order['customer_name']} — "
                                f":{STATUS_BADGE_COLORS.get(order['status'], 'gray')}-badge[{order['status']}]"
                            )
                            st.caption(
                                f"{order['item_name']} · Response: {order.get('customer_response', '—')}"
                            )

            st.space("small")
            _render_orders_table_and_controls(orders)

    elif section == "Orders & status":
        if not orders:
            st.info("No orders found in database.")
        else:
            _render_orders_table_and_controls(orders)

    elif section == "Support tickets":
        tickets = get_all_tickets()
        if not tickets:
            st.info("No support tickets found.")
        else:
            for tkt in tickets:
                tid = tkt["ticket_id"]
                with st.container(border=True, key=f"ticket_card_{tid}"):
                    c1, c2, c3 = st.columns([4, 1.2, 1.3], vertical_alignment="center")
                    with c1:
                        order_ref = (
                            f"Order `{tkt['order_id']}`"
                            if tkt["order_id"]
                            else "Account-level"
                        )
                        st.markdown(
                            f"**{tid}** · {tkt['customer_name']} (`{tkt['customer_id']}`) · {order_ref}"
                        )
                        st.markdown(tkt["issue"])
                        st.caption(f"Created: {tkt['created_at']:%d %b %Y, %I:%M %p}")
                    with c2:
                        st.badge(
                            tkt["priority"],
                            color=PRIORITY_BADGE_COLORS.get(tkt["priority"], "gray"),
                        )
                        st.badge(
                            tkt["status"],
                            color="green" if tkt["status"] == "RESOLVED" else "red",
                        )
                    with c3:
                        if tkt["status"] == "OPEN":
                            if st.button(
                                "Mark resolved",
                                type="primary",
                                width="stretch",
                                key=f"resolve_tkt_{tid}",
                            ):
                                msg = resolve_ticket(tid)
                                st.session_state["pending_toast"] = msg
                                st.rerun()

    elif section == "Audit logs":
        st.subheader("Email notifications", anchor=False)
        email_logs = get_email_logs()
        if email_logs:
            st.dataframe(
                email_logs,
                width="stretch",
                hide_index=True,
                alt="Automated delivery and reschedule email notifications",
            )
        else:
            st.info("No email notifications logged yet.")

        st.space("small")
        st.subheader("Returns & refunds", anchor=False)
        refund_logs = get_refund_logs()
        if refund_logs:
            st.dataframe(
                refund_logs,
                width="stretch",
                hide_index=True,
                alt="Customer returns and refunds audit log",
            )
        else:
            st.info("No returns or refund requests recorded yet.")
