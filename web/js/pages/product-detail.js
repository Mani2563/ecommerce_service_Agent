/* Dedicated Product Details page — gallery, specs, stock, qty stepper, cart & related products. */

import { store } from "../store.js";
import { productCardHtml } from "../ui.js";
import { escapeHtml, formatINR, ICONS, productImage, stockLabel } from "../utils.js";

export function renderProductDetail(root, productId, onAddToCart) {
  const product = store.products.find((p) => p.product_id === productId);
  if (!product) {
    root.innerHTML = `
      <div class="container fade-in" style="padding:3rem 0;">
        <div class="empty-state">
          <h3>Product not found</h3>
          <p class="muted">We couldn't find product ID <strong>${escapeHtml(productId)}</strong> in the catalog.</p>
          <a href="#products" class="btn btn-primary btn-pill">Back to products</a>
        </div>
      </div>
    `;
    return;
  }

  const stock = stockLabel(product.stock_quantity);
  const maxQty = Math.max(1, Number(product.stock_quantity || 0));
  const out = Number(product.stock_quantity || 0) <= 0;
  const wished = store.isWishlisted(product.product_id);
  const returnDays = String(product.category).toLowerCase() === "apparel" ? 14 : 7;
  const related = store.products
    .filter((p) => p.product_id !== product.product_id)
    .sort((a, b) => (a.category === product.category ? -1 : 1))
    .slice(0, 4);

  root.innerHTML = `
    <div class="container fade-in">
      <nav class="breadcrumb" aria-label="Breadcrumb">
        <a href="#home">Home</a> <span>/</span>
        <a href="#products">Products</a> <span>/</span>
        <span>${escapeHtml(product.name)}</span>
      </nav>

      <div class="detail-grid">
        <div>
          <div class="detail-gallery-main">
            <img id="detail-main-img" src="${productImage(product.slug)}" alt="${escapeHtml(product.name)}" />
          </div>
          <div class="detail-thumbs">
            <button class="detail-thumb active" type="button" data-img="${productImage(product.slug)}" aria-label="Main view">
              <img src="${productImage(product.slug)}" alt="${escapeHtml(product.name)} preview" />
            </button>
          </div>
        </div>

        <div class="detail-info">
          <span class="badge badge-purple">${escapeHtml(product.category)}</span>
          <h1>${escapeHtml(product.name)}</h1>
          <div class="detail-price">${formatINR(product.price)}</div>
          <p class="stock-label ${stock.cls}" style="font-size:0.9rem;margin:0 0 1rem;">● ${stock.text}</p>
          <p style="color:var(--text-secondary);margin:0 0 1.25rem;font-size:0.98rem;">
            ${escapeHtml(product.description)}
          </p>

          <div class="detail-buy-row">
            <div class="qty-stepper">
              <button type="button" id="qty-minus" aria-label="Decrease quantity" ${out ? "disabled" : ""}>−</button>
              <input type="number" id="detail-qty-input" value="1" min="1" max="${maxQty}" aria-label="Quantity" ${out ? "disabled" : ""} />
              <button type="button" id="qty-plus" aria-label="Increase quantity" ${out ? "disabled" : ""}>+</button>
            </div>
            <button type="button" id="detail-add-btn" class="btn btn-primary btn-lg btn-pill" ${out ? "disabled" : ""}>
              ${ICONS.cart} ${out ? "Out of stock" : "Add to cart"}
            </button>
            <button type="button" class="btn btn-outline btn-pill" data-toggle-wishlist="${escapeHtml(product.product_id)}">
              ${wished ? ICONS.heartFilled : ICONS.heart} ${wished ? "Saved" : "Wishlist"}
            </button>
          </div>

          <div class="spec-list">
            <div class="spec-item"><span>Product ID</span><strong class="mono">${escapeHtml(product.product_id)}</strong></div>
            <div class="spec-item"><span>Category</span><strong>${escapeHtml(product.category)}</strong></div>
            <div class="spec-item"><span>Dispatch</span><strong>Within 24 hours</strong></div>
            <div class="spec-item"><span>Return window</span><strong>${returnDays} days post-delivery</strong></div>
          </div>

          <div class="alert alert-info" style="margin-top:1.25rem;">
            Questions about compatibility or returns? <a href="#support" style="font-weight:800;color:var(--purple-deep);">Ask our AI Support assistant →</a>
          </div>
        </div>
      </div>

      <section class="section">
        <div class="section-head">
          <div>
            <div class="section-eyebrow">You may also like</div>
            <h2>Related products</h2>
          </div>
        </div>
        <div class="product-grid">
          ${related.map(productCardHtml).join("")}
        </div>
      </section>
    </div>
  `;

  const qtyInput = document.getElementById("detail-qty-input");
  document.getElementById("qty-minus")?.addEventListener("click", () => {
    qtyInput.value = String(Math.max(1, Number(qtyInput.value || 1) - 1));
  });
  document.getElementById("qty-plus")?.addEventListener("click", () => {
    qtyInput.value = String(Math.min(maxQty, Number(qtyInput.value || 1) + 1));
  });
  document.getElementById("detail-add-btn")?.addEventListener("click", () => {
    const qty = Math.max(1, Number(qtyInput.value || 1));
    onAddToCart(product, qty);
  });
}
