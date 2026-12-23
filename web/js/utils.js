/* Shared formatting, escaping, icon, and toast helpers. */

const ALLOWED_SLUGS = new Set([
  "laptop",
  "smartphone",
  "headphones",
  "keyboard",
  "mouse",
  "monitor",
  "printer",
  "tablet",
  "speaker",
  "smartwatch",
]);

export function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

/**
 * Safely render basic Markdown (**bold**, *italic*, `code`, bullet lines)
 * for AI assistant messages. Always escapes HTML first to prevent XSS.
 */
export function formatChatMarkdown(value) {
  let html = escapeHtml(value);
  html = html.replace(/`([^`\n]+)`/g, "<code>$1</code>");
  html = html.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
  html = html.replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g, "$1<em>$2</em>");
  html = html.replace(/^[-*] /gm, "• ");
  return html;
}

export function formatINR(amount) {
  return "₹" + Number(amount || 0).toLocaleString("en-IN", { maximumFractionDigits: 0 });
}

export function productImage(slug) {
  const clean = String(slug || "").toLowerCase();
  return ALLOWED_SLUGS.has(clean) ? `assets/products/${clean}.jpg` : "assets/products/default.jpg";
}

export function statusBadgeClass(status) {
  switch (String(status || "").toUpperCase()) {
    case "DELIVERED":
    case "RESOLVED":
    case "APPROVED":
      return "badge-green";
    case "OUT_FOR_DELIVERY":
    case "SHIPPED":
    case "PLACED":
    case "PACKED":
      return "badge-blue";
    case "RESCHEDULED":
    case "OPEN":
    case "MEDIUM":
    case "RETURN_INITIATED":
      return "badge-amber";
    case "CANCELLED":
    case "HIGH":
      return "badge-red";
    default:
      return "badge-slate";
  }
}

export function stockLabel(qty) {
  const n = Number(qty || 0);
  if (n <= 0) return { text: "Out of stock", cls: "stock-out" };
  if (n <= 8) return { text: `Only ${n} left`, cls: "stock-low" };
  return { text: `${n} in stock`, cls: "stock-ok" };
}

export function formatDate(value) {
  if (!value) return "—";
  return String(value).slice(0, 10);
}

export function toast(message, kind = "default") {
  const host = document.getElementById("toast-container");
  if (!host) return;
  const el = document.createElement("div");
  el.className = `toast ${kind === "success" ? "toast-success" : kind === "error" ? "toast-error" : ""}`;
  el.textContent = message;
  host.appendChild(el);
  window.setTimeout(() => el.remove(), 3400);
}

export const ICONS = {
  bag: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M6 7h12l1.5 13h-15L6 7z"/><path d="M9 7a3 3 0 0 1 6 0"/></svg>`,
  cart: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><circle cx="9" cy="20" r="1.5"/><circle cx="18" cy="20" r="1.5"/><path d="M3 4h2l2.6 11h11l2-8H6.2"/></svg>`,
  heart: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.6l-1-1a5.5 5.5 0 0 0-7.8 7.8l1 1L12 21l7.8-7.6 1-1a5.5 5.5 0 0 0 0-7.8z"/></svg>`,
  heartFilled: `<svg viewBox="0 0 24 24" fill="currentColor"><path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.6l-1-1a5.5 5.5 0 0 0-7.8 7.8l1 1L12 21l7.8-7.6 1-1a5.5 5.5 0 0 0 0-7.8z"/></svg>`,
  search: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>`,
  arrowRight: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 12h14M13 6l6 6-6 6"/></svg>`,
  truck: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M1 4h13v12H1zM14 9h4l4 4v3h-8z"/><circle cx="5.5" cy="18" r="2"/><circle cx="17.5" cy="18" r="2"/></svg>`,
  shield: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 2l8 4v6c0 5-3.5 9.5-8 10-4.5-.5-8-5-8-10V6l8-4z"/><path d="M9 12l2 2 4-4"/></svg>`,
  sparkle: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 3l1.9 5.6L19.5 10.5l-5.6 1.9L12 18l-1.9-5.6L4.5 10.5l5.6-1.9z"/></svg>`,
  refresh: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 12a9 9 0 0 1 15.5-6.4L21 8M21 3v5h-5M21 12a9 9 0 0 1-15.5 6.4L3 16M3 21v-5h5"/></svg>`,
  eye: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>`,
  eyeOff: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M17.9 17.9A10.6 10.6 0 0 1 12 19c-6.5 0-10-7-10-7a18.5 18.5 0 0 1 5-5.9M9.9 4.2A10.3 10.3 0 0 1 12 4c6.5 0 10 7 10 7a18.6 18.6 0 0 1-2.1 3.2M1 1l22 22"/></svg>`,
  menu: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 6h18M3 12h18M3 18h18"/></svg>`,
  trash: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6"/></svg>`,
};
