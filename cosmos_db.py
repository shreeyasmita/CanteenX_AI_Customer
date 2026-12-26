import os
from uuid import uuid4
from datetime import datetime, timezone

from dotenv import load_dotenv
from azure.cosmos import CosmosClient

load_dotenv()

# ==========================================
# COSMOS DB CONNECTION
# ==========================================

client = CosmosClient(
    os.getenv("COSMOS_ENDPOINT"),
    credential=os.getenv("COSMOS_KEY")
)

database = client.get_database_client("CanteenXDB")

# Reuse existing Orders container
container = database.get_container_client("Orders")


# ==========================================
# CUSTOMER AUTHENTICATION
# ==========================================

def create_customer(name, email, password_hash):

    email = email.strip().lower()

    customer = {
        "id": email,
        "orderId": email,
        "recordType": "customer",
        "email": email,
        "name": name.strip(),
        "passwordHash": password_hash,
        "role": "customer",
        "createdAt": datetime.now(timezone.utc).isoformat()
    }

    container.create_item(body=customer)

    return customer


def get_customer_by_email(email):

    email = email.strip().lower()

    try:

        customer = container.read_item(
            item=email,
            partition_key=email
        )

        if customer.get("recordType") != "customer":
            return None

        return customer

    except Exception as e:

        from azure.cosmos.exceptions import CosmosResourceNotFoundError

        if isinstance(e, CosmosResourceNotFoundError):
            return None

        raise


# ==========================================
# SAVE CUSTOMER ORDER
# ==========================================

def save_order(customer_name, items, total, customer_email=None):

    order_id = "CX" + uuid4().hex[:8].upper()

    order = {
        "id": order_id,
        "orderId": order_id,
        "recordType": "order",
        "customerName": customer_name,
        "customerEmail": customer_email.lower() if customer_email else None,
        "items": items,
        "total": float(total),
        "status": "Received",
        "createdAt": datetime.now(timezone.utc).isoformat()
    }

    container.create_item(body=order)

    return order_id


# ==========================================
# GET ALL ORDERS FOR ADMIN
# ==========================================

def get_all_orders():

    query = """
    SELECT * FROM c
    WHERE NOT IS_DEFINED(c.recordType)
       OR c.recordType = 'order'
    ORDER BY c.createdAt DESC
    """

    return list(
        container.query_items(
            query=query,
            enable_cross_partition_query=True
        )
    )


# ==========================================
# GET ORDERS FOR ONE CUSTOMER
# ==========================================

def get_customer_orders(customer_email):

    query = """
    SELECT * FROM c
    WHERE c.recordType = 'order'
    AND c.customerEmail = @email
    ORDER BY c.createdAt DESC
    """

    parameters = [
        {
            "name": "@email",
            "value": customer_email.lower()
        }
    ]

    return list(
        container.query_items(
            query=query,
            parameters=parameters,
            enable_cross_partition_query=True
        )
    )


# ==========================================
# UPDATE ORDER STATUS
# ==========================================

def update_order_status(order_id, new_status):

    allowed_statuses = [
        "Received",
        "Accepted",
        "Preparing",
        "Ready",
        "Delivered",
        "Rejected"
    ]

    if new_status not in allowed_statuses:
        raise ValueError("Invalid order status")

    order = container.read_item(
        item=order_id,
        partition_key=order_id
    )

    if order.get("recordType") == "customer":
        raise ValueError("Invalid order")

    order["status"] = new_status

    container.replace_item(
        item=order_id,
        body=order
    )

    return order


# ==========================================
# GET ORDER BY ID
# ==========================================

def get_order_by_id(order_id):

    try:

        order = container.read_item(
            item=order_id,
            partition_key=order_id
        )

        if order.get("recordType") == "customer":
            return None

        return order

    except Exception as e:

        from azure.cosmos.exceptions import CosmosResourceNotFoundError

        if isinstance(e, CosmosResourceNotFoundError):
            return None

        raise