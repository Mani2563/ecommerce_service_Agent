/* Shared layout chrome (Navbar, Footer, Floating AI CTA) & reusable Product Card. */

import { navigate } from "./router.js";
import { store } from "./store.js";
import { escapeHtml, formatINR, ICONS, productImage, stockLabel } from "./utils.js";

export function renderNavbar(activeRoute) {
  const host = document.getElementById("navbar-host");
  if (!host) return;

  const isCustomer = store.isCustomer();
  const isAdmin = store.isAdmin();
  const cartCount = store.cartCount();

  const links = isAdmin
    ? [
        { route: "admin", label: "Dashboard" },
        { route: "home", label: "Storefront" },
      ]
    : [
        { route: "home", label: "Home" },
        { route: "products", label: "Products" },
        ...(isCustomer ? [{ route: "orders", label: "Orders" }] : []),
        { route: "support", label: "AI Support" },
      ];

  const initial = isCustomer ? String(store.customer.name || "U")[0].toUpperCase() : "A";

  host.innerHTML = `
    <div class="promo-strip">
      Free express tracking &amp; instant AI-assisted delivery rescheduling on every order.
      <a href="#products">Explore catalog →</a>
    </div>
    <header class="navbar">
      <div class="container navbar-inner">
        <a href="#home" class="brand" aria-label="ShopEase Home">
          <span class="brand-mark" aria-hidden="true">${ICONS.bag}</span>
          <span class="brand-text">ShopEase</span>
        </a>

        <nav class="nav-links" id="primary-nav" aria-label="Primary navigation">
          ${links
            .map(
              (l) =>
                `<a href="#${l.route}" class="nav-link ${activeRoute === l.route ? "active" : ""}">${l.label}</a>`
            )
            .join("")}
        </nav>

        <div class="nav-actions">
          ${
            !isAdmin
              ? `<a href="#cart" class="nav-icon-btn" id="nav-cart-btn" aria-label="Shopping cart">
                  ${ICONS.cart}
                  <span class="hide-mobile">Cart</span>
                  <span class="count-pill" id="nav-cart-count">${cartCount}</span>
                </a>`
              : ""
          }
          ${
            isCustomer
              ? `<span class="user-pill" id="nav-user-pill">
                  <span class="user-avatar-dot">${escapeHtml(initial)}</span>
                  ${escapeHtml(store.customer.name)}
                </span>
                <button class="btn btn-outline btn-sm btn-pill" id="nav-logout-btn">Logout</button>`
              : isAdmin
              ? `<span class="user-pill" id="nav-user-pill">
                  <span class="user-avatar-dot">A</span>
                  Admin
                </span>
                <button class="btn btn-outline btn-sm btn-pill" id="nav-logout-btn">Logout</button>`
              : `<a href="#login" class="btn btn-primary btn-sm btn-pill" id="nav-login-btn">Sign in</a>`
          }
          <button class="mobile-menu-btn" id="mobile-menu-toggle" aria-label="Toggle menu">
            ${ICONS.menu}
          </button>
        </div>
      </div>
    </header>
  `;

  document.getElementById("mobile-menu-toggle")?.addEventListener("click", () => {
    document.getElementById("primary-nav")?.classList.toggle("open");
  });

  document.getElementById("nav-logout-btn")?.addEventListener("click", () => {
    store.clearSession();
    navigate("home");
  });
}

export function renderFooter() {
  const host = document.getElementById("footer-host");
  if (!host) return;
  host.innerHTML = `
    <footer class="site-footer">
      <div class="container">
        <div class="footer-grid">
          <div>
            <a href="#home" class="brand" style="margin-bottom:0.85rem;">
              <span class="brand-mark" aria-hidden="true">${ICONS.bag}</span>
              <span class="brand-text" style="color:#fff;">ShopEase</span>
            </a>
            <p style="font-size:0.88rem;max-width:300px;margin:0;color:rgba(255,255,255,0.64);">
              Modern tech &amp; lifestyle marketplace powered by live MySQL order tracking,
              FastMCP tool servers, and Human-in-the-Loop AI support.
            </p>
          </div>
          <div>
            <h4>Shop</h4>
            <ul>
              <li><a href="#home">Home</a></li>
              <li><a href="#products">All products</a></li>
              <li><a href="#cart">Shopping cart</a></li>
              <li><a href="#orders">Track orders</a></li>
            </ul>
          </div>
          <div>
            <h4>Support</h4>
            <ul>
              <li><a href="#support">AI Support assistant</a></li>
              <li><a href="#support">Returns &amp; refunds</a></li>
              <li><a href="#orders">Reschedule delivery</a></li>
            </ul>
          </div>
          <div>
            <h4>Account</h4>
            <ul>
              <li><a href="#login">Customer login</a></li>
              <li><a href="#signup">Create account</a></li>
              <li><a href="#login?tab=admin">Admin console</a></li>
            </ul>
          </div>
        </div>
        <div class="footer-bottom">
          <span>© 2026 ShopEase Marketplace. All rights reserved.</span>
          <span>LangGraph · FastMCP · Groq · MySQL · FastAPI</span>
        </div>
      </div>
    </footer>
  `;
}

export function renderFloatingAI(activeRoute) {
  const host = document.getElementById("fab-host");
  if (!host) return;
  if (activeRoute === "support" || activeRoute === "admin") {
    host.innerHTML = "";
    return;
  }
  host.innerHTML = `
    <a href="#support" class="fab-ai" id="fab-support" aria-label="Open AI support assistant">
      <img src="assets/ai_avatar.jpg" alt="ShopEase AI assistant" />
      <span>Ask AI</span>
    </a>
  `;
}

export function productCardHtml(p) {
  const stock = stockLabel(p.stock_quantity);
  const wished = store.isWishlisted(p.product_id);
  const out = Number(p.stock_quantity || 0) <= 0;
  return `
    <article class="product-card" data-product-id="${escapeHtml(p.product_id)}">
      <div class="product-media" data-open-detail="${escapeHtml(p.product_id)}">
        <span class="badge badge-purple">${escapeHtml(p.category)}</span>
        <button class="wishlist-btn ${wished ? "active" : ""}"
                data-toggle-wishlist="${escapeHtml(p.product_id)}"
                aria-label="${wished ? "Remove from wishlist" : "Add to wishlist"}">
          ${wished ? ICONS.heartFilled : ICONS.heart}
        </button>
        <img src="${productImage(p.slug)}" alt="${escapeHtml(p.name)}" loading="lazy" />
      </div>
      <div class="product-info">
        <a href="#product/${escapeHtml(p.product_id)}" class="product-title">${escapeHtml(p.name)}</a>
        <p class="product-desc">${escapeHtml(p.description)}</p>
        <div class="product-price-row">
          <span class="price">${formatINR(p.price)}</span>
          <span class="stock-label ${stock.cls}">${stock.text}</span>
        </div>
        <div class="product-footer">
          <button class="btn btn-primary btn-sm" data-add-to-cart="${escapeHtml(p.product_id)}" ${out ? "disabled" : ""}>
            ${out ? "Out of stock" : "Add to cart"}
          </button>
          <a href="#product/${escapeHtml(p.product_id)}" class="btn btn-outline btn-sm" aria-label="View details for ${escapeHtml(p.name)}">
            Details
          </a>
        </div>
      </div>
    </article>
  `;
}

export function renderSkeletonGrid(count = 4) {
  return `<div class="product-grid">${Array.from({ length: count })
    .map(() => `<div class="skeleton"></div>`)
    .join("")}</div>`;
}
