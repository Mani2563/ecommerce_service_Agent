STATUS_BADGE_COLORS = {
    "PLACED": "gray",
    "PACKED": "orange",
    "SHIPPED": "blue",
    "OUT_FOR_DELIVERY": "violet",
    "RESCHEDULED": "orange",
    "DELIVERED": "green",
    "CANCELLED": "red",
    "RETURN_INITIATED": "yellow",
    "REPLACEMENT_INITIATED": "yellow",
}

PRIORITY_BADGE_COLORS = {
    "HIGH": "red",
    "MEDIUM": "orange",
    "LOW": "gray",
}

CUSTOM_CSS = """
<style>
.st-key-portal_header {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 14px;
    box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
    padding: 0.75rem 1.25rem;
}
.st-key-store_hero {
    background: linear-gradient(135deg, #EEF2FF 0%, #FFFFFF 65%, #F8FAFC 100%);
    border: 1px solid #E0E7FF;
    border-radius: 14px;
    padding: 1.15rem 1.4rem;
}
.st-key-store_filter_bar,
.st-key-login_card,
.st-key-admin_status_panel,
.st-key-prime_family_bar {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 14px;
    box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
    padding: 0.9rem 1.15rem;
}
[class*="st-key-order_card_"],
[class*="st-key-ticket_card_"],
[class*="st-key-product_card_"] {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 14px;
    box-shadow: 0 2px 8px rgba(15, 23, 42, 0.04);
    padding: 0.9rem 1rem;
    transition: box-shadow 0.15s ease, border-color 0.15s ease;
}
[class*="st-key-product_card_"]:hover {
    border-color: #C7D2FE;
    box-shadow: 0 8px 20px rgba(79, 70, 229, 0.08);
}
[class*="st-key-status_badge_"] span {
    border-radius: 9999px !important;
    font-weight: 600 !important;
    padding: 0.2rem 0.75rem !important;
}
</style>
"""
