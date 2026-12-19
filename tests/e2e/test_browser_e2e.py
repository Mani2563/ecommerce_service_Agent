import os

import pytest
from playwright.sync_api import Page, expect


@pytest.mark.e2e
def test_storefront_renders_and_filters(page: Page, streamlit_server: str) -> None:
    page.goto(streamlit_server, wait_until="domcontentloaded")
    expect(page.get_by_text("Smart shopping. Better living.")).to_be_visible(
        timeout=20_000
    )
    expect(page.get_by_text("Featured products")).to_be_visible()
    expect(page.get_by_text("Laptop", exact=True).first).to_be_visible()

    search_box = page.get_by_label("Search catalog")
    search_box.fill("Mouse")
    search_box.press("Enter")
    expect(page.get_by_text("Mouse", exact=True).first).to_be_visible(timeout=10_000)

    # Clear search and verify empty state resets cleanly
    search_box.fill("zzzz-no-such-product")
    search_box.press("Enter")
    expect(page.get_by_text("No matching products found")).to_be_visible(timeout=10_000)
    page.get_by_role("button", name="Reset filters").click()
    expect(page.get_by_text("Featured products")).to_be_visible(timeout=10_000)


@pytest.mark.e2e
def test_guest_add_to_cart_prompts_login_and_preserves_cart(
    page: Page, streamlit_server: str, temp_customer
) -> None:
    customer, password, _email = temp_customer

    page.goto(streamlit_server, wait_until="domcontentloaded")
    expect(page.get_by_text("Smart shopping. Better living.")).to_be_visible(
        timeout=20_000
    )

    page.get_by_role("button", name="Add to cart").first.click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible(timeout=10_000)
    expect(dialog.get_by_text("Account access")).to_be_visible()

    dialog.get_by_label("Mobile number, username, or Customer ID").fill(
        customer["username"]
    )
    dialog.get_by_label("Password", exact=True).fill(password)
    dialog.get_by_role("button", name="Sign in", exact=True).click()

    expect(page.get_by_text(customer["customer_id"]).first).to_be_visible(timeout=15_000)
    expect(page.get_by_role("button", name="Shopping cart (1)")).to_be_visible(
        timeout=10_000
    )

    page.get_by_role("button", name="Dashboard").click()
    page.get_by_role("button", name="My orders & tracking").click()
    page.get_by_role("button", name="Logout").click()
    expect(page.get_by_role("button", name="Sign in")).to_be_visible(timeout=10_000)


@pytest.mark.e2e
def test_super_admin_portal_navigation(page: Page, streamlit_server: str) -> None:
    admin_pw = os.getenv("ADMIN_PASSWORD", "admin123")

    page.goto(streamlit_server, wait_until="domcontentloaded")
    expect(page.get_by_text("Smart shopping. Better living.")).to_be_visible(
        timeout=20_000
    )

    page.get_by_role("button", name="Sign in").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible(timeout=10_000)

    dialog.get_by_role("tab", name="Super admin").click()
    dialog.get_by_label("Admin password").fill(admin_pw)
    dialog.get_by_role("button", name="Sign in as Super Admin").click()

    expect(page.get_by_text("Orders & status").first).to_be_visible(timeout=15_000)
    for section in ("Orders & status", "Support tickets", "Audit logs"):
        page.get_by_role("button", name=section).click()
        expect(page.get_by_role("button", name=section)).to_be_visible()


@pytest.mark.e2e
def test_support_chat_modal_with_mocked_groq(
    page: Page, streamlit_server: str, temp_customer
) -> None:
    customer, password, _email = temp_customer

    page.goto(streamlit_server, wait_until="domcontentloaded")
    expect(page.get_by_text("Smart shopping. Better living.")).to_be_visible(
        timeout=20_000
    )

    page.get_by_role("button", name="Support").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible(timeout=10_000)

    dialog.get_by_label("Mobile number, username, or Customer ID").fill(
        customer["username"]
    )
    dialog.get_by_label("Password", exact=True).fill(password)
    dialog.get_by_role("button", name="Sign in", exact=True).click()

    chat_dialog = page.get_by_role("dialog")
    expect(chat_dialog.get_by_text("ShopEase AI support")).to_be_visible(timeout=20_000)
    chat_dialog.get_by_placeholder(
        "Ask about orders, tracking, rescheduling, cancellations, or returns..."
    ).fill("Where is my order?")
    chat_dialog.get_by_role("button", name="Send").click()

    expect(chat_dialog.get_by_text("[Mocked Groq reply]").first).to_be_visible(
        timeout=25_000
    )
