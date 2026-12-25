import os
import re
import tempfile
import hmac
from functools import wraps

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
    get_customer_by_email
)

load_dotenv()

app = Flask(__name__)

# ==========================================
# CONFIGURATION
# ==========================================

app.secret_key = os.getenv("FLASK_SECRET_KEY")

if not app.secret_key:
    raise RuntimeError("FLASK_SECRET_KEY is missing from .env")

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=False
)

ADMIN_USERNAME = os.getenv("ADMIN_USERNAME")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")

SARVAM_API_KEY = os.getenv("SARVAM_API_KEY")


# ==========================================
# MENU
# ==========================================

MENU = {
    "Masala Dosa": 50,
    "Veg Burger": 40,
    "Veg Sandwich": 40,
    "Cold Coffee": 35
}


# ==========================================
# VOICE ORDERING
# ==========================================

ALIASES = {
    "Masala Dosa": [
        "masala dosa",
        "dosa"
    ],

    "Veg Burger": [
        "veg burger",
        "vegetable burger",
        "burger"
    ],

    "Veg Sandwich": [
        "veg sandwich",
        "vegetable sandwich",
        "sandwich"
    ],

    "Cold Coffee": [
        "cold coffee",
        "coffee"
    ]
}


QUANTITIES = {
    "one": 1,
    "a": 1,
    "an": 1,
    "ek": 1,
    "two": 2,
    "do": 2,
    "three": 3,
    "teen": 3,
    "four": 4,
    "char": 4,
    "five": 5,
    "paanch": 5
}


def recognize_order(transcript):

    transcript = transcript.lower()

    detected_items = []

    for item, aliases in ALIASES.items():

        for alias in aliases:

            pattern = r"\b" + re.escape(alias) + r"\b"

            match = re.search(pattern, transcript)

            if match:

                before_text = transcript[:match.start()].strip()

                quantity = 1
                words = before_text.split()

                if words:

                    last_word = words[-1]

                    if last_word.isdigit():
                        quantity = int(last_word)

                    elif last_word in QUANTITIES:
                        quantity = QUANTITIES[last_word]

                quantity = max(1, min(quantity, 10))

                detected_items.append({
                    "name": item,
                    "quantity": quantity,
                    "price": MENU[item]
                })

                break

    return detected_items


# ==========================================
# AUTHENTICATION DECORATORS
# ==========================================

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


# ==========================================
# COMMON LOGIN PAGE
# ==========================================

@app.route("/login", methods=["GET", "POST"])
def login():

    if session.get("role") == "admin":
        return redirect(url_for("admin_dashboard"))

    if session.get("role") == "customer":
        return redirect(url_for("home"))

    if request.method == "POST":

        identity = request.form.get(
            "email", ""
        ).strip()

        password = request.form.get(
            "password", ""
        )

        # ADMIN LOGIN

        if (
            ADMIN_USERNAME
            and ADMIN_PASSWORD
            and hmac.compare_digest(identity, ADMIN_USERNAME)
            and hmac.compare_digest(password, ADMIN_PASSWORD)
        ):

            session.clear()

            session["role"] = "admin"
            session["admin_logged_in"] = True

            return redirect(url_for("admin_dashboard"))

        # CUSTOMER LOGIN

        email = identity.lower()

        customer = get_customer_by_email(email)

        if customer:

            if check_password_hash(
                customer.get("passwordHash", ""),
                password
            ):

                session.clear()

                session["role"] = "customer"
                session["customer_email"] = email
                session["customer_name"] = customer["name"]

                return redirect(url_for("home"))

        return render_template(
            "login.html",
            error="Invalid email/username or password."
        )

    return render_template("login.html")


# ==========================================
# CUSTOMER REGISTRATION
# ==========================================

@app.route("/register", methods=["GET", "POST"])
def register():

    if session.get("role") == "customer":
        return redirect(url_for("home"))

    if session.get("role") == "admin":
        return redirect(url_for("admin_dashboard"))

    if request.method == "POST":

        name = request.form.get("name", "").strip()

        email = request.form.get(
            "email", ""
        ).strip().lower()

        password = request.form.get("password", "")

        confirm_password = request.form.get(
            "confirm_password", ""
        )

        if not name or not email or not password:

            return render_template(
                "register.html",
                error="All fields are required."
            )

        if len(name) > 100:

            return render_template(
                "register.html",
                error="Name is too long."
            )

        if not re.fullmatch(
            r"[^@\s]+@[^@\s]+\.[^@\s]+",
            email
        ):

            return render_template(
                "register.html",
                error="Please enter a valid email address."
            )

        if len(password) < 8:

            return render_template(
                "register.html",
                error="Password must contain at least 8 characters."
            )

        if password != confirm_password:

            return render_template(
                "register.html",
                error="Passwords do not match."
            )

        existing_customer = get_customer_by_email(email)

        if existing_customer:

            return render_template(
                "register.html",
                error="An account with this email already exists."
            )

        password_hash = generate_password_hash(password)

        try:

            create_customer(
                name,
                email,
                password_hash
            )

            return redirect(url_for("login"))

        except Exception as e:

            print("Registration error:", repr(e))

            return render_template(
                "register.html",
                error="Registration failed. Please try again."
            )

    return render_template("register.html")


# ==========================================
# LOGOUT
# ==========================================

@app.route("/logout")
def logout():

    session.clear()

    return redirect(url_for("login"))


# ==========================================
# CUSTOMER WEBSITE
# ==========================================

