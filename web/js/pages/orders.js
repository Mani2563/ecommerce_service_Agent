/* Dedicated Orders page — KPIs, order history, 4-step live tracker, confirm & reschedule. */

import { api } from "../api.js";
import { navigate } from "../router.js";
import { store } from "../store.js";
import { escapeHtml, formatDate, formatINR, statusBadgeClass, toast } from "../utils.js";

function renderStepper(status) {
  const steps = ["PLACED", "SHIPPED", "OUT_FOR_DELIVERY", "DELIVERED"];
  const labels = ["Placed", "Shipped", "Out for delivery", "Delivered"];
  const mapped =
    status === "PACKED" ? "PLACED" : status === "RESCHEDULED" ? "OUT_FOR_DELIVERY" : status;
  const idx = steps.indexOf(mapped);

  return `
    <div class="stepper">
      ${steps
        .map((s, i) => {
          const cls = idx > i || status === "DELIVERED" ? "done" : idx === i ? "current" : "";
          return `<div class="step ${cls}"><div class="step-dot">${cls === "done" ? "✓" : i + 1}</div>${labels[i]}</div>`;
        })
        .join("")}
    </div>
  `;
}

export async function renderOrders(root) {
  if (!store.isCustomer()) {
    store.authNotice = "Sign in to view your orders and live shipment tracking.";
    store.postLoginRoute = "orders";
    navigate("login");
    return;
  }

  root.innerHTML = `
    <div class="container fade-in">
      <div class="page-banner">
        <div>
          <div class="section-eyebrow">Live Tracking</div>
          <h1>My orders &amp; deliveries</h1>
          <p class="muted">Track every package, confirm doorstep availability, or reschedule active shipments.</p>
        </div>
        <div style="display:flex;gap:0.6rem;">
          <button class="btn btn-outline btn-pill btn-sm" id="btn-orders-refresh">Refresh</button>
          <a href="#support" class="btn btn-primary btn-pill btn-sm">Ask AI about an order</a>
        </div>
      </div>

      <div id="orders-kpis" class="kpi-grid" style="margin-top:1.25rem;"></div>
      <div id="orders-host" class="orders-stack">
        <div class="skeleton" style="height:170px;"></div>
      </div>
    </div>
  `;

  let allOrders = [];
  let activeFilter = "all";

  function filterOrders(orders, filterKey) {
    if (filterKey === "active") {
      return orders.filter(
        (o) => !["DELIVERED", "CANCELLED", "RETURN_INITIATED"].includes(o.status)
      );
    }
    if (filterKey === "delivered") {
      return orders.filter((o) => o.status === "DELIVERED");
    }
    if (filterKey === "spent") {
      return orders.filter((o) => o.status !== "CANCELLED");
    }
    return orders;
  }

  function renderOrderCards(host) {
    const filtered = filterOrders(allOrders, activeFilter);

    document.querySelectorAll("[data-order-filter]").forEach((btn) => {
      const isSelected = btn.dataset.orderFilter === activeFilter;
      btn.classList.toggle("active", isSelected);
      btn.setAttribute("aria-pressed", String(isSelected));
    });

    if (!allOrders.length) {
      host.innerHTML = `
        <div class="empty-state">
          <img src="assets/empty_cart.png" alt="No orders yet" />
          <h3>No orders yet</h3>
          <p class="muted">Once you check out, you'll be able to track shipments and reschedule deliveries right here.</p>
          <a href="#products" class="btn btn-primary btn-pill">Start shopping</a>
        </div>
      `;
      return;
    }

    if (!filtered.length) {
      const labelMap = {
        active: "active shipments",
        delivered: "delivered orders",
        spent: "paid orders",
      };
      host.innerHTML = `
        <div class="empty-state">
          <h3>No ${labelMap[activeFilter] || "matching orders"} found</h3>
          <p class="muted">Click "Total orders" to view your complete order history.</p>
          <button type="button" class="btn btn-primary btn-pill" id="btn-show-all-orders">Show all orders</button>
        </div>
      `;
      document.getElementById("btn-show-all-orders")?.addEventListener("click", () => {
        activeFilter = "all";
        renderOrderCards(host);
      });
      return;
    }

    const tomorrow = new Date(Date.now() + 86400000).toISOString().split("T")[0];
    host.innerHTML = filtered
      .map((o) => {
        const canConfirm = o.status === "OUT_FOR_DELIVERY" && !o.delivery_confirmed;
        const canReschedule = ["SHIPPED", "OUT_FOR_DELIVERY", "RESCHEDULED"].includes(o.status);
        return `
          <article class="order-card" id="order-${escapeHtml(o.order_id)}">
            <div class="order-head">
              <div>
                <div class="mono muted" style="font-size:0.8rem;">${escapeHtml(o.order_id)} · Placed ${formatDate(o.order_date)}</div>
                <h3 style="margin:0.2rem 0;font-size:1.15rem;">${escapeHtml(o.item_name)}</h3>
                <div class="muted" style="font-size:0.85rem;">
                  ${escapeHtml(o.latest_location || "Fulfillment Center")} · ETA: <strong>${escapeHtml(o.latest_eta || "Pending")}</strong>
                </div>
              </div>
              <div style="text-align:right;">
                <div class="price">${formatINR(o.amount)}</div>
                <span class="badge ${statusBadgeClass(o.status)}">${escapeHtml(o.status)}</span>
              </div>
            </div>

            ${renderStepper(o.status)}

            <div class="muted" style="font-size:0.82rem;margin-bottom:0.75rem;">
              Shipping to: ${escapeHtml(o.shipping_address)}
            </div>

            ${
              canConfirm || canReschedule
                ? `<div class="order-actions-bar">
                    ${
                      canConfirm
                        ? `<button class="btn btn-primary btn-sm btn-pill" data-confirm-oid="${escapeHtml(o.order_id)}">Confirm available today</button>`
                        : ""
                    }
                    ${
                      canReschedule
                        ? `<input type="date" min="${tomorrow}" value="${tomorrow}" id="resched-${escapeHtml(o.order_id)}" aria-label="New delivery date" />
                           <button class="btn btn-outline btn-sm btn-pill" data-resched-oid="${escapeHtml(o.order_id)}">Reschedule delivery</button>`
                        : ""
                    }
                  </div>`
                : ""
            }
          </article>
        `;
      })
      .join("");

    host.querySelectorAll("[data-confirm-oid]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        try {
          const res = await api.confirmOrder(btn.dataset.confirmOid);
          toast(res.message, "success");
          load();
        } catch (err) {
          toast(err.message, "error");
        }
      })
    );

    host.querySelectorAll("[data-resched-oid]").forEach((btn) =>
      btn.addEventListener("click", async () => {
        const oid = btn.dataset.reschedOid;
        const dateVal = document.getElementById(`resched-${oid}`).value;
        try {
          const res = await api.rescheduleOrder(oid, dateVal);
          toast(res.message, "success");
          load();
        } catch (err) {
          toast(err.message, "error");
        }
      })
    );
  }

  async function load() {
    const kpiHost = document.getElementById("orders-kpis");
    const host = document.getElementById("orders-host");
    try {
      allOrders = await api.getOrders();
      const active = filterOrders(allOrders, "active").length;
      const delivered = filterOrders(allOrders, "delivered").length;
      const spent = filterOrders(allOrders, "spent").reduce(
        (sum, o) => sum + Number(o.amount || 0),
        0
      );

      kpiHost.innerHTML = `
        <button type="button" class="kpi-card kpi-btn" data-order-filter="all" aria-pressed="true">
          <div class="kpi-label">Total orders</div>
          <div class="kpi-value">${allOrders.length}</div>
        </button>
        <button type="button" class="kpi-card kpi-cool kpi-btn" data-order-filter="active" aria-pressed="false">
          <div class="kpi-label">Active shipments</div>
          <div class="kpi-value">${active}</div>
        </button>
        <button type="button" class="kpi-card kpi-green kpi-btn" data-order-filter="delivered" aria-pressed="false">
          <div class="kpi-label">Delivered</div>
          <div class="kpi-value">${delivered}</div>
        </button>
        <button type="button" class="kpi-card kpi-coral kpi-btn" data-order-filter="spent" aria-pressed="false">
          <div class="kpi-label">Total spent</div>
          <div class="kpi-value">${formatINR(spent)}</div>
        </button>
      `;

      kpiHost.querySelectorAll("[data-order-filter]").forEach((btn) =>
        btn.addEventListener("click", () => {
          activeFilter = btn.dataset.orderFilter;
          renderOrderCards(host);
        })
      );

      renderOrderCards(host);

      if (store.pendingDeliveryAction) {
        const { order_id, action } = store.pendingDeliveryAction;
        store.pendingDeliveryAction = null;
        activeFilter = "all";
        renderOrderCards(host);
        toast(`Opened ${order_id} to ${action} delivery.`);
        document.getElementById(`order-${order_id}`)?.scrollIntoView({ behavior: "smooth" });
      }
    } catch (err) {
      host.innerHTML = `<div class="alert alert-error">${escapeHtml(err.message)}</div>`;
    }
  }

  document.getElementById("btn-orders-refresh")?.addEventListener("click", load);
  await load();
}
