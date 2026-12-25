from cosmos_db import save_order, get_all_orders

order_id = save_order(
    "Test Customer",
    [
        {
            "name": "Veg Burger",
            "quantity": 2,
            "price": 50
        }
    ],
    100
)

print("Order saved:", order_id)

print("\nAll orders:")

for order in get_all_orders():
    print(order)