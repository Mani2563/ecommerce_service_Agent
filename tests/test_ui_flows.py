import os
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.api.server import app


@pytest.mark.integration
def test_health_and_catalog_endpoints() -> None:
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        meta = client.get("/api/catalog/meta")
        assert meta.status_code == 200
        meta_body = meta.json()
        assert "All" in meta_body["categories"]
        assert meta_body["max_price"] >= meta_body["min_price"]

        all_products = client.get("/api/catalog/products")
        assert all_products.status_code == 200
        assert len(all_products.json()) >= 1

        filtered = client.get("/api/catalog/products", params={"search": "Mouse"})
        assert filtered.status_code == 200
        assert any("Mouse" in p["name"] for p in filtered.json())

        empty = client.get(
            "/api/catalog/products", params={"search": "zzzz-no-such-product"}
        )
        assert empty.status_code == 200
        assert empty.json() == []


@pytest.mark.integration
def test_auth_checkout_validation_and_admin_endpoints(temp_customer) -> None:
    customer, password, _email = temp_customer
    admin_pw = os.getenv("ADMIN_PASSWORD", "admin123")

    with TestClient(app) as client:
        # Bad customer password rejected
        bad_login = client.post(
            "/api/auth/login",
            json={"identifier": customer["username"], "password": "WrongPassword1!"},
        )
        assert bad_login.status_code == 401

        # Valid customer login
        login = client.post(
            "/api/auth/login",
            json={"identifier": customer["username"], "password": password},
        )
        assert login.status_code == 200
        token = login.json()["token"]
        cust_headers = {"Authorization": f"Bearer {token}"}

        # Checkout rejects quantity exceeding available stock
        over_qty = client.post(
            "/api/orders/checkout",
            headers=cust_headers,
            json={
                "items": [{"product_id": "PROD_03", "quantity": 1000}],
                "shipping_address": "Flat 402, Madhapur, Hyderabad 500081",
                "payment_amount": 2000000,
            },
        )
        assert over_qty.status_code == 400
        assert "only 50" in over_qty.json()["detail"].lower()

        # Customer cannot access Super Admin overview
        forbidden_admin = client.get("/api/admin/overview", headers=cust_headers)
        assert forbidden_admin.status_code == 403

        # Wrong admin password rejected
        bad_admin = client.post(
            "/api/auth/admin/login", json={"password": f"{admin_pw}_wrong"}
        )
        assert bad_admin.status_code == 401

        # Valid admin login + overview
        admin_login = client.post("/api/auth/admin/login", json={"password": admin_pw})
        assert admin_login.status_code == 200
        admin_headers = {"Authorization": f"Bearer {admin_login.json()['token']}"}

        overview = client.get("/api/admin/overview", headers=admin_headers)
        assert overview.status_code == 200
        body = overview.json()
        for key in ("kpis", "orders", "products", "tickets", "refunds", "emails"):
            assert key in body


@pytest.mark.integration
def test_chat_endpoint_with_mocked_groq_and_thread_scope(temp_customer) -> None:
    customer, password, _email = temp_customer

    with TestClient(app) as client:
        login = client.post(
            "/api/auth/login",
            json={"identifier": customer["username"], "password": password},
        )
        headers = {"Authorization": f"Bearer {login.json()['token']}"}

        session_res = client.post("/api/chat/sessions", headers=headers)
        assert session_res.status_code == 201
        tid = session_res.json()["thread_id"]

        # Cross-customer thread access must be blocked
        spoofed = client.get("/api/chat/sessions/session_CUST_999_other", headers=headers)
        assert spoofed.status_code == 403

        mock_turn = AsyncMock(
            return_value=("Your latest order ORD_1001 is out for delivery.", [])
        )
        with (
            patch("app.api.server.agent_runtime.get_graph", AsyncMock(return_value=object())),
            patch("app.api.server.run_agent_turn", mock_turn),
        ):
            msg_res = client.post(
                "/api/chat/message",
                headers=headers,
                json={"thread_id": tid, "message": "Where is my order?"},
            )

        assert msg_res.status_code == 200
        body = msg_res.json()
        assert body["reply"] == "Your latest order ORD_1001 is out for delivery."
        assert body["pending_actions"] == []
        mock_turn.assert_awaited_once()
