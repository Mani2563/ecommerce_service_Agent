import streamlit as st

from app.database.repositories.catalog_repo import (
    get_price_bounds,
    get_product_categories,
    list_products,
)
from frontend.illustrations import (
    get_empty_cart_image_path,
    get_hero_image_path,
    get_product_image_path,
)
from frontend.session import (
    add_to_cart,
    close_active_dialog,
    validate_cart_quantity,
)

CATEGORY_ICONS = {
    "All": ":material/apps:",
    "Electronics": ":material/devices:",
    "Mobile & Tablets": ":material/smartphone:",
    "Audio": ":material/headphones:",
    "Accessories": ":material/keyboard:",
    "Office": ":material/print:",
    "Wearables": ":material/watch:",
}


def _handle_add_to_cart_click(
    customer: dict | None, prod: dict, qty: int
) -> str | None:
    """Validate stock first, then add item for signed-in shoppers or prompt guests."""
    if error_msg := validate_cart_quantity(prod, int(qty)):
        st.toast(error_msg, icon=":material/error:")
        return error_msg

    if customer is None:
        st.session_state["selected_product"] = None
        st.session_state["pending_cart_addition"] = {
            "product": prod,
            "quantity": int(qty),
        }
        st.session_state["auth_notice"] = (
            f"Please sign in or create an account to add {prod['name']} to your cart."
        )
        st.session_state["post_login_dialog"] = None
        st.session_state["active_dialog"] = "auth"
        st.rerun()

    add_to_cart(prod, int(qty))
    st.session_state["pending_toast"] = (
        f"Added {int(qty)} × {prod['name']} to cart."
    )
    st.session_state["active_dialog"] = None
    st.session_state["selected_product"] = None
    st.rerun()


@st.dialog("Product details", width="large", on_dismiss=close_active_dialog)
def render_product_detail_dialog() -> None:
    """Render the product showcase dialog matching Panel 5 of the design system."""
    prod = st.session_state.get("selected_product")
    if not prod:
        st.info("Select any product from the catalog to inspect details.")
        return

    stock = int(prod["stock_quantity"])
    left_col, right_col = st.columns([1.15, 1.35], gap="large")

    with left_col:
        with st.container(key="product_visual_stage"):
            st.image(
                get_product_image_path(prod.get("slug", "")),
                width="stretch",
                alt=f"Studio view of {prod['name']}",
            )

    with right_col:
        st.badge(prod["category"], color="blue")
        st.markdown(f"## {prod['name']}")
        st.markdown(f"### ₹{prod['price']:,.0f}")
        if stock > 0:
            st.markdown(f":green[:material/check_circle: {stock} unit(s) ready to ship]")
        else:
            st.markdown(":red[:material/cancel: Currently out of stock]")
        st.write(prod["description"])

        q_col, b_col = st.columns([1, 2], vertical_alignment="bottom")
        with q_col:
            detail_qty = st.number_input(
                "Quantity",
                min_value=1,
                value=1,
                step=1,
                disabled=stock == 0,
                key=f"detail_qty_{prod['product_id']}",
            )
        detail_error = None
        with b_col:
            if st.button(
                "Add to cart",
                icon=":material/add_shopping_cart:",
                type="primary",
                disabled=stock == 0,
                width="stretch",
                key=f"detail_add_{prod['product_id']}",
            ):
                detail_error = _handle_add_to_cart_click(
                    st.session_state.get("customer"), prod, int(detail_qty)
                )
        if detail_error:
            st.error(detail_error, icon=":material/error:")

    st.space("small")
    tab_desc, tab_specs, tab_returns = st.tabs(
        ["Description", "Specifications", "Delivery & returns"]
    )
    with tab_desc:
        st.write(
            f"{prod['description']} Designed for reliable daily performance with "
            "live order tracking and AI-assisted support from checkout to doorstep."
        )
    with tab_specs:
        st.table(
            [
                {"Attribute": "Product ID", "Value": prod["product_id"]},
                {"Attribute": "Category", "Value": prod["category"]},
                {"Attribute": "Availability", "Value": f"{stock} in stock" if stock > 0 else "Out of stock"},
                {"Attribute": "Price", "Value": f"₹{prod['price']:,.2f}"},
            ],
            alt=f"Specifications for {prod['name']}",
        )
    with tab_returns:
        window_days = 14 if prod["category"].lower() == "apparel" else 7
        st.markdown(
            f"- **Standard dispatch:** Ships within 24 hours; Out for Delivery in ~48 hours.\n"
            f"- **Delivery control:** Confirm availability or reschedule to a future date.\n"
            f"- **Return window:** {window_days} days from delivery for eligible {prod['category']} orders."
        )


def _reset_store_filters(bounds: tuple[int, int]) -> None:
    """Reset storefront search, category, price range, and stock filters."""
    st.session_state["store_search_input"] = ""
    st.session_state["store_category_pills"] = "All"
    st.session_state["store_price_range"] = bounds
    st.session_state["store_in_stock"] = False


