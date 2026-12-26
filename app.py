import os
import re
import tempfile
import hmac

from functools import wraps
from datetime import datetime, timezone

from flask import (
    Flask,
    render_template,
    request,
    jsonify,
    session,
    redirect,
    url_for
)

from dotenv import load_dotenv
from sarvamai import SarvamAI

from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)

from cosmos_db import (
    save_order,
    get_all_orders,
    update_order_status,
    get_order_by_id,
    create_customer,
    get_customer_by_email,
    get_customer_orders
)


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

load_dotenv()

app = Flask(__name__)

app.secret_key = os.getenv("FLASK_SECRET_KEY")

if not app.secret_key:
    raise RuntimeError("FLASK_SECRET_KEY is missing from .env")

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE", "False").lower() == "true"
)

ADMIN_USERNAME = os.getenv("ADMIN_USERNAME")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")

SARVAM_API_KEY = os.getenv("SARVAM_API_KEY")

if not SARVAM_API_KEY:
    print("WARNING: SARVAM_API_KEY is missing. Voice ordering will not work.")

sarvam_client = (
    SarvamAI(api_subscription_key=SARVAM_API_KEY)
    if SARVAM_API_KEY else None
)


# --------------------------------------------------
# MENU
# --------------------------------------------------

MENU = [
    {
        "name": "Masala Dosa",
        "price": 50
    },
    {
        "name": "Veg Burger",
        "price": 40
    },
    {
        "name": "Veg Sandwich",
        "price": 40
    },
    {
        "name": "Cold Coffee",
        "price": 35
    }
]


MENU_PRICES = {
    item["name"]: item["price"]
    for item in MENU
}


# --------------------------------------------------
# VOICE ORDERING CONFIGURATION
# --------------------------------------------------

MENU_ALIASES = {
    "masala dosa": "Masala Dosa",
    "dosa": "Masala Dosa",
    "burger": "Veg Burger",
    "veg burger": "Veg Burger",
    "vegetable burger": "Veg Burger",
    "sandwich": "Veg Sandwich",
    "veg sandwich": "Veg Sandwich",
    "vegetable sandwich": "Veg Sandwich",
    "cold coffee": "Cold Coffee",
    "coffee": "Cold Coffee"
}

QUANTITIES = {
    "one": 1,
    "a": 1,
    "an": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "1": 1,
    "2": 2,
    "3": 3,
    "4": 4,
    "5": 5,
    "6": 6
}


def recognize_order(text):

    text = text.lower()

    recognized_items = []

    for alias, item_name in MENU_ALIASES.items():

        pattern = (
            r"\b("
            + r"|".join(QUANTITIES.keys())
            + r")\s+"
            + re.escape(alias)
            + r"\b"
        )

        matches = re.findall(pattern, text)

        for quantity_word in matches:

            quantity = QUANTITIES.get(quantity_word, 1)

            recognized_items.append({
                "name": item_name,
                "quantity": quantity
            })

        # Handle an item mentioned without a quantity.
        if re.search(r"\b" + re.escape(alias) + r"\b", text):

            already_found = any(
                item["name"] == item_name
                for item in recognized_items
            )

            if not already_found:

                recognized_items.append({
                    "name": item_name,
                    "quantity": 1
                })

    # Combine duplicate items.
    combined_items = {}

    for item in recognized_items:

        name = item["name"]

        if name in combined_items:
            combined_items[name] += item["quantity"]
        else:
            combined_items[name] = item["quantity"]

    return [
        {
            "name": name,
            "quantity": quantity
        }
        for name, quantity in combined_items.items()
    ]


# --------------------------------------------------
# AUTHENTICATION DECORATORS
# --------------------------------------------------

def customer_required(func):

    @wraps(func)
    def wrapper(*args, **kwargs):

        if session.get("role") != "customer":

            return jsonify({
                "error": "Please log in as a customer first."
            }), 401

        return func(*args, **kwargs)

    return wrapper


def admin_required(func):

    @wraps(func)
    def wrapper(*args, **kwargs):

        if session.get("role") != "admin":

            return redirect(url_for("login"))

        return func(*args, **kwargs)

    return wrapper


# --------------------------------------------------
# LOGIN
# --------------------------------------------------

@app.route("/login", methods=["GET", "POST"])
def login():

    if session.get("role") == "admin":
        return redirect(url_for("admin_dashboard"))

    if session.get("role") == "customer":
        return redirect(url_for("home"))

    error = None

    if request.method == "POST":

        identity = request.form.get("email", "").strip()
        password = request.form.get("password", "")

        if not identity or not password:

            error = "Please enter your email/username and password."

        # Admin login.
        elif (
            ADMIN_USERNAME
            and ADMIN_PASSWORD
            and hmac.compare_digest(identity, ADMIN_USERNAME)
            and hmac.compare_digest(password, ADMIN_PASSWORD)
        ):

            session.clear()

            session["role"] = "admin"
            session["admin_logged_in"] = True

            return redirect(url_for("admin_dashboard"))

        else:

            # Customer login.
            try:

                customer = get_customer_by_email(identity.lower())

                if (
                    customer
                    and check_password_hash(
                        customer["passwordHash"],
                        password
                    )
                ):

                    session.clear()

                    session["role"] = "customer"
                    session["customer_email"] = customer["email"]
                    session["customer_name"] = customer["name"]

                    return redirect(url_for("home"))

                error = "Invalid email/username or password."

            except Exception as e:

                print("Login error:", str(e))

                error = "Unable to connect to the database. Please try again."

    return render_template(
        "login.html",
        error=error
    )


