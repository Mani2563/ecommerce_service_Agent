# ShopEase — Agentic AI E-Commerce Storefront & Support Portal

A full-stack, **100% local** e-commerce storefront, order management system, and **Agentic AI Customer Support** application powered by **Streamlit**, **MySQL**, **Model Context Protocol (MCP)** over `stdio`, **LangGraph** (with **Human-in-the-Loop** approval), and **Ollama** (`qwen3:4b`).

---

## Key Features

* **Guest-First Product Storefront (`frontend/views/storefront_view.py`)**
  * Browse live inventory from MySQL `products` with real-time search, category pills, `In stock only` toggle, and **dynamic price bounds** (`FLOOR(MIN(price))` to `CEIL(MAX(price))`).
  * Add items to a persistent cart as a guest; **Sign In / Sign Up** is gated smoothly until Checkout or Support Chat, preserving your cart and redirecting straight back to your intended action.
  * **Normal & Prime Accounts:** Includes validation rules, salted `PBKDF2-HMAC-SHA256` password hashing (`backend/services/auth_service.py`), and **Prime Family Carts** (separate carts per family member).
* **Atomic Checkout & Concurrency Safety (`backend/repositories/catalog_repo.py`)**
  * Locks product rows with `SELECT ... FOR UPDATE`, verifies exact `Decimal` totals against authoritative MySQL prices, decrements stock safely, and creates `orders` + `shipment_events` in one atomic transaction.
