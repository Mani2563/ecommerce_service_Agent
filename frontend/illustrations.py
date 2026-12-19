import html
from pathlib import Path

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
PRODUCTS_ASSETS_DIR = ASSETS_DIR / "products"


def get_product_image_path(slug: str) -> str:
    """Return the local studio photo path matching a product slug, or default fallback."""
    clean_slug = (slug or "").strip().lower()
    for ext in ("jpg", "jpeg", "png", "webp"):
        candidate = PRODUCTS_ASSETS_DIR / f"{clean_slug}.{ext}"
        if candidate.is_file():
            return str(candidate)
    return str(PRODUCTS_ASSETS_DIR / "default.jpg")


def get_hero_image_path() -> str:
    """Return the hero headphones banner image path."""
    return str(ASSETS_DIR / "hero_headphones.png")


def get_empty_cart_image_path() -> str:
    """Return the empty-cart illustration image path."""
    return str(ASSETS_DIR / "empty_cart.png")


def get_auth_bag_image_path() -> str:
    """Return the login welcome shopping-bag illustration path."""
    return str(ASSETS_DIR / "auth_bag.png")


def get_order_stepper_html(status: str) -> str:
    """Render a 4-stage visual order progress timeline bar (HTML-only, no SVG tags)."""
    clean = (status or "PLACED").strip().upper()
    if clean == "CANCELLED":
        return (
            '<div style="background:#FEF2F2;border:1px solid #FECACA;border-radius:10px;'
            'padding:8px 12px;font-size:12.5px;font-weight:600;color:#B91C1C;">'
            "Order cancelled — no further shipment steps scheduled."
            "</div>"
        )

    step_index_map = {
        "PLACED": 0,
        "PACKED": 0,
        "SHIPPED": 1,
        "OUT_FOR_DELIVERY": 2,
        "RESCHEDULED": 2,
        "DELIVERED": 3,
        "RETURN_INITIATED": 3,
        "REPLACEMENT_INITIATED": 3,
    }
    current_idx = step_index_map.get(clean, 0)
    steps = [
        ("Ordered", "Confirmed" if clean == "PLACED" else "Packed"),
        ("Shipped", "In transit"),
        ("Out for Delivery", "Rescheduled" if clean == "RESCHEDULED" else "Courier assigned"),
        ("Delivered", clean.replace("_", " ").title() if clean != "DELIVERED" else "Completed"),
    ]

    nodes_html = []
    for idx, (title, subtitle) in enumerate(steps):
        if idx < current_idx or (idx == 3 and current_idx == 3):
            circle_bg, circle_fg, icon_txt = "#10B981", "#FFFFFF", "&#10003;"
            title_col = "#0F172A"
        elif idx == current_idx:
            circle_bg, circle_fg, icon_txt = "#2563EB", "#FFFFFF", str(idx + 1)
            title_col = "#1D4ED8"
        else:
            circle_bg, circle_fg, icon_txt = "#E2E8F0", "#64748B", str(idx + 1)
            title_col = "#64748B"

        connector = ""
        if idx < len(steps) - 1:
            line_col = "#10B981" if idx < current_idx else "#CBD5E1"
            connector = (
                f'<div style="flex:1;height:3px;background:{line_col};margin:11px 6px 0 6px;border-radius:2px;"></div>'
            )

        nodes_html.append(
            f"""
            <div style="display:flex;flex-direction:column;align-items:center;min-width:86px;text-align:center;">
              <div style="width:24px;height:24px;border-radius:999px;background:{circle_bg};color:{circle_fg};
                          font-size:12px;font-weight:700;display:flex;align-items:center;justify-content:center;">
                {icon_txt}
              </div>
              <div style="font-size:12px;font-weight:600;color:{title_col};margin-top:4px;">{html.escape(title)}</div>
              <div style="font-size:11px;color:#64748B;">{html.escape(subtitle)}</div>
            </div>
            {connector}
            """
        )

    return (
        '<div style="display:flex;align-items:flex-start;justify-content:space-between;'
        'background:#F8FAFC;border:1px solid #E2E8F0;border-radius:12px;padding:10px 14px;overflow-x:auto;">'
        + "".join(nodes_html)
        + "</div>"
    )