# --------------------------------------------------
# CUSTOMER REGISTRATION
# --------------------------------------------------

@app.route("/register", methods=["GET", "POST"])
def register():

    if session.get("role") == "admin":
        return redirect(url_for("admin_dashboard"))

    if session.get("role") == "customer":
        return redirect(url_for("home"))

    error = None

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not name or not email or not password or not confirm_password:

            error = "Please fill in all fields."

        elif len(name) > 100:

            error = "Name cannot exceed 100 characters."

        elif not re.match(
            r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$",
            email
        ):

            error = "Please enter a valid email address."

        elif len(password) < 8:

            error = "Password must contain at least 8 characters."

        elif password != confirm_password:

            error = "Passwords do not match."

        else:

            try:

                existing_customer = get_customer_by_email(email)

                if existing_customer:

                    error = "An account with this email already exists."

                else:

                    password_hash = generate_password_hash(password)

                    create_customer(
                        name,
                        email,
                        password_hash
                    )

                    return redirect(
                        url_for("login", registered="success")
                    )

            except Exception as e:

                print("Registration error:", str(e))

                error = (
                    "Registration failed. Please check your connection "
                    "and try again."
                )

    return render_template(
        "register.html",
        error=error
    )


# --------------------------------------------------
# LOGOUT
# --------------------------------------------------

@app.route("/logout")
def logout():

    session.clear()

    return redirect(url_for("login"))


# --------------------------------------------------
# CUSTOMER HOMEPAGE
# --------------------------------------------------

@app.route("/")
def home():

    if session.get("role") == "admin":

        return redirect(url_for("admin_dashboard"))

    if session.get("role") != "customer":

        return redirect(url_for("login"))

    return render_template(
        "index.html",
        menu=MENU,
        customer_name=session.get("customer_name"),
        logged_in=True
    )


# --------------------------------------------------
# VOICE ORDERING API
# --------------------------------------------------

@app.route("/api/voice", methods=["POST"])
@customer_required
def voice_order():

    if not sarvam_client:

        return jsonify({
            "error": "Voice ordering is currently unavailable."
        }), 503

    if "audio" not in request.files:

        return jsonify({
            "error": "No audio file received."
        }), 400

    audio = request.files["audio"]

    if not audio.filename:

        return jsonify({
            "error": "Invalid audio file."
        }), 400

    temporary_path = None

    try:

        suffix = os.path.splitext(audio.filename)[1] or ".webm"

        with tempfile.NamedTemporaryFile(
            delete=False,
            suffix=suffix
        ) as temp_file:

            audio.save(temp_file.name)
            temporary_path = temp_file.name

        with open(temporary_path, "rb") as audio_file:

            response = sarvam_client.speech_to_text.transcribe(
                file=audio_file,
                model="saaras:v4"
            )

        transcript = response.transcript

        items = recognize_order(transcript)

        if not items:

            return jsonify({
                "success": False,
                "transcript": transcript,
                "error": "No menu items were recognized."
            }), 200

        return jsonify({
            "success": True,
            "transcript": transcript,
            "items": items
        })

    except Exception as e:

        print("Voice ordering error:", str(e))

        return jsonify({
            "error": "Unable to process your voice order."
        }), 500

    finally:

        if temporary_path and os.path.exists(temporary_path):

            os.remove(temporary_path)


# --------------------------------------------------
# PLACE ORDER API
# --------------------------------------------------

@app.route("/api/order", methods=["POST"])
@customer_required
def place_order():

    data = request.get_json(silent=True)

    if not data:

        return jsonify({
            "error": "Invalid order request."
        }), 400

    items = data.get("items", [])

    if not isinstance(items, list) or not items:

        return jsonify({
            "error": "Your cart is empty."
        }), 400

    if len(items) > 50:

        return jsonify({
            "error": "Too many items in one order."
        }), 400

    item_details = []
    total = 0

    try:

        for item in items:

            if not isinstance(item, dict):

                return jsonify({
                    "error": "Invalid item information."
                }), 400

            name = item.get("name")
            quantity = item.get("quantity")

            if name not in MENU_PRICES:

                return jsonify({
                    "error": "Invalid menu item: " + str(name)
                }), 400

            if (
                isinstance(quantity, bool)
                or not isinstance(quantity, int)
                or quantity < 1
                or quantity > 50
            ):

                return jsonify({
                    "error": "Invalid quantity."
                }), 400

            price = MENU_PRICES[name]

            subtotal = price * quantity

            item_details.append({
                "name": name,
                "quantity": quantity,
                "price": price,
                "subtotal": subtotal
            })

            total += subtotal

        customer_name = session.get("customer_name")
        customer_email = session.get("customer_email")

        order_id = save_order(
            customer_name,
            item_details,
            total,
            customer_email=customer_email
        )

        return jsonify({
            "success": True,
            "message": "Your order has been placed successfully!",
            "orderId": order_id,
            "items": item_details,
            "total": total,
            "status": "Received"
        })

    except Exception as e:

        print("Order placement error:", str(e))

        return jsonify({
            "error": "Unable to place your order. Please try again."
        }), 500


