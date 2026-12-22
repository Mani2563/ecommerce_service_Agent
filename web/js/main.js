/* ShopEase Marketplace — SPA bootstrap, routing, catalog sync, and global actions. */

import { api } from "./api.js";
import { renderAdmin } from "./pages/admin.js";
import { renderAuth } from "./pages/auth.js";
import { renderCart } from "./pages/cart.js";
import { renderHome } from "./pages/home.js";
import { renderOrders } from "./pages/orders.js";
import { renderProductDetail } from "./pages/product-detail.js";
import { renderProducts } from "./pages/products.js";
import { renderSupport } from "./pages/support.js";
import { navigate, parseRoute } from "./router.js";
import { store } from "./store.js";
import { renderFloatingAI, renderFooter, renderNavbar } from "./ui.js";
import { ICONS } from "./utils.js";

async function loadCatalog() {
  try {
    const [meta, products] = await Promise.all([api.getCatalogMeta(), api.getProducts()]);
    store.categories = meta.categories || ["All"];
    store.bounds = { min: meta.min_price, max: meta.max_price };
    store.products = products || [];
    store.catalogLoaded = true;
  } catch (err) {
    console.error("Failed to load catalog:", err);
  }
}

function handleAddToCart(product, quantity = 1) {
  if (!store.isCustomer()) {
    store.pendingCartAddition = { product, quantity };
    store.authNotice = `Sign in or create an account to add ${product.name} to your cart.`;
    store.postLoginRoute = "products";
    navigate("login");
    return;
  }
  store.addToCartDirect(product, quantity);
}

function parseHashQuery() {
  const hash = window.location.hash || "";
  const idx = hash.indexOf("?");
  return idx >= 0 ? new URLSearchParams(hash.slice(idx + 1)) : new URLSearchParams();
}

function renderCurrentRoute() {
  const root = document.getElementById("app-root");
  const { name, param } = parseRoute();
  const baseName = name.split("?")[0];
  const query = parseHashQuery();

  renderNavbar(baseName);
  renderFooter();
  renderFloatingAI(baseName);
  window.scrollTo({ top: 0, behavior: "instant" });

  switch (baseName) {
    case "home":
      renderHome(root);
      break;
    case "products":
      renderProducts(root);
      break;
    case "product":
      renderProductDetail(root, param, handleAddToCart);
      break;
    case "cart":
      renderCart(root, loadCatalog);
      break;
    case "orders":
      renderOrders(root);
      break;
    case "support":
      renderSupport(root);
      break;
    case "login":
      renderAuth(root, query.get("tab") || "login");
      break;
    case "signup":
      renderAuth(root, "signup");
      break;
    case "admin":
      renderAdmin(root);
      break;
    default:
      renderHome(root);
  }
}

function wireGlobalDelegation() {
  document.addEventListener("click", (e) => {
    const addBtn = e.target.closest("[data-add-to-cart]");
    if (addBtn) {
      const pid = addBtn.dataset.addToCart;
      const product = store.products.find((p) => p.product_id === pid);
      if (product) handleAddToCart(product, 1);
      return;
    }

    const wishBtn = e.target.closest("[data-toggle-wishlist]");
    if (wishBtn) {
      e.preventDefault();
      e.stopPropagation();
      const pid = wishBtn.dataset.toggleWishlist;
      const active = store.toggleWishlist(pid);
      wishBtn.classList.toggle("active", active);
      if (wishBtn.classList.contains("wishlist-btn")) {
        wishBtn.innerHTML = active ? ICONS.heartFilled : ICONS.heart;
      }
      const wCount = document.getElementById("wishlist-count");
      if (wCount) wCount.textContent = String(store.wishlist.length);
      return;
    }

    const detailMedia = e.target.closest("[data-open-detail]");
    if (detailMedia && !e.target.closest("[data-toggle-wishlist]")) {
      navigate(`product/${detailMedia.dataset.openDetail}`);
    }
  });
}

function captureEmailDeepLink() {
  const params = new URLSearchParams(window.location.search);
  const oid = params.get("order_id");
  const action = params.get("action");
  if (!oid || !["confirm", "reschedule"].includes(action)) return false;
  store.pendingDeliveryAction = { order_id: oid.trim().toUpperCase(), action };
  window.history.replaceState({}, document.title, window.location.pathname);
  navigate(store.isCustomer() ? "orders" : "login");
  return true;
}

async function boot() {
  store.subscribe(() => {
    const badge = document.getElementById("nav-cart-count");
    if (badge) badge.textContent = String(store.cartCount());
  });

  wireGlobalDelegation();
  window.addEventListener("hashchange", renderCurrentRoute);

  renderCurrentRoute();
  await loadCatalog();
  if (captureEmailDeepLink()) return;
  const activeRoute = parseRoute().name.split("?")[0];
  if (["home", "products", "product"].includes(activeRoute)) {
    renderCurrentRoute();
  }
}

boot();