@app.route("/")
def home():

    return render_template(
        "index.html",
        menu=MENU,
        customer_name=session.get("customer_name"),
        logged_in=session.get("role") == "customer"
    )


# ==========================================
# VOICE ORDER API
# ==========================================

@app.route("/api/voice", methods=["POST"])
@customer_required
def voice_order():

    if not SARVAM_API_KEY:

        return jsonify({
            "error": "Sarvam API key is missing."
        }), 500

    if "audio" not in request.files:

        return jsonify({
            "error": "No audio file received."
        }), 400

    audio = request.files["audio"]

    if not audio.filename:

        return jsonify({
            "error": "Empty audio file."
        }), 400

    temp_path = None

    try:

        with tempfile.NamedTemporaryFile(
            delete=False,
            suffix=".webm"
        ) as temp_audio:

            audio.save(temp_audio.name)
            temp_path = temp_audio.name

        client = SarvamAI(
            api_subscription_key=SARVAM_API_KEY
        )

        with open(temp_path, "rb") as audio_file:

            response = client.speech_to_text.transcribe(
                file=audio_file,
                model="saaras:v4",
                mode="transcribe"
            )

        transcript = response.transcript

        items = recognize_order(transcript)

        if not items:

            return jsonify({
                "transcript": transcript,
                "items": [],
                "message": "No menu items recognized. Please try again."
            })

        return jsonify({
            "transcript": transcript,
            "items": items,
            "message": "Order recognized successfully."
        })

    except Exception as e:

        print("Voice ordering error:", repr(e))

        return jsonify({
            "error": "Voice processing failed. Please try again."
        }), 500

    finally:

        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


# ==========================================
# PLACE CUSTOMER ORDER
# ==========================================

@app.route("/api/order", methods=["POST"])
@customer_required
def place_order():

    try:

        data = request.get_json(silent=True) or {}

        customer_name = session.get("customer_name")

        items = data.get("items", [])

        if not isinstance(items, list) or not items:

            return jsonify({
                "error": "Your cart is empty."
            }), 400

        if len(items) > 50:

            return jsonify({
                "error": "Too many items."
            }), 400

        item_details = []
        total = 0

        for item in items:

            if isinstance(item, str):

                name = item.strip()
                quantity = 1

            elif isinstance(item, dict):

                name = item.get("name")
                quantity = item.get("quantity", 1)

            else:

                return jsonify({
                    "error": "Invalid cart item format."
                }), 400

            if name not in MENU:

                return jsonify({
                    "error": "Invalid menu item."
                }), 400

            try:

                quantity = int(quantity)

            except (TypeError, ValueError):

                return jsonify({
                    "error": "Invalid item quantity."
                }), 400

            if quantity < 1 or quantity > 10:

                return jsonify({
                    "error": "Quantity must be between 1 and 10."
                }), 400

            price = MENU[name]

            item_details.append({
                "name": name,
                "quantity": quantity,
                "price": price
            })

            total += price * quantity

        order_id = save_order(
            customer_name,
            item_details,
            total
        )

        return jsonify({
            "success": True,
            "order_id": order_id,
            "customer_name": customer_name,
            "items": item_details,
            "total": total,
            "status": "Received"
        }), 201

    except Exception as e:

        print("Order error:", repr(e))

        return jsonify({
            "error": "Unable to place order. Please try again."
        }), 500


# ==========================================
# CUSTOMER ORDER TRACKING PAGE
# ==========================================

@app.route("/track-order")
def track_order_page():

    return render_template("track_order.html")


# ==========================================
# CUSTOMER ORDER TRACKING API
# ==========================================

@app.route("/api/track-order/<order_id>")
def track_order_api(order_id):

    order_id = order_id.strip().upper()

    try:

        order = get_order_by_id(order_id)

        if not order:

            return jsonify({
                "success": False,
                "message": "Order not found. Please check your Order ID."
            }), 404

        return jsonify({
            "success": True,
            "order": {
                "orderId": order.get("orderId"),
                "customerName": order.get("customerName"),
                "items": order.get("items", []),
                "total": order.get("total"),
                "status": order.get("status"),
                "createdAt": order.get("createdAt")
            }
        }), 200

    except Exception as e:

        print("Tracking API error:", repr(e))

        return jsonify({
            "success": False,
            "message": "Unable to retrieve order details."
        }), 500


# ==========================================
# ADMIN DASHBOARD
# ==========================================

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

        print("Dashboard error:", repr(e))

        return "Unable to load orders. Check your Cosmos DB connection.", 500


# ==========================================
# UPDATE ORDER STATUS
# ==========================================

@app.route(
    "/admin/orders/<order_id>/status",
    methods=["POST"]
)
@admin_required
def change_order_status(order_id):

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

        return "Invalid order status.", 400

    try:

        update_order_status(
            order_id,
            new_status
        )

        return redirect(url_for("admin_dashboard"))

    except Exception as e:

        print("Status update error:", repr(e))

        return "Unable to update order status.", 500


# ==========================================
# ADMIN LOGOUT COMPATIBILITY
# ==========================================

@app.route("/admin/logout")
@admin_required
def admin_logout():

    session.clear()

    return redirect(url_for("login"))


# ==========================================
# PROTECTED ADMIN ORDERS API
# ==========================================

@app.route("/api/orders")
@admin_required
def all_orders():

    try:

        return jsonify(get_all_orders())

    except Exception as e:

        print("Orders API error:", repr(e))

        return jsonify({
            "error": "Unable to retrieve orders."
        }), 500


# ==========================================
# RUN APPLICATION
# ==========================================

if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", "5000")),
        debug=False
    )
