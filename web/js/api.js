/* Thin REST API integration layer calling the existing FastAPI backend. */

import { store } from "./store.js";

const API_BASE = (window.SHOPEASE_API_BASE || "http://127.0.0.1:8000").replace(/\/$/, "");

export async function request(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (store.token) headers.Authorization = `Bearer ${store.token}`;

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  let payload = null;
  try {
    payload = await res.json();
  } catch {
    payload = null;
  }

  if (!res.ok) {
    const skipClear = path.includes("/auth/login") || path.includes("/auth/admin/login");
    if (res.status === 401 && !skipClear) {
      store.clearSession();
    }
    throw new Error(payload?.detail || `Request failed (${res.status})`);
  }
  return payload;
}

export const api = {
  getCatalogMeta: () => request("/api/catalog/meta"),
  getProducts: (params = {}) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "" && v !== false) qs.set(k, String(v));
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request(`/api/catalog/products${suffix}`);
  },

  login: (identifier, password) =>
    request("/api/auth/login", { method: "POST", body: JSON.stringify({ identifier, password }) }),
  signup: (body) =>
    request("/api/auth/signup", { method: "POST", body: JSON.stringify(body) }),
  adminLogin: (password) =>
    request("/api/auth/admin/login", { method: "POST", body: JSON.stringify({ password }) }),

  checkout: (body) =>
    request("/api/orders/checkout", { method: "POST", body: JSON.stringify(body) }),
  getOrders: () => request("/api/orders"),
  confirmOrder: (orderId) =>
    request(`/api/orders/${encodeURIComponent(orderId)}/confirm`, { method: "POST" }),
  rescheduleOrder: (orderId, newDate) =>
    request(`/api/orders/${encodeURIComponent(orderId)}/reschedule`, {
      method: "POST",
      body: JSON.stringify({ new_date: newDate }),
    }),

  getChatSessions: () => request("/api/chat/sessions"),
  createChatSession: () => request("/api/chat/sessions", { method: "POST" }),
  getChatSession: (threadId) => request(`/api/chat/sessions/${encodeURIComponent(threadId)}`),
  sendChatMessage: (threadId, message) =>
    request("/api/chat/message", { method: "POST", body: JSON.stringify({ thread_id: threadId, message }) }),
  approveChatAction: (threadId, approved) =>
    request("/api/chat/approve", { method: "POST", body: JSON.stringify({ thread_id: threadId, approved }) }),

  getAdminOverview: () => request("/api/admin/overview"),
  updateAdminOrderStatus: (orderId, status) =>
    request(`/api/admin/orders/${encodeURIComponent(orderId)}/status`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
  resolveTicket: (ticketId) =>
    request(`/api/admin/tickets/${encodeURIComponent(ticketId)}/resolve`, { method: "POST" }),
};
