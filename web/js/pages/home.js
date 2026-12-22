/* Home page — Hero, Categories, Trending Products, Promo Banner, AI Spotlight, Benefits & Testimonials. */

import { navigate } from "../router.js";
import { store } from "../store.js";
import { productCardHtml } from "../ui.js";
import { escapeHtml, formatINR, ICONS, productImage } from "../utils.js";

const CATEGORY_PREVIEW_SLUG = {
  Accessories: "keyboard",
  Audio: "headphones",
  Electronics: "laptop",
  "Mobile & Tablets": "smartphone",
  Office: "printer",
  Wearables: "smartwatch",
};

export function renderHome(root) {
  const products = store.products;
  const realCats = store.categories.filter((c) => c !== "All");
  const trending = products.slice(0, 4);
  const featured = products.slice(4, 8);

  root.innerHTML = `
    <div class="container fade-in">
      <!-- Hero Banner -->
      <section class="hero-banner">
        <div class="hero-content">
          <div class="hero-pill">
            <span class="dot-live"></span>
            Live Marketplace · AI-Assisted Support
          </div>
          <h1>Shop brighter.<br />Live smarter.</h1>
          <p>
            Discover curated electronics, audio, wearables, and workspace essentials —
            backed by real-time tracking, flexible delivery scheduling, and Human-in-the-Loop AI support.
          </p>
          <div class="hero-cta-row">
            <a href="#products" class="btn btn-light btn-lg btn-pill">
              Shop collection ${ICONS.arrowRight}
            </a>
            <a href="#support" class="btn btn-glass btn-lg btn-pill">
              Chat with AI
            </a>
          </div>
          <div class="hero-meta">
            ${
              store.catalogLoaded
                ? `Live catalog: ${products.length} products · ${formatINR(store.bounds.min)} – ${formatINR(store.bounds.max)}`
                : "Connecting to live catalog..."
            }
          </div>
        </div>
        <div class="hero-art">
          <img src="assets/hero_marketplace.jpg" alt="Vibrant ShopEase marketplace collection featuring shopping bags, headphones, and smartwatch" />
        </div>
      </section>

      <!-- Categories -->
      <section class="section">
        <div class="section-head">
          <div>
            <div class="section-eyebrow">Shop by category</div>
            <h2>Explore curated departments</h2>
          </div>
          <a href="#products" class="btn btn-ghost btn-sm">View all ${ICONS.arrowRight}</a>
        </div>
        <div class="category-grid">
          ${realCats
            .map((cat) => {
              const count = products.filter((p) => p.category === cat).length;
              const slug = CATEGORY_PREVIEW_SLUG[cat] || "default";
              return `
                <a href="#products" class="category-tile" data-pick-category="${escapeHtml(cat)}">
                  <div class="category-tile-img">
                    <img src="${productImage(slug)}" alt="${escapeHtml(cat)}" loading="lazy" />
                  </div>
                  <strong>${escapeHtml(cat)}</strong>
                  <span>${count} item${count === 1 ? "" : "s"}</span>
                </a>
              `;
            })
            .join("")}
        </div>
      </section>

      <!-- Trending Products -->
      <section class="section" style="padding-top:0.5rem;">
        <div class="section-head">
          <div>
            <div class="section-eyebrow">Popular right now</div>
            <h2>Trending picks</h2>
          </div>
          <a href="#products" class="btn btn-outline btn-sm btn-pill">Browse all</a>
        </div>
        <div class="product-grid">
          ${trending.map(productCardHtml).join("")}
        </div>
      </section>

      <!-- Promotional Banner -->
      <section class="section" style="padding-top:0.5rem;">
        <div class="promo-banner">
          <div class="promo-copy">
            <span class="badge" style="background:rgba(255,255,255,0.2);color:#fff;">Seasonal Showcase</span>
            <h2>Upgrade your desk, sound &amp; everyday tech.</h2>
            <p>
              Real-time stock reservations, atomic MySQL checkout, and instant order
              tracking on every purchase.
            </p>
            <a href="#products" class="btn btn-light btn-lg btn-pill">Explore marketplace ${ICONS.arrowRight}</a>
          </div>
          <div class="promo-media">
            <img src="assets/promo_sale.jpg" alt="Seasonal sale banner with colorful gift boxes and tech gadgets" loading="lazy" />
          </div>
        </div>
      </section>

      <!-- Featured Collection -->
      ${
        featured.length
          ? `<section class="section" style="padding-top:0.5rem;">
              <div class="section-head">
                <div>
                  <div class="section-eyebrow">Hand-picked</div>
                  <h2>Featured collection</h2>
                </div>
                <a href="#products" class="btn btn-ghost btn-sm">See more ${ICONS.arrowRight}</a>
              </div>
              <div class="product-grid">
                ${featured.map(productCardHtml).join("")}
              </div>
            </section>`
          : ""
      }

      <!-- AI Support Spotlight -->
      <section class="section" style="padding-top:0.5rem;">
        <div class="ai-spotlight">
          <img src="assets/ai_avatar.jpg" alt="ShopEase friendly AI support assistant" />
          <div>
            <span class="badge badge-purple" style="margin-bottom:0.4rem;">LangGraph · MCP · Human-in-the-Loop</span>
            <h3>Need help with an order? Meet your AI assistant.</h3>
            <p>
              Track live shipments, check return policies, reschedule deliveries, or request
              cancellations and refunds — with human supervisor approval protecting sensitive actions.
            </p>
          </div>
          <a href="#support" class="btn btn-primary btn-lg btn-pill">Start chatting</a>
        </div>
      </section>

      <!-- Customer Benefits -->
      <section class="section" style="padding-top:0.5rem;">
        <div class="benefits-grid">
          <div class="benefit-card">
            <div class="benefit-icon">${ICONS.truck}</div>
            <h3>Live 4-step tracking</h3>
            <p>Automated dispatch and Out-for-Delivery updates with doorstep confirmation.</p>
          </div>
          <div class="benefit-card">
            <div class="benefit-icon coral">${ICONS.refresh}</div>
            <h3>Easy returns</h3>
            <p>7-day eligible return windows with transparent, idempotent refund tracking.</p>
          </div>
          <div class="benefit-card">
            <div class="benefit-icon blue">${ICONS.shield}</div>
            <h3>Protected actions</h3>
            <p>Customer-scoped access control and HITL approval gates for sensitive changes.</p>
          </div>
          <div class="benefit-card">
            <div class="benefit-icon green">${ICONS.sparkle}</div>
            <h3>Instant AI help</h3>
            <p>Groq-powered support agent connected to real order and policy MCP tools.</p>
          </div>
        </div>
      </section>

      <!-- Testimonials -->
      <section class="section" style="padding-top:0.5rem;">
        <div class="section-head">
          <div>
            <div class="section-eyebrow">Community love</div>
            <h2>Why shoppers love ShopEase</h2>
          </div>
        </div>
        <div class="testimonials-grid">
          <div class="testimonial-card">
            <div class="testimonial-stars">★★★★★</div>
            <blockquote>"Rescheduling my monitor delivery took literally two clicks from the tracking page. The whole site feels snappy and effortless."</blockquote>
            <div class="testimonial-author">Ananya R. · Hyderabad</div>
          </div>
          <div class="testimonial-card">
            <div class="testimonial-stars">★★★★★</div>
            <blockquote>"The AI assistant actually pulled my real order ID and paused for confirmation before cancelling. Super trustworthy experience."</blockquote>
            <div class="testimonial-author">Karthik M. · Bengaluru</div>
          </div>
          <div class="testimonial-card">
            <div class="testimonial-stars">★★★★★</div>
            <blockquote>"Clean catalog, instant search, accurate live stock counts, and zero clutter. Easily one of the nicest tech storefronts I've used."</blockquote>
            <div class="testimonial-author">Priya S. · Pune</div>
          </div>
        </div>
      </section>
    </div>
  `;

  root.querySelectorAll("[data-pick-category]").forEach((tile) => {
    tile.addEventListener("click", (e) => {
      e.preventDefault();
      store.selectedCategoryFilter = tile.dataset.pickCategory;
      navigate("products");
    });
  });
}
