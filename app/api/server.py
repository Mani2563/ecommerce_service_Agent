import asyncio
import os
import sys
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv(dotenv_path=PROJECT_ROOT / ".env")

# Loaded lazily on first AI chat request so Render binds $PORT quickly.
build_run_config = None
create_session_thread_id = None
get_pending_actions = None
initialize_agent = None
resume_agent_turn = None
run_agent_turn = None


def _ensure_agent_imports() -> None:
    """Import LangGraph/Groq/MCP helpers lazily while preserving test patches."""
    global build_run_config, create_session_thread_id, get_pending_actions
    global initialize_agent, resume_agent_turn, run_agent_turn
    if all(
        fn is not None
        for fn in (
            build_run_config,
            create_session_thread_id,
            get_pending_actions,
            initialize_agent,
            resume_agent_turn,
            run_agent_turn,
        )
    ):
        return
    from app.agents import support_agent as _sa

    if build_run_config is None:
        build_run_config = _sa.build_run_config
    if create_session_thread_id is None:
        create_session_thread_id = _sa.create_session_thread_id
    if get_pending_actions is None:
        get_pending_actions = _sa.get_pending_actions
    if initialize_agent is None:
        initialize_agent = _sa.initialize_agent
    if resume_agent_turn is None:
        resume_agent_turn = _sa.resume_agent_turn
    if run_agent_turn is None:
        run_agent_turn = _sa.run_agent_turn
from app.api.auth import (  # noqa: E402
    create_access_token,
    get_current_customer,
    get_token_payload,
    require_admin,
)
from app.database.repositories.catalog_repo import (  # noqa: E402
    get_price_bounds,
    get_product_categories,
    list_products,
    place_cart_order,
)
from app.database.repositories.chat_repo import (  # noqa: E402
    get_customer_sessions,
    get_thread_chat_history,
    save_chat_message,
)
from app.database.repositories.orders_repo import (  # noqa: E402
    admin_update_order_status,
    confirm_delivery_availability,
    get_all_orders,
    get_customer_orders_with_tracking,
    get_refund_logs,
    reschedule_order_delivery,
    sync_order_statuses,
)
from app.database.repositories.tickets_repo import (  # noqa: E402
    get_all_tickets,
    resolve_ticket,
)
from app.security.authentication import (  # noqa: E402
    authenticate_customer,
    signup_customer,
)
from app.security.authorization import verify_admin_password  # noqa: E402
from app.services.email_service import get_email_logs  # noqa: E402


def _serialize(obj: Any) -> Any:
    """Convert MySQL Decimals and dates into JSON-safe values."""
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, list):
        return [_serialize(item) for item in obj]
    if isinstance(obj, dict):
        return {k: _serialize(v) for k, v in obj.items()}
    return obj


def _assert_thread_scope(customer_id: str, thread_id: str) -> None:
    expected_prefix = f"session_{customer_id}_"
    if not thread_id.startswith(expected_prefix):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied for this conversation thread.",
        )


def _allowed_origins() -> list[str]:
    origins = [
        "https://ecommerceserviceagent-frontend.vercel.app",
        "http://127.0.0.1:3000",
        "http://localhost:3000",
        "http://127.0.0.1:5500",
        "http://localhost:5500",
        "http://127.0.0.1:8080",
        "http://localhost:8080",
    ]
    extra = os.getenv("CORS_ORIGINS", "") or os.getenv("FRONTEND_URL", "")
    for item in extra.split(","):
        clean = item.strip().rstrip("/")
        if clean and clean not in origins:
            origins.append(clean)
    return origins


