/* Products page — Full catalog with search, category filter, price slider, stock, sort & wishlist. */

import { api } from "../api.js";
import { store } from "../store.js";
import { productCardHtml, renderSkeletonGrid } from "../ui.js";
import { escapeHtml, formatINR, ICONS } from "../utils.js";

const localFilters = {
  search: "",
  maxPrice: 55000,
  inStockOnly: false,
  wishlistOnly: false,
  sort: "featured",
};

function sortProducts(list, mode) {
  const copy = [...list];
  if (mode === "price-asc") copy.sort((a, b) => Number(a.price) - Number(b.price));
  else if (mode === "price-desc") copy.sort((a, b) => Number(b.price) - Number(a.price));
  else if (mode === "name-asc") copy.sort((a, b) => a.name.localeCompare(b.name));
  else if (mode === "stock-desc") copy.sort((a, b) => Number(b.stock_quantity) - Number(a.stock_quantity));
  return copy;
}

export function renderProducts(root) {
  localFilters.maxPrice = store.bounds.max;
  const activeCat = store.selectedCategoryFilter || "All";

  root.innerHTML = `
    <div class="container fade-in">
      <div class="page-banner">
        <div>
          <div class="section-eyebrow">Full Catalog</div>
          <h1>Discover our <span class="gradient-text">tech marketplace</span></h1>
          <p class="muted" id="products-summary">Showing live inventory from MySQL.</p>
        </div>
        <button class="btn btn-outline btn-pill" id="btn-wishlist-filter">
          ${ICONS.heart} Wishlist (<span id="wishlist-count">${store.wishlist.length}</span>)
        </button>
      </div>

      <div style="margin-top:1.15rem;" class="chip-row" id="products-cat-chips">
        ${store.categories
          .map(
            (cat) =>
              `<button class="chip ${activeCat === cat ? "active" : ""}" data-cat="${escapeHtml(cat)}">${escapeHtml(cat)}</button>`
          )
          .join("")}
      </div>

      <div class="filter-toolbar">
        <div class="search-box">
          ${ICONS.search}
          <input id="products-search" type="search" placeholder="Search laptop, mouse, headphones, printer..." aria-label="Search catalog" value="${escapeHtml(localFilters.search)}" />
        </div>

        <div class="range-box">
          <label for="products-price-slider">
            <span>Max price</span>
            <strong id="products-price-label">${formatINR(localFilters.maxPrice)}</strong>
          </label>
          <input id="products-price-slider" type="range" min="${store.bounds.min}" max="${store.bounds.max}" value="${localFilters.maxPrice}" />
        </div>

        <select id="products-sort" class="sort-select" aria-label="Sort products">
          <option value="featured">Sort: Featured</option>
          <option value="price-asc">Price: Low to High</option>
          <option value="price-desc">Price: High to Low</option>
          <option value="name-asc">Name: A to Z</option>
          <option value="stock-desc">Availability: High stock</option>
        </select>

        <label class="check-pill">
          <input id="products-instock" type="checkbox" ${localFilters.inStockOnly ? "checked" : ""} />
          <span>In stock</span>
        </label>

        <button id="products-reset-btn" class="btn btn-ghost btn-sm">Reset</button>
      </div>

      <div id="products-grid-host">${renderSkeletonGrid(8)}</div>
    </div>
  `;

  const host = document.getElementById("products-grid-host");
  const summary = document.getElementById("products-summary");

  async function refresh() {
    try {
      const cat = store.selectedCategoryFilter || "All";
      const rows = await api.getProducts({
        search: localFilters.search.trim(),
        category: cat !== "All" ? cat : "",
        min_price: store.bounds.min,
        max_price: localFilters.maxPrice,
        in_stock_only: localFilters.inStockOnly,
      });

      const filtered = localFilters.wishlistOnly
        ? rows.filter((p) => store.isWishlisted(p.product_id))
        : rows;
      const sorted = sortProducts(filtered, localFilters.sort);

      summary.textContent = `Showing ${sorted.length} product(s) · up to ${formatINR(localFilters.maxPrice)}`;
      const wCount = document.getElementById("wishlist-count");
      if (wCount) wCount.textContent = String(store.wishlist.length);

      if (!sorted.length) {
        host.innerHTML = `
          <div class="empty-state">
            <img src="assets/empty_cart.png" alt="No matching products illustration" />
            <h3>No matching products found</h3>
            <p class="muted">Try clearing your search term, wishlist filter, or widening the price range.</p>
            <button class="btn btn-primary btn-pill" id="empty-reset-btn">Reset filters</button>
          </div>
        `;
        document.getElementById("empty-reset-btn")?.addEventListener("click", resetAll);
        return;
      }

      host.innerHTML = `<div class="product-grid">${sorted.map(productCardHtml).join("")}</div>`;
    } catch (err) {
      host.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
    }
  }

  function resetAll() {
    store.selectedCategoryFilter = "All";
    localFilters.search = "";
    localFilters.maxPrice = store.bounds.max;
    localFilters.inStockOnly = false;
    localFilters.wishlistOnly = false;
    localFilters.sort = "featured";

    document.getElementById("products-search").value = "";
    document.getElementById("products-price-slider").value = String(store.bounds.max);
    document.getElementById("products-price-label").textContent = formatINR(store.bounds.max);
    document.getElementById("products-instock").checked = false;
    document.getElementById("products-sort").value = "featured";
    document.getElementById("btn-wishlist-filter").classList.remove("btn-primary");
    document.querySelectorAll("#products-cat-chips .chip").forEach((c) => {
      c.classList.toggle("active", c.dataset.cat === "All");
    });
    refresh();
  }

  document.querySelectorAll("#products-cat-chips .chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      store.selectedCategoryFilter = btn.dataset.cat;
      document.querySelectorAll("#products-cat-chips .chip").forEach((c) => {
        c.classList.toggle("active", c === btn);
      });
      refresh();
    });
  });

  let timer;
  document.getElementById("products-search")?.addEventListener("input", (e) => {
    window.clearTimeout(timer);
    timer = window.setTimeout(() => {
      localFilters.search = e.target.value;
      refresh();
    }, 180);
  });

  document.getElementById("products-price-slider")?.addEventListener("input", (e) => {
    localFilters.maxPrice = Number(e.target.value);
    document.getElementById("products-price-label").textContent = formatINR(localFilters.maxPrice);
  });
  document.getElementById("products-price-slider")?.addEventListener("change", refresh);

  document.getElementById("products-sort")?.addEventListener("change", (e) => {
    localFilters.sort = e.target.value;
    refresh();
  });

  document.getElementById("products-instock")?.addEventListener("change", (e) => {
    localFilters.inStockOnly = e.target.checked;
    refresh();
  });

  document.getElementById("btn-wishlist-filter")?.addEventListener("click", (e) => {
    localFilters.wishlistOnly = !localFilters.wishlistOnly;
    e.currentTarget.classList.toggle("btn-primary", localFilters.wishlistOnly);
    refresh();
  });

  document.getElementById("products-reset-btn")?.addEventListener("click", resetAll);

  refresh();
}