# --------------------------------------------------
# MY ORDERS API
# --------------------------------------------------

@app.route("/api/my-orders", methods=["GET"])
@customer_required
def my_orders():

    try:

        customer_email = session.get("customer_email")

        orders = get_customer_orders(customer_email)

        result = []

        for order in orders:

            result.append({
                "orderId": order.get("orderId"),
                "items": order.get("items", []),
                "total": order.get("total", 0),
                "status": order.get("status", "Received"),
                "createdAt": order.get("createdAt")
            })

        return jsonify({
            "success": True,
            "orders": result
        })

    except Exception as e:

        print("My orders error:", str(e))

        return jsonify({
            "error": "Unable to retrieve your orders."
        }), 500


# --------------------------------------------------
# CUSTOMER ORDER TRACKING PAGE
# --------------------------------------------------

@app.route("/track-order")
@customer_required
def track_order():

    return render_template("track_order.html")


# --------------------------------------------------
# CUSTOMER ORDER TRACKING API
# --------------------------------------------------

@app.route("/api/track-order/<order_id>", methods=["GET"])
@customer_required
def track_order_api(order_id):

    try:

        order = get_order_by_id(order_id)

        if not order:

            return jsonify({
                "error": "Order not found."
            }), 404

        # Customers can only track their own orders.
        if (
            order.get("customerEmail", "").lower()
            != session.get("customer_email", "").lower()
        ):

            return jsonify({
                "error": "You are not authorized to view this order."
            }), 403

        return jsonify({
            "success": True,
            "orderId": order.get("orderId"),
            "customerName": order.get("customerName"),
            "items": order.get("items", []),
            "total": order.get("total", 0),
            "status": order.get("status", "Received"),
            "createdAt": order.get("createdAt")
        })

    except Exception as e:

        print("Order tracking error:", str(e))

        return jsonify({
            "error": "Unable to track this order."
        }), 500


# --------------------------------------------------
# ADMIN DASHBOARD
# --------------------------------------------------

@app.route("/admin")
@admin_required
def admin_dashboard():

    try:

        orders = get_all_orders()

        return render_template(
            "admin.html",
            orders=orders
        )

    except Exception as e:

        print("Admin dashboard error:", str(e))

        return render_template(
            "admin.html",
            orders=[],
            error="Unable to load orders."
        )


# --------------------------------------------------
# ADMIN UPDATE ORDER STATUS
# --------------------------------------------------

@app.route(
    "/admin/orders/<order_id>/status",
    methods=["POST"]
)
@admin_required
def admin_update_status(order_id):

    data = request.get_json(silent=True)

    if data:

        new_status = data.get("status")

    else:

        new_status = request.form.get("status")

    allowed_statuses = [
        "Received",
        "Accepted",
        "Preparing",
        "Ready",
        "Delivered",
        "Rejected"
    ]

    if new_status not in allowed_statuses:

        return jsonify({
            "success": False,
            "error": "Invalid order status."
        }), 400

    try:

        order = update_order_status(
            order_id,
            new_status
        )

        return jsonify({
            "success": True,
            "message": "Order status updated successfully.",
            "order": {
                "orderId": order.get("orderId"),
                "status": order.get("status")
            }
        })

    except Exception as e:

        print("Status update error:", str(e))

        return jsonify({
            "success": False,
            "error": "Unable to update order status."
        }), 500


# --------------------------------------------------
# ADMIN ORDERS API
# --------------------------------------------------

@app.route("/api/orders", methods=["GET"])
@admin_required
def get_orders_api():

    try:

        orders = get_all_orders()

        return jsonify({
            "success": True,
            "orders": orders
        })

    except Exception as e:

        print("Get orders error:", str(e))

        return jsonify({
            "error": "Unable to retrieve orders."
        }), 500


# --------------------------------------------------
# ADMIN LOGOUT
# --------------------------------------------------

@app.route("/admin/logout")
@admin_required
def admin_logout():

    session.clear()

    return redirect(url_for("login"))


# --------------------------------------------------
# APPLICATION START
# --------------------------------------------------

if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", "5000")),
        debug=False
    )