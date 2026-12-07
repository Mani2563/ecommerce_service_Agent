import streamlit as st

from backend.repositories.catalog_repo import (
    get_price_bounds,
    get_product_categories,
    list_products,
)
from frontend.session import add_to_cart, get_active_cart_key

PRODUCT_ICONS = {
    "laptop": ":material/laptop_mac:",
    "smartphone": ":material/smartphone:",
    "headphones": ":material/headphones:",
    "keyboard": ":material/keyboard:",
    "mouse": ":material/mouse:",
    "monitor": ":material/monitor:",
    "printer": ":material/print:",
    "tablet": ":material/tablet_mac:",
    "speaker": ":material/speaker:",
    "smartwatch": ":material/watch:",
}


def render_storefront(customer: dict | None) -> None:
    """Render the public product catalog with dynamic price bounds, search, and filters."""
    min_bound, max_bound = get_price_bounds()
    bounds = (min_bound, max_bound)
    if st.session_state.get("store_price_bounds") != bounds:
        st.session_state["store_price_bounds"] = bounds
        st.session_state["store_price_range"] = bounds

    with st.container(key="store_hero"):
        hero_left, hero_right = st.columns([4, 1.4], vertical_alignment="center")
        with hero_left:
            st.markdown("## Explore tech built for everyday work")
            st.caption(
                "Browse live inventory, filter by category or budget, and check out anytime. "
                "Instant AI order support included once signed in."
            )
        with hero_right:
            st.metric(
                "Price span",
                f"₹{min_bound:,} – ₹{max_bound:,}",
            )

    with st.container(border=True, key="store_filter_bar"):
        search_col, price_col, stock_col = st.columns(
            [2.4, 2.2, 1.0], vertical_alignment="bottom"
        )
        with search_col:
            search_query = st.text_input(
                "Search catalog",
                placeholder="Search laptop, mouse, headphones, printer...",
                key="store_search_input",
            )
        with price_col:
            if min_bound < max_bound:
                step = 10 if (max_bound - min_bound) % 10 == 0 else 1
                price_range = st.slider(
                    "Price range (₹)",
                    min_value=min_bound,
                    max_value=max_bound,
                    step=step,
                    key="store_price_range",
                )
            else:
                st.caption(f"Fixed catalog price: **₹{min_bound:,}**")
                price_range = bounds
        with stock_col:
            in_stock_only = st.checkbox(
                "In stock only", value=False, key="store_in_stock"
            )

        categories = get_product_categories()
        selected_category = st.pills(
            "Category",
            options=categories,
            default="All",
            key="store_category_pills",
        )
        if not selected_category:
            selected_category = "All"

    if customer and customer.get("account_type") == "PRIME":
        with st.container(border=True, key="prime_family_bar"):
            p_left, p_right = st.columns([2, 3], vertical_alignment="center")
            with p_left:
                st.markdown("**Prime family cart**")
                st.caption("Each family member on your Prime account keeps a separate cart.")
            with p_right:
                member_name = st.text_input(
                    "Active family member",
                    value=st.session_state.get("family_member") or customer["name"],
                    placeholder="Enter family member name (e.g., Mom, Aarav)",
                    key="prime_family_member_input",
                )
                st.session_state["family_member"] = member_name.strip() or customer["name"]
                st.caption(f"Shopping as: **{get_active_cart_key()}**")

    products = list_products(
        search_query=search_query,
        category=selected_category,
        min_price=float(price_range[0]),
        max_price=float(price_range[1]),
        in_stock_only=in_stock_only,
    )

    if not products:
        st.info("No products match your search or filters.", icon=":material/search_off:")
        return

    st.caption(f"Showing {len(products)} product(s) · ₹{price_range[0]:,} to ₹{price_range[1]:,}")

    for start in range(0, len(products), 3):
        row_products = products[start : start + 3]
        cols = st.columns(3)
        for col, prod in zip(cols, row_products):
            pid = prod["product_id"]
            stock = int(prod["stock_quantity"])
            icon = PRODUCT_ICONS.get(prod.get("slug", ""), ":material/devices:")
            with col:
                with st.container(
                    border=True, height="stretch", key=f"product_card_{pid}"
                ):
                    top_l, top_r = st.columns([2.2, 1.3], vertical_alignment="center")
                    with top_l:
                        st.markdown(f"#### {icon} {prod['name']}")
                    with top_r:
                        with st.container(horizontal_alignment="right"):
                            st.badge(prod["category"], color="blue")

                    st.caption(prod["description"])
                    st.space("stretch")

                    price_col, stock_col = st.columns(2, vertical_alignment="center")
                    with price_col:
                        st.markdown(f"### ₹{prod['price']:,.0f}")
                    with stock_col:
                        with st.container(horizontal_alignment="right"):
                            if stock > 0:
                                st.markdown(f":green[● {stock} in stock]")
                            else:
                                st.markdown(":red[● Out of stock]")

                    qty_col, btn_col = st.columns(
                        [1, 2], vertical_alignment="bottom"
                    )
                    with qty_col:
                        qty = st.number_input(
                            "Quantity",
                            label_visibility="collapsed",
                            min_value=1,
                            max_value=max(1, stock),
                            value=1,
                            disabled=stock == 0,
                            key=f"qty_{pid}",
                        )
                    with btn_col:
                        if st.button(
                            "Add to cart",
                            icon=":material/add_shopping_cart:",
                            type="primary",
                            disabled=stock == 0,
                            width="stretch",
                            key=f"add_cart_{pid}",
                        ):
                            add_to_cart(prod, int(qty))
                            st.session_state["pending_toast"] = (
                                f"Added {int(qty)} × {prod['name']} to cart."
                            )
                            st.rerun()
