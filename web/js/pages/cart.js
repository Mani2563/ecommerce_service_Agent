/* Dedicated Shopping Cart page — qty management, remove item, summary & atomic MySQL checkout. */

import { api } from "../api.js";
import { navigate } from "../router.js";
import { store } from "../store.js";
import { escapeHtml, formatINR, ICONS, productImage, toast } from "../utils.js";

export function renderCart(root, onCatalogChanged) {
  if (!store.cart.length) {
    root.innerHTML = `
      <div class="container fade-in" style="padding:3rem 0;">
        <div class="empty-state">
          <img src="assets/empty_cart.png" alt="Empty shopping cart illustration" />
          <h3>Your shopping cart is empty</h3>
          <p class="muted">Explore our curated tech marketplace and add your favorite items to get started.</p>
          <a href="#products" class="btn btn-primary btn-lg btn-pill">Browse products ${ICONS.arrowRight}</a>
        </div>
      </div>
    `;
    return;
  }

  const total = store.cartTotal();
  const defaultAddr = store.customer?.default_address || "";

  root.innerHTML = `
    <div class="container fade-in">
      <div class="page-banner">
        <div>
          <div class="section-eyebrow">Checkout</div>
          <h1>Your shopping cart</h1>
          <p class="muted">${store.cartCount()} item(s) ready for atomic MySQL reservation.</p>
        </div>
        <a href="#products" class="btn btn-outline btn-pill">Continue shopping</a>
      </div>

      <div class="cart-layout">
        <div class="card">
          ${store.cart
            .map(
              (item) => `
              <div class="cart-row">
                <img class="cart-row-img" src="${productImage(item.slug)}" alt="${escapeHtml(item.name)}" />
                <div>
                  <a href="#product/${escapeHtml(item.product_id)}" class="product-title">${escapeHtml(item.name)}</a>
                  <div class="muted" style="font-size:0.82rem;">${escapeHtml(item.category || "")} · ${formatINR(item.price)} each</div>
                </div>
                <div class="qty-stepper">
                  <button type="button" data-cart-dec="${escapeHtml(item.product_id)}" aria-label="Decrease quantity">−</button>
                  <input type="text" value="${item.quantity}" readonly aria-label="Quantity" />
                  <button type="button" data-cart-inc="${escapeHtml(item.product_id)}" aria-label="Increase quantity">+</button>
                </div>
                <div style="display:flex;align-items:center;gap:0.7rem;justify-content:flex-end;">
                  <strong>${formatINR(item.price * item.quantity)}</strong>
                  <button type="button" class="btn btn-ghost btn-sm" data-cart-rm="${escapeHtml(item.product_id)}" aria-label="Remove ${escapeHtml(item.name)}">
                    ${ICONS.trash}
                  </button>
                </div>
              </div>
            `
            )
            .join("")}
        </div>

        <aside class="card summary-card">
          <h3 style="margin:0 0 1rem;">Order summary</h3>
          <div class="summary-line"><span>Subtotal (${store.cartCount()} items)</span><strong>${formatINR(total)}</strong></div>
          <div class="summary-line"><span>Delivery tracking</span><strong style="color:var(--green);">Free</strong></div>
          <div class="summary-total"><span>Total</span><span>${formatINR(total)}</span></div>

          <div class="field" style="margin-top:1.1rem;">
            <label for="checkout-address-input">Delivery address</label>
            <textarea id="checkout-address-input" rows="3" placeholder="Flat 402, Madhapur, Hyderabad 500081">${escapeHtml(defaultAddr)}</textarea>
          </div>

          <div id="checkout-alert" class="alert alert-error hidden"></div>

          <button id="btn-place-order" class="btn btn-primary btn-lg btn-block btn-pill">
            ${store.isCustomer() ? "Place order securely" : "Sign in & checkout"}
          </button>
          <p class="muted" style="font-size:0.78rem;margin-top:0.75rem;text-align:center;">
            Exact totals and stock levels are verified atomically on the server.
          </p>
        </aside>
      </div>
    </div>
  `;

  root.querySelectorAll("[data-cart-dec]").forEach((b) =>
    b.addEventListener("click", () => {
      store.updateCartQty(b.dataset.cartDec, -1);
      renderCart(root, onCatalogChanged);
    })
  );
  root.querySelectorAll("[data-cart-inc]").forEach((b) =>
    b.addEventListener("click", () => {
      store.updateCartQty(b.dataset.cartInc, 1);
      renderCart(root, onCatalogChanged);
    })
  );
  root.querySelectorAll("[data-cart-rm]").forEach((b) =>
    b.addEventListener("click", () => {
      store.removeFromCart(b.dataset.cartRm);
      renderCart(root, onCatalogChanged);
    })
  );

  document.getElementById("btn-place-order")?.addEventListener("click", async () => {
    if (!store.isCustomer()) {
      store.authNotice = "Sign in or create an account to complete checkout.";
      store.postLoginRoute = "cart";
      navigate("login");
      return;
    }

    const alertEl = document.getElementById("checkout-alert");
    alertEl.classList.add("hidden");
    const address = document.getElementById("checkout-address-input").value.trim();
    const btn = document.getElementById("btn-place-order");
    btn.disabled = true;
    btn.textContent = "Processing order...";

    try {
      const res = await api.checkout({
        items: store.cart.map((i) => ({ product_id: i.product_id, quantity: i.quantity })),
        shipping_address: address,
        payment_amount: total,
      });
      store.clearCart();
      toast(`Order confirmed: ${res.order_ids.join(", ")}`, "success");
      await onCatalogChanged();
      navigate("orders");
    } catch (err) {
      alertEl.textContent = err.message;
      alertEl.classList.remove("hidden");
    } finally {
      btn.disabled = false;
      btn.textContent = "Place order securely";
    }
  });
}
