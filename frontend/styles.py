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
    box-shadow: 0 2px 12px rgba(15, 23, 42, 0.04);
    padding: 0.7rem 1.2rem;
}

.st-key-store_hero {
    background: linear-gradient(135deg, #0F172A 0%, #1E293B 54%, #0F766E 100%);
    border: none;
    border-radius: 18px;
    box-shadow: 0 12px 28px rgba(15, 23, 42, 0.20);
    padding: 1.75rem 2rem;
    color: #FFFFFF;
}
.st-key-store_hero h1,
.st-key-store_hero h2,
.st-key-store_hero h3,
.st-key-store_hero [data-testid="stCaptionContainer"],
.st-key-store_hero [data-testid="stCaptionContainer"] * {
    color: #FFFFFF !important;
}
.st-key-store_hero .st-key-hero_shop_btn button,
.st-key-store_hero .st-key-hero_shop_btn button *,
.st-key-store_hero .st-key-hero_shop_btn button [data-testid="stMarkdownContainer"] p {
    background-color: #FFFFFF !important;
    color: #0F172A !important;
    border: none !important;
    font-weight: 600 !important;
}
.st-key-store_hero .st-key-hero_shop_btn button:hover,
.st-key-store_hero .st-key-hero_shop_btn button:hover *,
.st-key-store_hero .st-key-hero_shop_btn button:hover [data-testid="stMarkdownContainer"] p {
    background-color: #F0FDFA !important;
    color: #0F766E !important;
}

.st-key-store_filter_bar,
.st-key-admin_status_panel,
.st-key-dashboard_recent_card,
.st-key-admin_activity_card,
.st-key-admin_chart_card,
.st-key-admin_stock_chart_card {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 14px;
    box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
    padding: 1rem 1.2rem;
}

[class*="st-key-product_card_"],
[class*="st-key-order_card_"],
[class*="st-key-ticket_card_"] {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 16px;
    box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
    padding: 0.95rem 1.05rem;
    transition: transform 0.15s ease, box-shadow 0.15s ease, border-color 0.15s ease;
}
[class*="st-key-product_card_"]:hover {
    border-color: #93C5FD;
    box-shadow: 0 12px 26px rgba(37, 99, 235, 0.10);
    transform: translateY(-2px);
}

.st-key-kpi_blue {
    background: linear-gradient(135deg, #EFF6FF 0%, #FFFFFF 100%);
    border: 1px solid #BFDBFE;
    border-radius: 14px;
    padding: 0.9rem 1.1rem;
}
.st-key-kpi_green {
    background: linear-gradient(135deg, #ECFDF5 0%, #FFFFFF 100%);
    border: 1px solid #A7F3D0;
    border-radius: 14px;
    padding: 0.9rem 1.1rem;
}
.st-key-kpi_violet {
    background: linear-gradient(135deg, #F5F3FF 0%, #FFFFFF 100%);
    border: 1px solid #DDD6FE;
    border-radius: 14px;
    padding: 0.9rem 1.1rem;
}
.st-key-kpi_amber {
    background: linear-gradient(135deg, #FFFBEB 0%, #FFFFFF 100%);
    border: 1px solid #FDE68A;
    border-radius: 14px;
    padding: 0.9rem 1.1rem;
}

.st-key-sidebar_help_card {
    background: linear-gradient(145deg, #312E81 0%, #2563EB 100%);
    border: 1px solid rgba(147, 197, 253, 0.35);
    border-radius: 14px;
    padding: 1rem;
    color: #FFFFFF;
}
.st-key-sidebar_help_card p,
.st-key-sidebar_help_card span,
.st-key-sidebar_help_card strong {
    color: #FFFFFF !important;
}

.st-key-auth_welcome_panel {
    background: linear-gradient(155deg, #1E3A8A 0%, #2563EB 55%, #6366F1 100%);
    border-radius: 14px;
    padding: 1.5rem 1.35rem;
    color: #FFFFFF;
}
.st-key-auth_welcome_panel h2,
.st-key-auth_welcome_panel h3,
.st-key-auth_welcome_panel p,
.st-key-auth_welcome_panel span {
    color: #FFFFFF !important;
}

.st-key-product_visual_stage {
    background: linear-gradient(145deg, #F1F5F9 0%, #EFF6FF 100%);
    border: 1px solid #E2E8F0;
    border-radius: 14px;
    padding: 0.65rem;
}

[class*="st-key-status_badge_"] span {
    border-radius: 9999px !important;
    font-weight: 600 !important;
    padding: 0.2rem 0.75rem !important;
}

.st-key-trust_footer {
    background-color: #F8FAFC;
    border-top: 1px solid #E2E8F0;
    border-radius: 12px;
    padding: 0.75rem 1rem;
}
</style>
"""
