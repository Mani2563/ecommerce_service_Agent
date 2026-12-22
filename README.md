# ShopEase — Agentic AI E-Commerce Marketplace

A full-stack e-commerce marketplace and **Agentic AI Customer Support** platform powered by **HTML5 / CSS3 / Vanilla JS** (hosted on **Vercel**), **FastAPI** (hosted on **Render**), **MySQL / TiDB Cloud** (with TLS), **Model Context Protocol (MCP)** over `stdio`, **LangGraph** (`MySQLCheckpointSaver` + **Human-in-the-Loop** approval), and **Groq API** (`openai/gpt-oss-120b`).

---

## Live Deployment Architecture

```text
User Browser (https://ecommerceserviceagent-frontend.vercel.app)
   └── web/ (Vercel — Static HTML5 / CSS3 / Vanilla JS)
          └──▶ app/api/server.py (Render — FastAPI + HMAC Bearer Auth + CORS)
                 ├──▶ app/database/repositories/*, app/security/* & app/services/*
                 │      ├──▶ TiDB Cloud / MySQL 8 (TLS via cert/isrgrootx1.pem)
                 │      └──▶ Gmail SMTP_SSL (port 465) or DB Audit Log
                 │
                 └──▶ app/agents/support_agent.py + app/graph/* (LangGraph + HITL)
                        ├──▶ Groq API (openai/gpt-oss-120b via GROQ_API_KEY)
                        ├──▶ MySQLCheckpointSaver (persistent thread state & interrupts)
                        ├──▶ MCP stdio: app/mcp_servers/orders_mcp.py
                        └──▶ MCP stdio: app/mcp_servers/support_mcp.py
```

* **Live Frontend (Vercel):** `https://ecommerceserviceagent-frontend.vercel.app`
* **Live Backend API (Render):** `https://ecommerce-service-agent.onrender.com`

---

## Key Features

* **Vibrant Marketplace Frontend (`web/`):**
  * Modular HTML5, CSS3 (`css/tokens.css`, `css/components.css`, `css/pages.css`), and Vanilla JS ES modules (`js/pages/*`) with zero framework build step.
  * 8 complete views: **Home**, **Products** (search, category pills, price slider, sorting, wishlist), **Product Detail**, **Shopping Cart**, **Orders & Live Tracking** (clickable KPI filter cards, 4-step stepper, confirm/reschedule), **AI Support Chat** (avatar, sessions, typing indicator, **HITL Approve/Reject** card), **Login / Sign Up** (password visibility toggle), and **Admin Dashboard** (KPIs, Chart.js charts, orders, products, customers, tickets, audit logs).
* **Atomic Checkout & Concurrency Safety (`app/database/repositories/catalog_repo.py`):**
  * Locks product rows with `SELECT ... FOR UPDATE`, verifies exact `Decimal` totals against authoritative MySQL prices, decrements stock safely, and writes `orders` + `shipment_events` in one transaction.
* **Agentic AI Support with MCP + HITL (`app/agents/support_agent.py`, `app/graph/`):**
  * Runs `openai/gpt-oss-120b` via `ChatGroq` (`temperature=0`, `max_tokens=1024`).
  * Connects to 2 persistent MCP `stdio` servers (`orders_mcp.py`, `support_mcp.py`), explicitly forwarding runtime DB/SMTP env vars while excluding `GROQ_API_KEY`.
  * Pauses before sensitive mutations (`cancel_order`, `request_refund_or_replacement`, `update_address`) via LangGraph `interrupt(...)`, persisted by `MySQLCheckpointSaver` across restarts.
* **Automated CI/CD (`.github/workflows/ci.yml`):**
  * Runs all **24 tests** (`unit`, `integration`, and Playwright `e2e`) on every push/PR using a temporary `mysql:8.0` service container and mocked Groq, plus Render & Vercel CD jobs gated by `needs: test`.

---

## Project Structure