def render_storefront(customer: dict | None) -> None:
    """Render the public storefront with hero banner, category tiles, dynamic filters, and cards."""
    min_bound, max_bound = get_price_bounds()
    bounds = (min_bound, max_bound)
    current_range = st.session_state.get("store_price_range")
    is_valid_range = (
        isinstance(current_range, (tuple, list))
        and len(current_range) == 2
        and min_bound <= current_range[0] <= current_range[1] <= max_bound
    )
    if st.session_state.get("store_price_bounds") != bounds or not is_valid_range:
        st.session_state["store_price_bounds"] = bounds
        st.session_state["store_price_range"] = bounds

    # Panel 1: Hero Banner
    with st.container(key="store_hero"):
        hero_left, hero_right = st.columns([3.3, 1.5], vertical_alignment="center")
        with hero_left:
            st.markdown("## Smart shopping. Better living.")
            st.caption(
                "Discover curated electronics, audio & smart gear — backed by "
                "live tracking, instant delivery scheduling, and AI-powered support."
            )
            btn_row = st.container(horizontal=True, vertical_alignment="center")
            with btn_row:
                with st.container(key="hero_shop_btn"):
                    st.button(
                        "Shop now",
                        icon=":material/arrow_forward:",
                        key="hero_shop_now_trigger",
                        on_click=_reset_store_filters,
                        args=(bounds,),
                    )
                st.caption(f"Live catalog span: ₹{min_bound:,} – ₹{max_bound:,}")
        with hero_right:
            st.image(
                get_hero_image_path(),
                width="stretch",
                alt="Wireless flagship headphones featured in ShopEase tech collection",
            )

    # Top Categories row
    categories = get_product_categories()
    st.subheader("Top categories", anchor=False)
    current_cat = st.session_state.get("store_category_pills", "All")
    if current_cat not in categories:
        current_cat = "All"

    cat_cols = st.columns(min(len(categories), 7))
    for col, cat_name in zip(cat_cols, categories[:7]):
        icon = CATEGORY_ICONS.get(cat_name, ":material/category:")
        if col.button(
            cat_name,
            icon=icon,
            type="primary" if current_cat == cat_name else "secondary",
            width="stretch",
            key=f"cat_tile_{cat_name}",
        ):
            st.session_state["store_category_pills"] = cat_name
            st.rerun()

    # Search & Dynamic Filters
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

        selected_category = st.pills(
            "Filter by category",
            options=categories,
            default="All",
            key="store_category_pills",
        )
        if not selected_category:
            selected_category = "All"

    if isinstance(price_range, (tuple, list)) and len(price_range) == 2:
        sel_min, sel_max = int(price_range[0]), int(price_range[1])
    else:
        sel_min, sel_max = min_bound, int(price_range)

    products = list_products(
        search_query=search_query,
        category=selected_category,
        min_price=float(sel_min),
        max_price=float(sel_max),
        in_stock_only=in_stock_only,
    )

    if not products:
        _, mid_col, _ = st.columns([1.2, 1.4, 1.2])
        with mid_col:
            st.image(
                get_empty_cart_image_path(),
                width="stretch",
                alt="No matching products illustration",
            )
        st.markdown("### No matching products found", text_alignment="center")
        st.caption(
            "Try clearing your search term or widening the price filter.",
            text_alignment="center",
        )
        with st.container(horizontal_alignment="center"):
            st.button(
                "Reset filters",
                icon=":material/restart_alt:",
                type="primary",
                key="store_empty_reset_btn",
                on_click=_reset_store_filters,
                args=(bounds,),
            )
        return

    with st.container(horizontal=True, vertical_alignment="center"):
        st.subheader("Featured products", anchor=False)
        st.caption(
            f"Showing {len(products)} product(s) · ₹{sel_min:,} to ₹{sel_max:,}"
        )

    for start in range(0, len(products), 3):
        row_products = products[start : start + 3]
        cols = st.columns(3)
        for col, prod in zip(cols, row_products):
            pid = prod["product_id"]
            stock = int(prod["stock_quantity"])
            slug = prod.get("slug", "")
            with col:
                with st.container(
                    border=True, height="stretch", key=f"product_card_{pid}"
                ):
                    st.image(
                        get_product_image_path(slug),
                        width="stretch",
                        alt=f"Product image of {prod['name']}",
                    )
                    top_l, top_r = st.columns([2.1, 1.3], vertical_alignment="center")
                    with top_l:
                        st.markdown(f"#### {prod['name']}")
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

                    qty_col, btn_col, info_col = st.columns(
                        [0.95, 1.85, 0.7], vertical_alignment="bottom"
                    )
                    with qty_col:
                        qty = st.number_input(
                            "Quantity",
                            label_visibility="collapsed",
                            min_value=1,
                            value=1,
                            step=1,
                            disabled=stock == 0,
                            key=f"qty_{pid}",
                        )
                    card_error = None
                    with btn_col:
                        if st.button(
                            "Add to cart",
                            icon=":material/add_shopping_cart:",
                            type="primary",
                            disabled=stock == 0,
                            width="stretch",
                            key=f"add_cart_{pid}",
                        ):
                            card_error = _handle_add_to_cart_click(
                                customer, prod, int(qty)
                            )
                    if card_error:
                        st.error(card_error, icon=":material/error:")
                    with info_col:
                        if st.button(
                            "",
                            icon=":material/visibility:",
                            help=f"View details for {prod['name']}",
                            width="stretch",
                            key=f"view_prod_{pid}",
                        ):
                            st.session_state["selected_product"] = prod
                            st.session_state["active_dialog"] = "product"
                            st.rerun()
