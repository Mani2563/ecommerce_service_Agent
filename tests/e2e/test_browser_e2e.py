import os

import pytest
from playwright.sync_api import Page, expect


@pytest.mark.e2e
def test_home_products_filters_and_detail_page(page: Page, app_servers: str) -> None:
    page.goto(app_servers, wait_until="domcontentloaded")
    expect(page.get_by_text("Shop brighter.")).to_be_visible(timeout=20_000)
    expect(page.locator(".category-tile").first).to_be_visible(timeout=15_000)
    expect(page.locator(".product-card").first).to_be_visible(timeout=15_000)

    # Navigate to Products page and filter
    page.locator('#primary-nav a[href="#products"]').click()
    expect(page.get_by_text("Discover our")).to_be_visible(timeout=10_000)

    search_box = page.locator("#products-search")
    search_box.fill("Mouse")
    expect(page.locator(".product-card .product-title", has_text="Mouse")).to_be_visible(
        timeout=10_000
    )

    # Empty state & reset
    search_box.fill("zzzz-no-such-product")
    expect(page.get_by_text("No matching products found")).to_be_visible(timeout=10_000)
    page.locator("#empty-reset-btn").click()
    expect(page.locator(".product-card").first).to_be_visible(timeout=10_000)

    # Toggle wishlist & navigate to Product Detail page
    page.locator(".product-card .wishlist-btn").first.click()
    expect(page.locator("#wishlist-count")).to_have_text("1", timeout=5_000)
    page.locator(".product-card .product-title").first.click()
    expect(page.locator(".detail-grid")).to_be_visible(timeout=10_000)
    expect(page.locator("#detail-add-btn")).to_be_visible()


@pytest.mark.e2e
def test_guest_add_to_cart_prompts_login_and_preserves_cart(
    page: Page, app_servers: str, temp_customer
) -> None:
    customer, password, _email = temp_customer

    page.goto(f"{app_servers}/#products", wait_until="domcontentloaded")
    expect(page.locator(".product-card").first).to_be_visible(timeout=20_000)

    page.locator(".product-card [data-add-to-cart]").first.click()
    expect(page.locator("#auth-login-form")).to_be_visible(timeout=10_000)

    page.locator("#login-id").fill(customer["username"])
    page.locator("#login-pw").fill(password)
    page.locator('#auth-login-form button[type="submit"]').click()

    expect(page.locator("#nav-user-pill")).to_contain_text(customer["name"], timeout=15_000)
    expect(page.locator("#nav-cart-count")).to_have_text("1", timeout=10_000)

    page.locator("#nav-cart-btn").click()
    expect(page.locator(".cart-row")).to_have_count(1, timeout=10_000)

    page.locator('#primary-nav a[href="#orders"]').click()
    expect(page.get_by_text("My orders & deliveries")).to_be_visible(timeout=10_000)

    page.locator("#nav-logout-btn").click()
    expect(page.locator("#nav-login-btn")).to_be_visible(timeout=10_000)


@pytest.mark.e2e
def test_super_admin_dashboard_navigation(page: Page, app_servers: str) -> None:
    admin_pw = os.getenv("ADMIN_PASSWORD", "admin123")

    page.goto(f"{app_servers}/#login?tab=admin", wait_until="domcontentloaded")
    expect(page.locator("#auth-admin-form")).to_be_visible(timeout=20_000)

    page.locator("#admin-pw").fill(admin_pw)
    page.locator('#auth-admin-form button[type="submit"]').click()

    expect(page.locator(".admin-layout")).to_be_visible(timeout=15_000)
    for sec in ("orders", "products", "customers", "tickets", "audits"):
        page.locator(f'.admin-side-btn[data-sec="{sec}"]').click()
        expect(page.locator(f"#admin-sec-{sec}")).to_be_visible(timeout=10_000)

    page.locator("#nav-logout-btn").click()
    expect(page.locator("#nav-login-btn")).to_be_visible(timeout=10_000)


@pytest.mark.e2e
def test_support_page_with_mocked_groq(
    page: Page, app_servers: str, temp_customer
) -> None:
    customer, password, _email = temp_customer

    page.goto(f"{app_servers}/#support", wait_until="domcontentloaded")
    expect(page.locator("#auth-login-form")).to_be_visible(timeout=20_000)

    page.locator("#login-id").fill(customer["username"])
    page.locator("#login-pw").fill(password)
    page.locator('#auth-login-form button[type="submit"]').click()

    expect(page.locator("#chat-panel")).to_be_visible(timeout=15_000)
    page.locator("#support-input").fill("Where is my order?")
    page.locator("#support-send-btn").click()

    expect(page.locator("#chat-stream").get_by_text("[Mocked Groq reply]").first).to_be_visible(
        timeout=25_000
    )