```text
ecommerce_service_Agent/
├── .github/workflows/ci.yml     # CI (MySQL 8.0 + pytest + Playwright) + Render/Vercel CD
├── .env.example                 # Environment variable template (including MYSQL_SSL)
├── cert/isrgrootx1.pem          # Public ISRG Root X1 CA cert for TiDB Cloud TLS
├── pytest.ini                   # Pytest config, asyncio loop scope, markers
├── requirements.txt             # Runtime dependencies (FastAPI, LangGraph, Groq, MCP, PyMySQL)
├── requirements-dev.txt         # Dev/CI dependencies (pytest, pytest-asyncio, Playwright, httpx)
│
├── app/
│   ├── api/                     # FastAPI REST API (`server.py`) & signed bearer auth (`auth.py`)
│   ├── agents/support_agent.py  # Persistent MCP stdio client + runtime env forwarding
│   ├── graph/                   # LangGraph state, MySQLCheckpointSaver, workflow & HITL gate
│   ├── mcp_servers/             # orders_mcp.py & support_mcp.py (stdio tool servers)
│   ├── prompts/                 # Customer-scoped system prompt builder
│   ├── security/                # PBKDF2 hashing, signup validation, admin & IDOR guards
│   ├── services/                # Delivery emails + deep-links via PORTAL_URL / FRONTEND_URL
│   ├── database/                # connection.py (TLS support), init_db.py & repositories/
│   └── monitoring/              # Stderr logging & turn latency profiler
│
├── web/                         # Static HTML5/CSS3/Vanilla JS frontend (Vercel root dir)
│   ├── index.html
│   ├── config.js                # Localhost vs Render API base URL switch
│   ├── vercel.json
│   ├── css/                     # tokens.css, components.css, pages.css
│   ├── js/                      # api.js, store.js, router.js, ui.js, utils.js, main.js, pages/
│   └── assets/                  # Hero, promo, AI avatar, auth banner & unique product photos
│
└── tests/
    ├── conftest.py              # Fixtures, FakeLLM, dynamic FastAPI + web/ E2E server
    ├── test_security.py         # Auth, hashing, scoping & SQLi tests
    ├── test_workflows.py        # HITL routing, Groq config & cross-customer scope tests
    ├── test_checkpointer.py     # Async MySQLCheckpointSaver & HITL restart tests
    ├── test_order_lifecycle.py  # Stock, cancel, IDOR & refund lifecycle tests
    ├── test_ui_flows.py         # FastAPI integration tests (mocked Groq)
    └── e2e/                     # Mocked-Groq FastAPI launcher & Playwright Chromium tests
```

---

## Local Setup & Running

1. **Install dependencies:**
   ```powershell
   uv pip install -r requirements.txt -r requirements-dev.txt
   playwright install chromium
   ```
2. **Configure `.env`:** Copy `.env.example` to `.env` and fill in your `GROQ_API_KEY`, MySQL/TiDB settings (`MYSQL_SSL=true` + `MYSQL_SSL_CA=cert/isrgrootx1.pem` for TiDB Cloud), `ADMIN_PASSWORD`, and optional Gmail SMTP credentials.
3. **Initialize database:**
   ```powershell
   python app/database/init_db.py
   ```
4. **Start Backend API (Terminal 1):**
   ```powershell
   .\.venv\Scripts\uvicorn.exe app.api.server:app --reload --port 8000
   ```
5. **Start Frontend UI (Terminal 2):**
   ```powershell
   cd web
   python -m http.server 3000
   ```
   Open `http://127.0.0.1:3000` (API docs at `http://127.0.0.1:8000/docs`).
6. **Run Automated Tests (`pytest`):**
   ```powershell
   pytest                       # Run all 24 tests (unit + integration + E2E)
   pytest -m unit               # Fast unit tests only (no DB or Groq key)
   pytest -m integration        # MySQL + MCP + FastAPI tests (mocked Groq)
   pytest -m e2e                # Playwright Chromium E2E tests (mocked Groq)
   ```
