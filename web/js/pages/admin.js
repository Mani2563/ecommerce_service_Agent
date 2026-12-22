/* Modern Admin Dashboard — KPIs, Chart.js charts, Orders, Products, Customers, Tickets & Audit logs. */

import { api } from "../api.js";
import { navigate } from "../router.js";
import { store } from "../store.js";
import { escapeHtml, formatDate, formatINR, statusBadgeClass, toast } from "../utils.js";

let salesChart = null;
let inventoryChart = null;

export async function renderAdmin(root) {
  if (!store.isAdmin()) {
    store.authNotice = "Please sign in with your Super Admin password.";
    navigate("login?tab=admin");
    return;
  }

  root.innerHTML = `
    <div class="container fade-in">
      <div class="admin-layout">
        <aside class="admin-side">
          <div style="padding:0.25rem 0.5rem 0.9rem;border-bottom:1px solid rgba(255,255,255,0.12);margin-bottom:0.4rem;">
            <strong style="font-size:1.05rem;">Operations Console</strong>
            <div style="font-size:0.75rem;color:rgba(255,255,255,0.6);">ShopEase Admin</div>
          </div>
          <button class="admin-side-btn active" data-sec="overview">Overview</button>
          <button class="admin-side-btn" data-sec="orders">Orders &amp; status</button>
          <button class="admin-side-btn" data-sec="products">Products</button>
          <button class="admin-side-btn" data-sec="customers">Customers</button>
          <button class="admin-side-btn" data-sec="tickets">Support tickets</button>
          <button class="admin-side-btn" data-sec="audits">Audit logs</button>
        </aside>

        <section>
          <div class="page-banner" style="margin-top:0;">
            <div>
              <div class="section-eyebrow">Admin Portal</div>
              <h1 id="admin-sec-heading">Overview</h1>
            </div>
            <button id="admin-refresh-btn" class="btn btn-outline btn-pill btn-sm">Refresh data</button>
          </div>

          <div id="admin-sec-overview" class="admin-sec" style="margin-top:1.25rem;">
            <div id="admin-kpis" class="kpi-grid"></div>
            <div class="chart-grid">
              <div class="card"><h3>Sales overview</h3><div class="chart-box"><canvas id="adm-sales-chart"></canvas></div></div>
              <div class="card"><h3>Inventory levels</h3><div class="chart-box"><canvas id="adm-stock-chart"></canvas></div></div>
            </div>
          </div>

          <div id="admin-sec-orders" class="admin-sec hidden" style="margin-top:1.25rem;">
            <div class="card table-wrap"><table class="data-table"><thead><tr>
              <th>Order</th><th>Customer</th><th>Item</th><th>Amount</th><th>Status</th><th>Response</th><th>Update</th>
            </tr></thead><tbody id="adm-orders-body"></tbody></table></div>
          </div>

          <div id="admin-sec-products" class="admin-sec hidden" style="margin-top:1.25rem;">
            <div class="card table-wrap"><table class="data-table"><thead><tr>
              <th>ID</th><th>Name</th><th>Category</th><th>Price</th><th>Stock</th>
            </tr></thead><tbody id="adm-products-body"></tbody></table></div>
          </div>

          <div id="admin-sec-customers" class="admin-sec hidden" style="margin-top:1.25rem;">
            <div class="card table-wrap"><table class="data-table"><thead><tr>
              <th>Customer ID</th><th>Name</th><th>Email</th><th>Orders</th><th>Total spent</th>
            </tr></thead><tbody id="adm-customers-body"></tbody></table></div>
          </div>

          <div id="admin-sec-tickets" class="admin-sec hidden" style="margin-top:1.25rem;">
            <div class="card table-wrap"><table class="data-table"><thead><tr>
              <th>Ticket</th><th>Order</th><th>Customer</th><th>Issue</th><th>Priority</th><th>Status</th><th>Action</th>
            </tr></thead><tbody id="adm-tickets-body"></tbody></table></div>
          </div>

          <div id="admin-sec-audits" class="admin-sec hidden" style="margin-top:1.25rem;">
            <div class="card table-wrap" style="margin-bottom:1.15rem;">
              <h3 style="margin-top:0;">Returns &amp; refunds</h3>
              <table class="data-table"><thead><tr>
                <th>Refund ID</th><th>Order</th><th>Type</th><th>Amount</th><th>Reason</th><th>Status</th>
              </tr></thead><tbody id="adm-refunds-body"></tbody></table>
            </div>
            <div class="card table-wrap">
              <h3 style="margin-top:0;">Email notifications log</h3>
              <table class="data-table"><thead><tr>
                <th>Sent at</th><th>Recipient</th><th>Subject</th>
              </tr></thead><tbody id="adm-emails-body"></tbody></table>
            </div>
          </div>
        </section>
      </div>
    </div>
  `;

  async function load() {
    try {
      const data = await api.getAdminOverview();
      const k = data.kpis;
      document.getElementById("admin-kpis").innerHTML = `
        <div class="kpi-card"><div class="kpi-label">Total orders</div><div class="kpi-value">${k.total_orders}</div></div>
        <div class="kpi-card kpi-green"><div class="kpi-label">Revenue</div><div class="kpi-value">${formatINR(k.revenue)}</div></div>
        <div class="kpi-card kpi-coral"><div class="kpi-label">Open tickets</div><div class="kpi-value">${k.open_tickets}</div></div>
        <div class="kpi-card kpi-cool"><div class="kpi-label">Low stock items</div><div class="kpi-value">${k.low_stock_count}</div></div>
      `;

      // Charts
      if (window.Chart) {
        if (salesChart) salesChart.destroy();
        if (inventoryChart) inventoryChart.destroy();

        const byDate = {};
        data.orders.forEach((o) => {
          if (["CANCELLED", "RETURN_INITIATED"].includes(o.status)) return;
          const d = formatDate(o.order_date);
          byDate[d] = (byDate[d] || 0) + Number(o.amount || 0);
        });
        const labels = Object.keys(byDate).sort();

        salesChart = new Chart(document.getElementById("adm-sales-chart"), {
          type: "line",
          data: {
            labels: labels.length ? labels : ["No sales"],
            datasets: [{
              label: "Revenue (₹)",
              data: labels.length ? labels.map((d) => byDate[d]) : [0],
              borderColor: "#7c3aed",
              backgroundColor: "rgba(124,58,237,0.14)",
              fill: true,
              tension: 0.35,
            }],
          },
          options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } } },
        });

        inventoryChart = new Chart(document.getElementById("adm-stock-chart"), {
          type: "bar",
          data: {
            labels: data.products.map((p) => p.name),
            datasets: [{
              label: "Stock",
              data: data.products.map((p) => Number(p.stock_quantity || 0)),
              backgroundColor: data.products.map((_, i) => ["#7c3aed", "#2563eb", "#ec4899", "#ff5f6d"][i % 4]),
              borderRadius: 8,
            }],
          },
          options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } } },
        });
      }

      // Orders table
      const statuses = ["PLACED", "PACKED", "SHIPPED", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"];
      document.getElementById("adm-orders-body").innerHTML =
        data.orders.map((o) => `
          <tr>
            <td class="mono">${escapeHtml(o.order_id)}</td>
            <td>${escapeHtml(o.customer_name)}</td>
            <td>${escapeHtml(o.item_name)}</td>
            <td>${formatINR(o.amount)}</td>
            <td><span class="badge ${statusBadgeClass(o.status)}">${escapeHtml(o.status)}</span></td>
            <td>${escapeHtml(o.customer_response || "—")}</td>
            <td><div style="display:flex;gap:0.35rem;">
              <select id="adm-st-${escapeHtml(o.order_id)}" style="border:1px solid var(--border);border-radius:8px;padding:0.3rem;">
                ${statuses.map((s) => `<option value="${s}" ${o.status === s ? "selected" : ""}>${s}</option>`).join("")}
              </select>
              <button class="btn btn-primary btn-sm" data-adm-save="${escapeHtml(o.order_id)}">Save</button>
            </div></td>
          </tr>`).join("") || `<tr><td colspan="7" class="muted">No orders yet.</td></tr>`;

      // Products table
      document.getElementById("adm-products-body").innerHTML =
        data.products.map((p) => `
          <tr>
            <td class="mono">${escapeHtml(p.product_id)}</td>
            <td><strong>${escapeHtml(p.name)}</strong></td>
            <td><span class="badge badge-purple">${escapeHtml(p.category)}</span></td>
            <td>${formatINR(p.price)}</td>
            <td><strong>${p.stock_quantity}</strong></td>
          </tr>`).join("");

      // Customers derived from real orders + tickets
      const custMap = new Map();
      data.orders.forEach((o) => {
        const entry = custMap.get(o.customer_id) || { id: o.customer_id, name: o.customer_name, email: o.customer_email, orders: 0, spent: 0 };
        entry.orders += 1;
        if (o.status !== "CANCELLED") entry.spent += Number(o.amount || 0);
        custMap.set(o.customer_id, entry);
      });
      data.tickets.forEach((t) => {
        if (!custMap.has(t.customer_id)) {
          custMap.set(t.customer_id, { id: t.customer_id, name: t.customer_name, email: t.customer_email, orders: 0, spent: 0 });
        }
      });
      const customers = Array.from(custMap.values());
      document.getElementById("adm-customers-body").innerHTML =
        customers.map((c) => `
          <tr>
            <td class="mono">${escapeHtml(c.id)}</td>
            <td><strong>${escapeHtml(c.name)}</strong></td>
            <td>${escapeHtml(c.email)}</td>
            <td>${c.orders}</td>
            <td>${formatINR(c.spent)}</td>
          </tr>`).join("") || `<tr><td colspan="5" class="muted">No customer activity yet.</td></tr>`;

      // Tickets table
      document.getElementById("adm-tickets-body").innerHTML =
        data.tickets.map((t) => `
          <tr>
            <td class="mono">${escapeHtml(t.ticket_id)}</td>
            <td class="mono">${escapeHtml(t.order_id || "—")}</td>
            <td>${escapeHtml(t.customer_name)}</td>
            <td>${escapeHtml(t.issue)}</td>
            <td><span class="badge ${statusBadgeClass(t.priority)}">${escapeHtml(t.priority)}</span></td>
            <td><span class="badge ${statusBadgeClass(t.status)}">${escapeHtml(t.status)}</span></td>
            <td>${t.status === "OPEN" ? `<button class="btn btn-primary btn-sm" data-adm-resolve="${escapeHtml(t.ticket_id)}">Resolve</button>` : "—"}</td>
          </tr>`).join("") || `<tr><td colspan="7" class="muted">No support tickets.</td></tr>`;

      // Audits
      document.getElementById("adm-refunds-body").innerHTML =
        data.refunds.map((r) => `
          <tr>
            <td class="mono">${escapeHtml(r.refund_id)}</td>
            <td class="mono">${escapeHtml(r.order_id)}</td>
            <td>${escapeHtml(r.request_type)}</td>
            <td>${formatINR(r.amount)}</td>
            <td>${escapeHtml(r.reason)}</td>
            <td><span class="badge ${statusBadgeClass(r.status)}">${escapeHtml(r.status)}</span></td>
          </tr>`).join("") || `<tr><td colspan="6" class="muted">No refunds yet.</td></tr>`;

      document.getElementById("adm-emails-body").innerHTML =
        data.emails.map((e) => `
          <tr>
            <td>${escapeHtml(String(e.sent_at || "").slice(0, 19).replace("T", " "))}</td>
            <td>${escapeHtml(e.customer_email)}</td>
            <td>${escapeHtml(e.subject)}</td>
          </tr>`).join("") || `<tr><td colspan="3" class="muted">No emails logged yet.</td></tr>`;

      root.querySelectorAll("[data-adm-save]").forEach((btn) =>
        btn.addEventListener("click", async () => {
          const oid = btn.dataset.admSave;
          const next = document.getElementById(`adm-st-${oid}`).value;
          try {
            await api.updateAdminOrderStatus(oid, next);
            toast(`Order ${oid} updated to ${next}.`, "success");
            load();
          } catch (err) {
            toast(err.message, "error");
          }
        })
      );

      root.querySelectorAll("[data-adm-resolve]").forEach((btn) =>
        btn.addEventListener("click", async () => {
          try {
            const res = await api.resolveTicket(btn.dataset.admResolve);
            toast(res.message, "success");
            load();
          } catch (err) {
            toast(err.message, "error");
          }
        })
      );
    } catch (err) {
      toast(err.message, "error");
    }
  }

  root.querySelectorAll(".admin-side-btn").forEach((btn) =>
    btn.addEventListener("click", () => {
      const sec = btn.dataset.sec;
      root.querySelectorAll(".admin-side-btn").forEach((b) => b.classList.toggle("active", b === btn));
      root.querySelectorAll(".admin-sec").forEach((p) => p.classList.add("hidden"));
      document.getElementById(`admin-sec-${sec}`)?.classList.remove("hidden");
      const titles = { overview: "Overview", orders: "Orders & status", products: "Products", customers: "Customers", tickets: "Support tickets", audits: "Audit logs" };
      document.getElementById("admin-sec-heading").textContent = titles[sec] || "Overview";
    })
  );

  document.getElementById("admin-refresh-btn")?.addEventListener("click", load);
  await load();
}
