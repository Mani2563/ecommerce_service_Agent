# ShopEase — Agentic AI E-Commerce Storefront & Support Portal

A full-stack, **100% local** e-commerce storefront, order management system, and **Agentic AI Customer Support** application powered by **Streamlit**, **MySQL**, **Model Context Protocol (MCP)** over `stdio`, **LangGraph** (with **Human-in-the-Loop** approval), and **Ollama** (`qwen3:4b`).

---

## Key Features

* **Guest-First Product Storefront (`frontend/views/storefront_view.py`)**
  * Browse live inventory from MySQL `products` with studio product photos, category tiles, real-time search, `In stock only` toggle, **Product details** modal, and **dynamic price bounds** (`FLOOR(MIN(price))` to `CEIL(MAX(price))`).
  * Add items to a persistent cart as a guest; **Sign In / Sign Up** is gated cleanly until Checkout or Support Chat, preserving your cart and redirecting straight back to your intended action.
  * **Customer Accounts:** Includes validation rules and salted `PBKDF2-HMAC-SHA256` password hashing (`app/security/authentication.py`).
* **Atomic Checkout & Concurrency Safety (`app/database/repositories/catalog_repo.py`)**
  * Locks product rows with `SELECT ... FOR UPDATE`, verifies exact `Decimal` totals against authoritative MySQL prices, decrements stock safely, and creates `orders` + `shipment_events` in one atomic transaction.