* **Live Orders Dashboard & Delivery Automation (`backend/repositories/orders_repo.py`, `frontend/views/orders_view.py`)**
  * Automatically progresses active orders after **24 hours** (`SHIPPED`) and **48 hours** (`OUT_FOR_DELIVERY`).
  * Triggers formal multipart **HTML + plain-text emails** (`backend/services/email_service.py`) over Gmail `SMTP_SSL` (or logs to `email_notifications` in demo mode when SMTP isn't configured), guarded by `ofd_email_sent` so each order notifies once.
  * Email CTAs deep-link directly back into the portal (`/?order_id=...&action=confirm|reschedule`) for one-click **"Yes, Available"** confirmation or future-date delivery rescheduling.
* **Agentic AI Support with MCP + Human-in-the-Loop (`backend/support_agent.py`)**
  * **Local LLM:** Runs `qwen3:4b` locally via `ChatOllama` (`temperature=0`, `num_ctx=4096`).
  * **2 MCP Servers (`stdio`):** Modular order logistics and store policy tools with strict Pydantic schemas and deterministic MySQL/business-rule guardrails.
  * **HITL Safety Gate:** LangGraph `approval_gate` calls `interrupt(...)` before mutating actions (`cancel_order`, `request_refund_or_replacement`, `update_address`) execute, requiring explicit supervisor **Approve / Reject** confirmation.
  * **Persistent Multi-Thread Chat:** Saves conversations per customer & `thread_id` in MySQL `chat_history`.
* **Super Admin Operations Portal (`frontend/views/admin_view.py`)**
  * View live delivery availability responses (`Available Today`, `Rescheduled to YYYY-MM-DD`, `Awaiting Response`), manually sync order timers or update statuses, resolve support tickets (`OPEN` first), and inspect email/refund audit logs.

---

## System Architecture

```text
User Browser (http://localhost:8501)
   └── frontend/app.py (Query Params, Router, Dialogs)
          ├── frontend/views/* (Storefront, Cart, Orders, Chat Dialog, Admin)
          ├── frontend/session.py (st.session_state + Persistent Background asyncio Thread)
          │
          ├──▶ backend/repositories/* & backend/services/*
          │         ├──▶ Local MySQL (localhost:3306 / ecommerce_support - 8 tables)
          │         └──▶ Gmail SMTP_SSL (port 465) or MySQL Demo Log
          │
          └──▶ backend/support_agent.py (LangGraph StateGraph + InMemorySaver + HITL)
                    ├──▶ Local Ollama (http://localhost:11434, model: qwen3:4b)
                    ├──▶ MCP stdio: backend/orders_mcp.py  (OrdersLogisticsServer)
                    └──▶ MCP stdio: backend/support_mcp.py (SupportPolicyServer)
```

---

## Project Structure

```text
mcp-agent-demo/
├── .env.example                       # Environment template (copy to .env)
├── .gitignore                         # Ignores .env, .venv/, __pycache__/
├── requirements.txt                   # Backend & agent Python dependencies
├── backend/
│   ├── db_connection.py               # PyMySQL DictCursor connections + safe schema ensure_* migrations
│   ├── init_db.py                     # Drops/recreates all 8 tables & seeds demo customers/orders/products
│   ├── orders_mcp.py                  # MCP stdio server: 6 order & logistics tools
│   ├── support_mcp.py                 # MCP stdio server: 2 policy/ticket tools + 1 policy resource
│   ├── support_agent.py               # LangGraph StateGraph + ChatOllama + HITL + CLI runner
│   ├── repositories/
│   │   ├── catalog_repo.py            # Dynamic price bounds, filtered product search, atomic checkout
│   │   ├── orders_repo.py             # Order tracking, 24h/48h timer sync, confirm/reschedule, admin logs
│   │   ├── chat_repo.py               # Multi-thread chat history persistence in MySQL
│   │   └── tickets_repo.py            # Support ticket queue & resolution
│   └── services/
│       ├── auth_service.py            # Signup validation, PBKDF2-HMAC-SHA256 hashing, unified login
│       └── email_service.py           # Multipart corporate HTML/plain emails + SMTP_SSL + audit log
└── frontend/
    ├── .streamlit/config.toml         # Native light Slate/Indigo theme & Inter font configuration
    ├── app.py                         # Streamlit entrypoint, sys.path bootstrap & modal router
    ├── session.py                     # Session defaults, background asyncio loop, cart & thread helpers
    ├── styles.py                      # Status/priority badge colors & keyed CSS styling
    └── views/
        ├── header_view.py             # Top navigation bar (Store, Orders, Cart, Support, Auth)
        ├── login_view.py              # Account Access modal (Login, Normal/Prime Sign Up, Super Admin)
        ├── storefront_view.py         # Hero banner, dynamic filters, Prime family bar, product grid
        ├── cart_dialog.py             # Cart modal, guest login gate & payment-verified checkout
        ├── orders_view.py             # My Orders dashboard, shipment tracking & OFD confirm/reschedule
        ├── chat_dialog.py             # Floating AI Support modal with saved sessions & HITL cards
        └── admin_view.py              # 3-tab Super Admin Operations, Tickets & Audit Logs portal
```

---

## MCP Capabilities

| Server | Transport | Tools / Resources | Purpose |
| :--- | :--- | :--- | :--- |
| **`OrdersLogisticsServer`** (`backend/orders_mcp.py`) | `stdio` | `list_customer_orders`, `track_shipment`, `cancel_order`*, `request_refund_or_replacement`*, `update_address`*, `reschedule_delivery` | Customer-scoped order queries, tracking, rescheduling, and guarded mutations |
| **`SupportPolicyServer`** (`backend/support_mcp.py`) | `stdio` | `search_store_policy`, `create_support_ticket`, resource `store://policies/summary` | Policy lookup, escalation ticket creation (`OPEN`), and support SLA summary |

\* *Tools marked with `*` require Human-in-the-Loop supervisor approval in `support_agent.py` before executing.*

---

## Prerequisites

1. **Python 3.11+**
2. **MySQL Server 8+** running locally on port `3306`
3. **Ollama** running locally on port `11434` with the `qwen3:4b` model pulled:
   ```powershell
   ollama pull qwen3:4b
   ```

---

## Setup & Installation

1. **Create and activate a virtual environment** (inside `mcp-agent-demo/`):
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. **Install Python dependencies:**
   ```powershell
   pip install -r requirements.txt
   pip install streamlit
   ```

3. **Configure environment variables:**
   Copy `.env.example` to `.env` and fill in your local credentials:
   ```powershell
   Copy-Item .env.example .env
   ```

   Required variables (from `.env.example`):
   ```env
   # Local LLM Configuration (Ollama)
   OLLAMA_BASE_URL=http://localhost:11434
   OLLAMA_MODEL=qwen3:4b
   OLLAMA_NUM_CTX=4096

   # MySQL Database Configuration
   MYSQL_HOST=localhost
   MYSQL_PORT=3306
   MYSQL_USER=root
   MYSQL_PASSWORD=your_mysql_password_here
   MYSQL_DATABASE=ecommerce_support
   ```

   Optional portal & email variables supported by the backend/frontend:
   ```env
   # Super Admin Portal Login (defaults to 'admin123' if omitted)
   ADMIN_PASSWORD=your_admin_password

   # Gmail SMTP Notifications (optional; falls back to MySQL email_notifications log if omitted)
   PORTAL_URL=http://localhost:8501
   SMTP_EMAIL=your_gmail@gmail.com
   SMTP_APP_PASSWORD=your_16_char_gmail_app_password
   ```

4. **Initialize and seed the MySQL database** (creates `ecommerce_support` and all 8 tables):
   ```powershell
   python backend/init_db.py
   ```
   > **Warning:** `backend/init_db.py` drops and recreates tables with fresh demo data. Runtime helpers in `backend/db_connection.py` handle non-destructive column/table checks automatically once initialized.

---

## Running the Application

### Option 1 — Full Web Portal (Recommended)
```powershell
streamlit run frontend/app.py
```
Open `http://localhost:8501` in your browser.

### Option 2 — Terminal CLI Support Agent
Run the LangGraph + MCP agent directly in the terminal:
```powershell
python backend/support_agent.py
```
Available CLI commands inside chat: `/switch` (change customer account), `/exit` or `/quit`.

---

## Demo Accounts & Test Scenarios

Running `backend/init_db.py` seeds these accounts and orders for immediate testing:

* **Customer Login (Demo accounts do not require a password):**
  * `CUST_101` (**Manikanta**):
    * `ORD_1001` (`PLACED`) — Eligible for address update or cancellation (triggers HITL approval).
    * `ORD_1002` (`DELIVERED` 4 days ago) — Inside 7-day Electronics return window (eligible for refund/replacement + HITL approval).
    * `ORD_1003` (`SHIPPED`) — Cancellation & address edit blocked deterministically; supports tracking & rescheduling.
    * `ORD_1004` (`DELIVERED` 22 days ago) — Outside 7-day window; refund blocked, escalates via `create_support_ticket`.
  * `CUST_102` (**Priya Nair** · Phone `+91-9845012345`):
    * `ORD_1005` (`OUT_FOR_DELIVERY`) — Tests delivery confirmation & rescheduling flows.
  * `CUST_103` (**Rohan Kulkarni** · Phone `+91-9765432109`):
    * `ORD_1006` (`PACKED`) — Tests multi-user ownership isolation (`CUST_101` cannot view or modify `CUST_103`'s order).
* **Sign Up (Normal / Prime):** Register a new account in the **Sign Up** tab to test validation rules, salted password hashing, and **Prime Family Carts**.
* **Super Admin Portal:** Open **Sign in → Super Admin** (uses `ADMIN_PASSWORD` from `.env`, or `admin123` by default).
