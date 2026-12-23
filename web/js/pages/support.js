/* Dedicated AI Support page — avatar, sessions, bubbles, typing indicator, suggestions & HITL approval. */

import { api } from "../api.js";
import { navigate } from "../router.js";
import { store } from "../store.js";
import { escapeHtml, formatChatMarkdown, toast } from "../utils.js";

const SUGGESTED_PROMPTS = [
  "Show my recent orders and track the latest shipment.",
  "What is ShopEase's return and replacement policy?",
  "Can I reschedule my active delivery?",
  "I want to cancel my latest order.",
];

export async function renderSupport(root) {
  if (!store.isCustomer()) {
    store.authNotice = "Sign in to chat with ShopEase's AI Support assistant.";
    store.postLoginRoute = "support";
    navigate("login");
    return;
  }

  root.innerHTML = `
    <div class="container fade-in">
      <div class="support-layout">
        <aside class="support-sidebar">
          <div class="ai-profile">
            <img src="assets/ai_avatar.jpg" alt="ShopEase AI support assistant avatar" />
            <div>
              <strong style="display:block;font-size:1rem;">ShopEase AI</strong>
              <span class="badge badge-green" style="margin-top:0.2rem;">● Online</span>
            </div>
          </div>

          <button id="support-new-chat" class="btn btn-primary btn-sm btn-block btn-pill">+ New conversation</button>

          <div class="muted" style="font-size:0.75rem;font-weight:700;text-transform:uppercase;letter-spacing:0.05em;">
            Recent conversations
          </div>
          <div id="support-sessions" class="session-list">
            <div class="muted" style="font-size:0.84rem;">Loading...</div>
          </div>
        </aside>

        <section class="chat-panel" id="chat-panel">
          <div class="chat-panel-head">
            <div>
              <h2 style="margin:0;font-size:1.15rem;">AI Customer Support</h2>
              <p class="muted" style="font-size:0.8rem;">
                Signed in as <strong>${escapeHtml(store.customer.name)}</strong> (<span class="mono">${escapeHtml(store.customer.customer_id)}</span>)
              </p>
            </div>
            <span class="badge badge-purple">LangGraph · MCP · HITL</span>
          </div>

          <div id="chat-stream" class="chat-stream"></div>

          <div id="hitl-box" class="hitl-box hidden">
            <h4>Supervisor approval required</h4>
            <p class="muted" style="font-size:0.82rem;margin-bottom:0.55rem;">
              This sensitive action is paused via LangGraph Human-in-the-Loop interrupt. Review before continuing:
            </p>
            <pre id="hitl-json" class="hitl-json"></pre>
            <div style="display:flex;gap:0.6rem;">
              <button id="btn-hitl-approve" class="btn btn-primary btn-sm btn-pill">Approve action</button>
              <button id="btn-hitl-reject" class="btn btn-outline btn-sm btn-pill">Reject</button>
            </div>
          </div>

          <div id="chat-suggestions" class="chat-suggestions">
            ${SUGGESTED_PROMPTS.map(
              (p) => `<button class="chip" type="button" data-suggest="${escapeHtml(p)}" style="font-size:0.78rem;padding:0.36rem 0.78rem;">${escapeHtml(p)}</button>`
            ).join("")}
          </div>

          <form id="support-form" class="chat-compose">
            <input id="support-input" type="text" autocomplete="off" placeholder="Ask about orders, tracking, cancellations, refunds, or store policy..." />
            <button id="support-send-btn" type="submit" class="btn btn-primary btn-pill">Send</button>
          </form>
        </section>
      </div>
    </div>
  `;

  const sessionsHost = document.getElementById("support-sessions");
  const stream = document.getElementById("chat-stream");
  const hitlBox = document.getElementById("hitl-box");
  const hitlJson = document.getElementById("hitl-json");
  const input = document.getElementById("support-input");
  const sendBtn = document.getElementById("support-send-btn");
  const suggestions = document.getElementById("chat-suggestions");

  function renderSessionList() {
    const ids = store.chatSessions.map((s) => s.thread_id);
    const rows = [];
    if (store.currentThreadId && !ids.includes(store.currentThreadId)) {
      rows.push(`<button class="session-item active" data-tid="${escapeHtml(store.currentThreadId)}">New conversation</button>`);
    }
    store.chatSessions.forEach((s) => {
      const active = s.thread_id === store.currentThreadId ? "active" : "";
      const title = String(s.title || "Conversation").slice(0, 34);
      rows.push(`<button class="session-item ${active}" data-tid="${escapeHtml(s.thread_id)}">${escapeHtml(title)} <span class="muted">(${s.message_count})</span></button>`);
    });
    sessionsHost.innerHTML = rows.join("") || `<div class="muted" style="font-size:0.84rem;">No conversations yet.</div>`;
    sessionsHost.querySelectorAll("[data-tid]").forEach((btn) =>
      btn.addEventListener("click", () => loadThread(btn.dataset.tid))
    );
  }

  function renderHitlState() {
    const hasPending = store.chatPendingActions.length > 0;
    hitlBox.classList.toggle("hidden", !hasPending);
    suggestions.classList.toggle("hidden", hasPending);
    input.disabled = hasPending;
    sendBtn.disabled = hasPending;
    if (hasPending) hitlJson.textContent = JSON.stringify(store.chatPendingActions, null, 2);
  }

  function appendBubble(role, text, isTyping = false) {
    const row = document.createElement("div");
    row.className = `bubble-row ${role}`;
    const avatar = role === "assistant"
      ? `<img class="bubble-avatar" src="assets/ai_avatar.jpg" alt="AI assistant" />`
      : "";
    const content = isTyping
      ? `<div class="typing-dots" aria-label="AI is typing"><span></span><span></span><span></span></div>`
      : role === "assistant"
      ? formatChatMarkdown(text)
      : escapeHtml(text);
    row.innerHTML = `${avatar}<div class="bubble ${role}">${content}</div>`;
    stream.appendChild(row);
    stream.scrollTop = stream.scrollHeight;
    return row;
  }

  async function loadThread(threadId) {
    store.currentThreadId = threadId;
    renderSessionList();
    stream.innerHTML = "";
    try {
      const data = await api.getChatSession(threadId);
      if (!data.messages.length) {
        appendBubble("assistant", `Hi ${store.customer.name}! I'm your ShopEase AI assistant. Ask me about your orders, live tracking, returns, or delivery rescheduling.`);
      } else {
        data.messages.forEach((m) => appendBubble(m.role, m.content));
      }
      store.chatPendingActions = data.pending_actions || [];
      renderHitlState();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function initSessions() {
    try {
      store.chatSessions = await api.getChatSessions();
      if (!store.currentThreadId) {
        store.currentThreadId = store.chatSessions[0]?.thread_id || (await api.createChatSession()).thread_id;
      }
      await loadThread(store.currentThreadId);
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function sendMessage(text) {
    const clean = text.trim();
    if (!clean) return;
    if (!store.currentThreadId) {
      const created = await api.createChatSession();
      store.currentThreadId = created.thread_id;
      renderSessionList();
    }
    input.value = "";
    appendBubble("user", clean);
    const typingRow = appendBubble("assistant", "", true);
    sendBtn.disabled = true;

    try {
      const res = await api.sendChatMessage(store.currentThreadId, clean);
      typingRow.remove();
      if (res.reply) appendBubble("assistant", res.reply);
      store.chatPendingActions = res.pending_actions || [];
      renderHitlState();
      store.chatSessions = await api.getChatSessions();
      renderSessionList();
    } catch (err) {
      typingRow.querySelector(".bubble").textContent = `Error: ${err.message}`;
    } finally {
      if (!store.chatPendingActions.length) sendBtn.disabled = false;
    }
  }

  async function decideHitl(approved) {
    document.getElementById("btn-hitl-approve").disabled = true;
    document.getElementById("btn-hitl-reject").disabled = true;
    try {
      const res = await api.approveChatAction(store.currentThreadId, approved);
      if (res.reply) appendBubble("assistant", res.reply);
      store.chatPendingActions = res.pending_actions || [];
      renderHitlState();
      toast(approved ? "Action approved & executed." : "Action rejected.", approved ? "success" : "default");
    } catch (err) {
      toast(err.message, "error");
    } finally {
      document.getElementById("btn-hitl-approve").disabled = false;
      document.getElementById("btn-hitl-reject").disabled = false;
    }
  }

  document.getElementById("support-form")?.addEventListener("submit", (e) => {
    e.preventDefault();
    sendMessage(input.value);
  });

  document.getElementById("support-new-chat")?.addEventListener("click", async () => {
    const created = await api.createChatSession();
    store.currentThreadId = created.thread_id;
    renderSessionList();
    await loadThread(created.thread_id);
  });

  document.querySelectorAll("[data-suggest]").forEach((chip) =>
    chip.addEventListener("click", () => sendMessage(chip.dataset.suggest))
  );

  document.getElementById("btn-hitl-approve")?.addEventListener("click", () => decideHitl(true));
  document.getElementById("btn-hitl-reject")?.addEventListener("click", () => decideHitl(false));

  await initSessions();
}
