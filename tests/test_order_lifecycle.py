import uuid

import pytest

from app.database.connection import get_connection
from app.database.repositories.catalog_repo import (
    list_products,
    place_cart_order,
)
from app.database.repositories.orders_repo import admin_update_order_status
from app.mcp_servers.orders_mcp import (
    cancel_order,
    get_order_details,
    request_refund_or_replacement,
    track_shipment,
    update_address,
)
from app.mcp_servers.support_mcp import create_support_ticket
from app.security.authentication import (
    authenticate_customer,
    signup_customer,
)


def _get_product_stock(product_id: str) -> int:
    products = list_products()
    prod = next(p for p in products if p["product_id"] == product_id)
    return int(prod["stock_quantity"])


@pytest.mark.integration
def test_signup_order_stock_cancel_shipping_delivered_return_and_idor() -> None:
    tag = uuid.uuid4().hex[:6].upper()
    user1 = f"TestU{tag}A"
    user2 = f"TestU{tag}B"
    phone1 = f"91{int(tag[:6], 16) % 90000000 + 10000000}"
    phone2 = f"92{int(tag[:6], 16) % 90000000 + 10000000}"
    email1 = f"testu{tag.lower()}a@example.com"
    email2 = f"testu{tag.lower()}b@example.com"
    address = "Flat 402, Madhapur, Hyderabad 500081"

    created_customer_ids: list[str] = []
    created_order_ids: list[str] = []
    target_product_id = "PROD_05"
    orig_stock = _get_product_stock(target_product_id)

    try:
        # 1. Signup validation & account creation + password authentication
        with pytest.raises(ValueError):
            signup_customer("bad_user!", phone1, "Shop@1234", email1, address)

        cust1 = signup_customer(user1, phone1, "Shop@1234", email1, address)
        cust2 = signup_customer(user2, phone2, "Shop@5678", email2, address)
        cid1 = cust1["customer_id"]
        cid2 = cust2["customer_id"]
        created_customer_ids.extend([cid1, cid2])

        with pytest.raises(ValueError):
            signup_customer(user1, "9888877776", "Shop@1234", "other@example.com", address)

        bad_auth, err_msg = authenticate_customer(user1, "Wrong@999")
        assert bad_auth is None
        assert "Incorrect password" in (err_msg or "")

        good_auth, err_msg = authenticate_customer(user1, "Shop@1234")
        assert good_auth is not None
        assert err_msg is None

        prod = next(p for p in list_products() if p["product_id"] == target_product_id)
        cart_item = {
            "product_id": prod["product_id"],
            "name": prod["name"],
            "category": prod["category"],
            "price": float(prod["price"]),
            "quantity": 2,
            "stock_quantity": orig_stock,
        }

        # 2. Checkout validation (wrong payment + insufficient stock must not mutate stock)
        with pytest.raises(ValueError):
            place_cart_order(cid1, [cart_item], address, payment_amount=1.0)
        assert _get_product_stock(target_product_id) == orig_stock

        over_qty_item = {**cart_item, "quantity": orig_stock + 5}
        with pytest.raises(ValueError):
            place_cart_order(
                cid1,
                [over_qty_item],
                address,
                payment_amount=float(prod["price"]) * (orig_stock + 5),
            )
        assert _get_product_stock(target_product_id) == orig_stock

        # 3. Order placed -> stock decreases; cancel while PLACED -> stock restored
        placed_1 = place_cart_order(
            cid1, [cart_item], address, payment_amount=float(prod["price"]) * 2
        )
        oid_1 = placed_1["order_ids"][0]
        created_order_ids.append(oid_1)
        assert _get_product_stock(target_product_id) == orig_stock - 2

        cancel_msg = cancel_order(cid1, oid_1, "Ordered wrong color")
        assert "has been cancelled" in cancel_msg
        assert _get_product_stock(target_product_id) == orig_stock

        # 4. Second order: IDOR, SHIPPED/OFD cancel blocks, DELIVERED return
        placed_2 = place_cart_order(
            cid1, [cart_item], address, payment_amount=float(prod["price"]) * 2
        )
        oid_2 = placed_2["order_ids"][0]
        created_order_ids.append(oid_2)
        assert _get_product_stock(target_product_id) == orig_stock - 2

        assert track_shipment(cid2, oid_2) == "Order not found for your account."
        assert (
            cancel_order(cid2, oid_2, "Unauthorized cancel")
            == "Order not found for your account."
        )
        assert (
            update_address(cid2, oid_2, "Attacker Street 100, Hyderabad")
            == "Order not found for your account."
        )
        assert (
            create_support_ticket(cid2, "Escalating someone else order", order_id=oid_2)
            == "Order not found for your account."
        )

        admin_update_order_status(oid_2, "SHIPPED")
        shipped_block = cancel_order(cid1, oid_2, "Cancel after shipped")
        assert "Cancellation blocked" in shipped_block
        assert "SHIPPED" in shipped_block
        assert _get_product_stock(target_product_id) == orig_stock - 2

        admin_update_order_status(oid_2, "OUT_FOR_DELIVERY")
        ofd_block = cancel_order(cid1, oid_2, "Cancel during OFD")
        assert "Cancellation blocked" in ofd_block
        assert "OUT_FOR_DELIVERY" in ofd_block
        assert _get_product_stock(target_product_id) == orig_stock - 2

        refund_too_early = request_refund_or_replacement(
            cid1, oid_2, "REFUND", "Still in transit"
        )
        assert "only available for delivered orders" in refund_too_early

        # 5. Delivered -> cancel blocked; refund initiates return & restores stock once
        admin_update_order_status(oid_2, "DELIVERED")
        delivered_block = cancel_order(cid1, oid_2, "Cancel after delivery")
        assert "DELIVERED" in delivered_block

        refund_ok = request_refund_or_replacement(
            cid1, oid_2, "REFUND", "Defective scroll wheel"
        )
        assert "REFUND initiated" in refund_ok
        assert _get_product_stock(target_product_id) == orig_stock

        refund_dup = request_refund_or_replacement(
            cid1, oid_2, "REFUND", "Duplicate refund request"
        )
        assert "already exists" in refund_dup
        assert _get_product_stock(target_product_id) == orig_stock

        latest_summary = get_order_details(cid1)
        assert oid_2 in latest_summary
        assert prod["name"] in latest_summary
        assert "Not returnable" in latest_summary

        specific_summary = get_order_details(cid1, oid_1)
        assert oid_1 in specific_summary
        assert "CANCELLED" in specific_summary

        assert get_order_details(cid2, oid_2) == "Order not found for your account."
    finally:
        conn = get_connection()
        try:
            with conn.cursor() as cursor:
                if created_order_ids:
                    placeholders = ", ".join(["%s"] * len(created_order_ids))
                    cursor.execute(
                        f"DELETE FROM returns_refunds WHERE order_id IN ({placeholders})",
                        tuple(created_order_ids),
                    )
                    cursor.execute(
                        f"DELETE FROM support_tickets WHERE order_id IN ({placeholders})",
                        tuple(created_order_ids),
                    )
                    cursor.execute(
                        f"DELETE FROM shipment_events WHERE order_id IN ({placeholders})",
                        tuple(created_order_ids),
                    )
                    cursor.execute(
                        f"DELETE FROM orders WHERE order_id IN ({placeholders})",
                        tuple(created_order_ids),
                    )
                if created_customer_ids:
                    c_placeholders = ", ".join(["%s"] * len(created_customer_ids))
                    cursor.execute(
                        "DELETE FROM email_notifications WHERE customer_email IN (%s, %s)",
                        (email1, email2),
                    )
                    cursor.execute(
                        f"DELETE FROM customers WHERE customer_id IN ({c_placeholders})",
                        tuple(created_customer_ids),
                    )
                cursor.execute(
                    "UPDATE products SET stock_quantity = %s WHERE product_id = %s",
                    (orig_stock, target_product_id),
                )
            conn.commit()
        finally:
            conn.close()