* **Customer Dashboard, Live Tracking & Delivery Automation (`app/database/repositories/orders_repo.py`, `frontend/views/orders_view.py`)**
  * Automatically progresses active orders after **24 hours** (`SHIPPED`) and **48 hours** (`OUT_FOR_DELIVERY`).
  * Triggers formal multipart **HTML + plain-text emails** (`app/services/email_service.py`) over Gmail `SMTP_SSL` (or logs to `email_notifications` in demo mode when SMTP isn't configured), guarded by `ofd_email_sent`.
  * Email CTAs deep-link directly back into the portal (`/?order_id=...&action=confirm|reschedule`) alongside a visual 4-step tracking stepper.
* **Agentic AI Support with MCP + Human-in-the-Loop (`app/agents/support_agent.py`, `app/graph/`)**
  * **Local LLM:** Runs `qwen3:4b` locally via `ChatOllama` (`temperature=0`, `num_ctx=4096`).
  * **2 MCP Servers (`stdio`):** Modular order logistics and store policy tools (`app/mcp_servers/`) with strict Pydantic schemas and deterministic MySQL/business-rule guardrails.
  * **HITL Safety Gate:** LangGraph `approval_gate` calls `interrupt(...)` before mutating actions (`cancel_order`, `request_refund_or_replacement`, `update_address`) execute, requiring explicit supervisor **Approve / Reject** confirmation.
* **Super Admin Operations Portal (`frontend/views/admin_view.py`)**
  * Dark navy sidebar navigation, **Sales overview** (`st.echarts_chart` line chart), **Inventory stock remaining** bar chart, scrollable **Recent activities** feed, interactive orders & status panel, support tickets queue, and email/refund audit logs.

---

## System Architecture

```text
User Browser (http://localhost:8501)
   └── frontend/app.py (Query Params, Router, Dialogs)
          ├── frontend/views/* (Storefront, Dashboard, Cart, Orders, Chat Dialog, Admin)
          ├── frontend/session.py (st.session_state + Persistent Background asyncio Thread)
          │
          ├──▶ app/database/repositories/*, app/security/* & app/services/*
          │         ├──▶ Local MySQL (localhost:3306 / ecommerce_support - 8 tables)
          │         └──▶ Gmail SMTP_SSL (port 465) or MySQL Demo Log
          │
          └──▶ app/agents/support_agent.py + app/graph/* (LangGraph StateGraph + HITL)
                    ├──▶ Local Ollama (http://localhost:11434, model: qwen3:4b)
                    ├──▶ MCP stdio: app/mcp_servers/orders_mcp.py  (OrdersLogisticsServer)
                    └──▶ MCP stdio: app/mcp_servers/support_mcp.py (SupportPolicyServer)
```

---

## Project Structure

```text
mcp-agent-demo/
├── .env.example
├── .gitignore
├── Dockerfile
├── README.md
├── requirements.txt
│
├── app/
│   ├── __init__.py
│   ├── main.py                              # Unified CLI agent entrypoint (`python -m app.main`)
│   ├── agents/
│   │   └── support_agent.py                 # MCP stdio client wiring + customer verification + CLI loop
│   ├── graph/
│   │   ├── state.py                         # SENSITIVE_TOOLS, thread ID helpers, edge routing
│   │   ├── checkpointer.py                  # LangGraph checkpointer provider (InMemorySaver)
│   │   └── workflow.py                      # StateGraph compilation, HITL approval_gate, turn runners
│   ├── prompts/
│   │   └── support_prompt.py                # Customer-scoped system prompt builder
│   ├── mcp_servers/
│   │   ├── orders_mcp.py                    # MCP stdio server: 6 order & logistics tools
│   │   └── support_mcp.py                   # MCP stdio server: 2 policy/ticket tools + 1 resource
│   ├── services/
│   │   └── email_service.py                 # Multipart corporate HTML/plain emails + SMTP_SSL + audit log
│   ├── security/
│   │   ├── authentication.py                # Signup validation, PBKDF2-HMAC-SHA256 hashing, unified login
│   │   └── authorization.py                 # Admin constant-time check & ownership guards
│   ├── database/
│   │   ├── connection.py                    # PyMySQL DictCursor connections + safe ensure_* migrations
│   │   ├── init_db.py                       # Drops/recreates all 8 tables & seeds demo data
│   │   └── repositories/
│   │       ├── catalog_repo.py              # Dynamic price bounds, filtered search, atomic checkout
│   │       ├── orders_repo.py               # Tracking, 24h/48h timer sync, confirm/reschedule, admin logs
│   │       ├── chat_repo.py                 # Multi-thread chat history persistence in MySQL
│   │       └── tickets_repo.py              # Support ticket queue & resolution
│   └── monitoring/
│       └── logging_config.py                # Stderr-only logging setup safe for MCP stdio
│
├── frontend/
│   ├── .streamlit/config.toml               # Royal Blue / Slate theme + Dark Navy sidebar palette
│   ├── app.py                               # Streamlit entrypoint, sys.path bootstrap & modal router
│   ├── session.py                           # Session defaults, background asyncio loop, cart & thread helpers
│   ├── styles.py                            # Status/priority badge colors & keyed CSS styling
│   ├── illustrations.py                     # Product/hero/empty-state asset helpers & 4-step tracker HTML
│   ├── assets/                              # Real product photography + hero & empty-state assets
│   └── views/
│       ├── header_view.py                   # Customer dark sidebar + clean top bar
│       ├── login_view.py                    # Split-screen Welcome + Login / Sign Up / Super Admin modal
│       ├── storefront_view.py               # Hero banner, category tiles, filters, cards & Product Details
│       ├── cart_dialog.py                   # Cart modal, empty state, guest gate & verified checkout
│       ├── orders_view.py                   # Customer Dashboard KPIs, 4-step tracker & delivery actions
│       ├── chat_dialog.py                   # Floating AI Support modal with saved sessions & HITL cards
│       └── admin_view.py                    # Dark-sidebar Admin Overview, ECharts, Tickets & Audit Logs
│
└── tests/
    ├── test_security.py                     # Auth validation, password hashing & ownership tests
    ├── test_workflows.py                    # HITL routing, MCP paths & policy search tests
    └── test_ui_flows.py                     # End-to-end Streamlit AppTest suite
```

---

## Setup & Running

1. **Create and activate `.venv`:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
2. **Configure `.env`:** Copy `.env.example` to `.env` and fill in your local MySQL / Ollama / optional Gmail SMTP credentials.
3. **Pull local LLM & seed MySQL:**
   ```powershell
   ollama pull qwen3:4b
   python app/database/init_db.py
   ```
4. **Run the Web Portal:**
   ```powershell
   .\.venv\Scripts\streamlit.exe run frontend\app.py
   ```
5. **Run CLI Support Mode (optional):**
   ```powershell
   python -m app.main
   ```
6. **Run Automated Tests:**
   ```powershell
   python -m unittest discover -s tests -v
   ```
