import streamlit as st

from backend.repositories.orders_repo import (
    admin_update_order_status,
    get_all_orders,
    get_refund_logs,
    sync_order_statuses,
)
from backend.repositories.tickets_repo import get_all_tickets, resolve_ticket
from backend.services.email_service import get_email_logs
from frontend.session import logout_session
from frontend.styles import PRIORITY_BADGE_COLORS


def render_admin_portal() -> None:
    """Render the 3-tab Super Admin Operations, Tickets, and Audit Logs dashboard."""
    with st.container(key="portal_header"):
        left_col, sync_col, logout_col = st.columns(
            [6, 2, 1], vertical_alignment="center"
        )
        with left_col:
            st.markdown("### :indigo[ShopEase] Super Admin Portal")
            st.caption("Global order control, ticket escalation queue, and audit logs")
        with sync_col:
            if st.button(
                "Sync Order Timers",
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

    tab_orders, tab_tickets, tab_logs = st.tabs(
        ["Orders & Status Control", "Support Tickets", "Audit Logs"]
    )

    with tab_orders:
        orders = get_all_orders()
        if not orders:
            st.info("No orders found in database.")
        else:
            ofd_count = sum(1 for o in orders if o["status"] == "OUT_FOR_DELIVERY")
            avail_count = sum(
                1 for o in orders if o.get("customer_response") == "Available Today"
            )
            resched_count = sum(
                1
                for o in orders
                if str(o.get("customer_response", "")).startswith("Rescheduled")
            )
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Total Orders", len(orders), border=True)
            m2.metric("Out for Delivery", ofd_count, border=True)
            m3.metric("Confirmed Available", avail_count, border=True)
            m4.metric("Rescheduled", resched_count, border=True)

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
                st.subheader("Update Order Status")
                order_lookup = {o["order_id"]: o for o in orders}
                col_oid, col_status = st.columns(2)
                with col_oid:
                    selected_oid = st.selectbox(
                        "Select Order",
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
                        "New Status",
                        options=status_options,
                        index=default_idx,
                        key="admin_status_select",
                    )

                col_loc, col_det = st.columns(2)
                with col_loc:
                    location = st.text_input(
                        "Hub / Location",
                        value="Central Dispatch Hub",
                        key="admin_location_input",
                    )
                with col_det:
                    details = st.text_input(
                        "Tracking Details",
                        value="Updated by Super Admin",
                        key="admin_details_input",
                    )

                if st.button(
                    "Update Status",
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

    with tab_tickets:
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
                                "Mark Resolved",
                                type="primary",
                                width="stretch",
                                key=f"resolve_tkt_{tid}",
                            ):
                                msg = resolve_ticket(tid)
                                st.session_state["pending_toast"] = msg
                                st.rerun()

    with tab_logs:
        st.subheader("Email Notifications")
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
        st.subheader("Returns & Refunds")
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