class _AgentRuntime:
    """Lazy singleton holding the persistent LangGraph + MCP stdio sessions."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._stack = None
        self._graph = None

    async def get_graph(self):
        if self._graph is not None:
            return self._graph
        async with self._lock:
            if self._graph is None:
                _ensure_agent_imports()
                self._stack, self._graph = await initialize_agent()
        return self._graph

    async def close(self) -> None:
        if self._stack is not None:
            await self._stack.aclose()
            self._stack = None
            self._graph = None


agent_runtime = _AgentRuntime()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        yield
    finally:
        await agent_runtime.close()


app = FastAPI(
    title="ShopEase API",
    version="1.0.0",
    description="FastAPI backend powering ShopEase HTML/CSS/JS frontend with LangGraph, MCP, MySQL, and HITL.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------- Request Models ----------

class LoginRequest(BaseModel):
    identifier: str = Field(..., min_length=1)
    password: str = ""


class SignupRequest(BaseModel):
    username: str
    mobile_number: str
    password: str
    email: str
    address: str


class AdminLoginRequest(BaseModel):
    password: str


class CartItemInput(BaseModel):
    product_id: str
    quantity: int = Field(..., ge=1)


class CheckoutRequest(BaseModel):
    items: list[CartItemInput]
    shipping_address: str = Field(..., min_length=8)
    payment_amount: float = Field(..., gt=0)


class RescheduleRequest(BaseModel):
    new_date: str


class ChatMessageRequest(BaseModel):
    thread_id: str = Field(..., min_length=1)
    message: str = Field(..., min_length=1)


class ChatApprovalRequest(BaseModel):
    thread_id: str = Field(..., min_length=1)
    approved: bool


class AdminOrderStatusRequest(BaseModel):
    status: str
    location: str = "Central Operations Hub"
    details: str = "Status updated by Super Admin."


# ---------- Health & Catalog ----------

@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "shopease-api"}


@app.get("/api/catalog/meta")
def catalog_meta() -> dict[str, Any]:
    min_bound, max_bound = get_price_bounds()
    return {
        "categories": get_product_categories(),
        "min_price": min_bound,
        "max_price": max_bound,
    }


@app.get("/api/catalog/products")
def catalog_products(
    search: str = Query(default=""),
    category: str = Query(default="All"),
    min_price: float | None = Query(default=None),
    max_price: float | None = Query(default=None),
    in_stock_only: bool = Query(default=False),
) -> list[dict[str, Any]]:
    rows = list_products(
        search_query=search,
        category=category,
        min_price=min_price,
        max_price=max_price,
        in_stock_only=in_stock_only,
    )
    return _serialize(rows)


# ---------- Authentication ----------

@app.post("/api/auth/login")
def customer_login(body: LoginRequest) -> dict[str, Any]:
    sync_order_statuses()
    customer, err = authenticate_customer(body.identifier, body.password)
    if not customer:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=err or "Invalid credentials.",
        )
    token = create_access_token({"role": "customer", **customer})
    return {"token": token, "role": "customer", "customer": _serialize(customer)}


@app.post("/api/auth/signup", status_code=status.HTTP_201_CREATED)
def customer_signup(body: SignupRequest) -> dict[str, Any]:
    try:
        customer = signup_customer(
            username=body.username,
            mobile_number=body.mobile_number,
            password=body.password,
            email=body.email,
            address=body.address,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    token = create_access_token({"role": "customer", **customer})
    return {"token": token, "role": "customer", "customer": _serialize(customer)}


@app.post("/api/auth/admin/login")
def admin_login(body: AdminLoginRequest) -> dict[str, Any]:
    if not verify_admin_password(body.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Super Admin password.",
        )
    sync_order_statuses()
    token = create_access_token({"role": "admin", "name": "Super Admin"})
    return {"token": token, "role": "admin"}


@app.get("/api/auth/me")
def auth_me(payload: dict[str, Any] = Depends(get_token_payload)) -> dict[str, Any]:
    return {"role": payload.get("role"), "user": _serialize(payload)}


# ---------- Customer Orders & Checkout ----------

@app.post("/api/orders/checkout", status_code=status.HTTP_201_CREATED)
def checkout_order(
    body: CheckoutRequest,
    customer: dict[str, Any] = Depends(get_current_customer),
) -> dict[str, Any]:
    try:
        result = place_cart_order(
            customer_id=customer["customer_id"],
            cart_items=[item.model_dump() for item in body.items],
            shipping_address=body.shipping_address,
            payment_amount=body.payment_amount,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return _serialize(result)


@app.get("/api/orders")
def customer_orders(
    customer: dict[str, Any] = Depends(get_current_customer),
) -> list[dict[str, Any]]:
    sync_order_statuses()
    return _serialize(get_customer_orders_with_tracking(customer["customer_id"]))


@app.post("/api/orders/{order_id}/confirm")
def confirm_order(
    order_id: str,
    customer: dict[str, Any] = Depends(get_current_customer),
) -> dict[str, str]:
    msg = confirm_delivery_availability(customer["customer_id"], order_id)
    if msg.startswith("Order not found"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
    if msg.startswith("Cannot confirm"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)
    return {"message": msg}


@app.post("/api/orders/{order_id}/reschedule")
def reschedule_order(
    order_id: str,
    body: RescheduleRequest,
    customer: dict[str, Any] = Depends(get_current_customer),
) -> dict[str, str]:
    msg = reschedule_order_delivery(customer["customer_id"], order_id, body.new_date)
    if msg.startswith("Order not found"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=msg)
    if msg.startswith(("Invalid date", "Rescheduled delivery date", "Rescheduling blocked")):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)
    return {"message": msg}


# ---------- AI Support Chat & HITL ----------

@app.get("/api/chat/sessions")
def list_chat_sessions(
    customer: dict[str, Any] = Depends(get_current_customer),
) -> list[dict[str, Any]]:
    return _serialize(get_customer_sessions(customer["customer_id"], limit=20))


@app.post("/api/chat/sessions", status_code=status.HTTP_201_CREATED)
def new_chat_session(
    customer: dict[str, Any] = Depends(get_current_customer),
) -> dict[str, str]:
    if create_session_thread_id is not None:
        return {"thread_id": create_session_thread_id(customer["customer_id"])}
    return {"thread_id": f"session_{customer['customer_id']}_{uuid.uuid4().hex[:6]}"}


@app.get("/api/chat/sessions/{thread_id}")
async def get_chat_session(
    thread_id: str,
    customer: dict[str, Any] = Depends(get_current_customer),
) -> dict[str, Any]:
    _assert_thread_scope(customer["customer_id"], thread_id)
    messages = get_thread_chat_history(customer["customer_id"], thread_id, limit=100)
    pending: list[dict[str, Any]] = []
    if messages:
        try:
            _ensure_agent_imports()
            graph = await agent_runtime.get_graph()
            config = build_run_config(customer, thread_id)
            pending = await get_pending_actions(graph, config)
        except Exception:
            pending = []
    return {
        "thread_id": thread_id,
        "messages": _serialize(messages),
        "pending_actions": _serialize(pending),
    }


@app.post("/api/chat/message")
async def send_chat_message(
    body: ChatMessageRequest,
    customer: dict[str, Any] = Depends(get_current_customer),
) -> dict[str, Any]:
    _assert_thread_scope(customer["customer_id"], body.thread_id)
    clean_msg = body.message.strip()
    if not clean_msg:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Message cannot be empty.")

    _ensure_agent_imports()
    graph = await agent_runtime.get_graph()
    config = build_run_config(customer, body.thread_id)
    save_chat_message(customer["customer_id"], body.thread_id, "user", clean_msg)
    final_text, pending = await run_agent_turn(graph, clean_msg, config)

    if final_text is not None and final_text.strip():
        save_chat_message(customer["customer_id"], body.thread_id, "assistant", final_text)

    return {
        "thread_id": body.thread_id,
        "reply": final_text,
        "pending_actions": _serialize(pending),
    }


@app.post("/api/chat/approve")
async def approve_chat_action(
    body: ChatApprovalRequest,
    customer: dict[str, Any] = Depends(get_current_customer),
) -> dict[str, Any]:
    _assert_thread_scope(customer["customer_id"], body.thread_id)
    _ensure_agent_imports()
    graph = await agent_runtime.get_graph()
    config = build_run_config(customer, body.thread_id)
    decision = "y" if body.approved else "n"
    final_text, next_pending = await resume_agent_turn(graph, decision, config)

    if final_text is not None and final_text.strip():
        save_chat_message(customer["customer_id"], body.thread_id, "assistant", final_text)

    return {
        "thread_id": body.thread_id,
        "reply": final_text,
        "pending_actions": _serialize(next_pending),
    }


# ---------- Super Admin ----------

@app.get("/api/admin/overview")
def admin_overview(_admin: dict[str, Any] = Depends(require_admin)) -> dict[str, Any]:
    sync_order_statuses()
    orders = get_all_orders()
    products = list_products()
    tickets = get_all_tickets()
    refunds = get_refund_logs(limit=100)
    emails = get_email_logs(limit=100)

    revenue = sum(
        float(o["amount"]) for o in orders if o["status"] not in ("CANCELLED", "RETURN_INITIATED")
    )
    open_tickets = sum(1 for t in tickets if t["status"] == "OPEN")
    return _serialize(
        {
            "kpis": {
                "total_orders": len(orders),
                "revenue": round(revenue, 2),
                "open_tickets": open_tickets,
                "active_products": len(products),
                "low_stock_count": sum(1 for p in products if int(p["stock_quantity"]) <= 10),
            },
            "orders": orders,
            "products": products,
            "tickets": tickets,
            "refunds": refunds,
            "emails": emails,
        }
    )


@app.patch("/api/admin/orders/{order_id}/status")
def admin_set_order_status(
    order_id: str,
    body: AdminOrderStatusRequest,
    _admin: dict[str, Any] = Depends(require_admin),
) -> dict[str, Any]:
    try:
        result = admin_update_order_status(
            order_id=order_id,
            new_status=body.status,
            location=body.location,
            details=body.details,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return _serialize(result)


@app.post("/api/admin/tickets/{ticket_id}/resolve")
def admin_resolve_ticket(
    ticket_id: str,
    _admin: dict[str, Any] = Depends(require_admin),
) -> dict[str, str]:
    try:
        msg = resolve_ticket(ticket_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return {"message": msg}
