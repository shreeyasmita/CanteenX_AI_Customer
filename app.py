import os
import re
import uuid
import tempfile

from flask import Flask, render_template, request, jsonify
from dotenv import load_dotenv
from sarvamai import SarvamAI

load_dotenv()

app = Flask(__name__)

MENU = {
    "Masala Dosa": 50,
    "Veg Burger": 40,
    "Veg Sandwich": 40,
    "Cold Coffee": 35,
}

MENU_ALIASES = {
    "Masala Dosa": ["masala dosa", "dosa"],
    "Veg Burger": ["veg burger", "vegetable burger", "burger"],
    "Veg Sandwich": ["veg sandwich", "vegetable sandwich", "sandwich"],
    "Cold Coffee": ["cold coffee", "coffee"],
}

QUANTITIES = {
    "one": 1, "a": 1, "an": 1, "ek": 1, "एक": 1,
    "two": 2, "do": 2, "दो": 2,
    "three": 3, "teen": 3, "तीन": 3,
    "four": 4, "char": 4, "चार": 4,
    "five": 5, "paanch": 5, "पांच": 5, "पाँच": 5,
}

def recognize_order(transcript):
    text = transcript.lower()
    found_items = []

    for item, aliases in MENU_ALIASES.items():
        for alias in sorted(aliases, key=len, reverse=True):
            match = re.search(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", text)
            if not match:
                continue

            before = text[:match.start()].strip()
            quantity = 1

            for word, number in QUANTITIES.items():
                if re.search(r"(?:^|\s)" + re.escape(word) + r"\s*$", before):
                    quantity = number
                    break

            number_match = re.search(r"(\d+)\s*$", before)
            if number_match:
                quantity = min(int(number_match.group(1)), 10)

            found_items.extend([item] * quantity)
            break

    return found_items


@app.route("/")
def home():
    return render_template("index.html", menu=MENU)


@app.route("/api/voice", methods=["POST"])
def voice_order():
    api_key = os.getenv("SARVAM_API_KEY")
    if not api_key:
        return jsonify({"error": "Sarvam API key is missing. Add it to your .env file."}), 500

    audio = request.files.get("audio")
    if audio is None or not audio.filename:
        return jsonify({"error": "No voice recording was received."}), 400

    temp_path = None
    try:
        client = SarvamAI(api_subscription_key=api_key)

        # Save first, then reopen the file. This avoids Windows temporary-file locking.
        suffix = os.path.splitext(audio.filename)[1] or ".webm"
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temp_audio:
            temp_path = temp_audio.name
            audio.save(temp_path)

        with open(temp_path, "rb") as audio_file:
            response = client.speech_to_text.transcribe(
                file=audio_file,
                model="saaras:v4",
                mode="transcribe"
            )

        transcript = getattr(response, "transcript", "") or ""
        print("Recognized speech:", transcript)
        items = recognize_order(transcript)

        if not items:
            return jsonify({
                "transcript": transcript,
                "items": [],
                "message": "I couldn't identify a menu item. Please try saying the item name and quantity."
            })

        return jsonify({
            "transcript": transcript,
            "items": items,
            "message": "Your voice order was recognized."
        })

    except Exception as error:
        app.logger.exception("Voice processing failed")
        return jsonify({
            "error": "Voice processing failed. Check your Sarvam API key and try again."
        }), 500

    finally:
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass


@app.route("/api/order", methods=["POST"])
def place_order():
    data = request.get_json(silent=True) or {}
    items = data.get("items", [])

    if not isinstance(items, list) or not items:
        return jsonify({"error": "Your cart is empty."}), 400

    if len(items) > 50 or any(item not in MENU for item in items):
        return jsonify({"error": "The cart contains an invalid item."}), 400

    total = sum(MENU[item] for item in items)
    order_id = "CX" + uuid.uuid4().hex[:6].upper()

    return jsonify({
        "message": "Your order has been placed successfully!",
        "order_id": order_id,
        "items": items,
        "total": total
    })


if __name__ == "__main__":
    # 0.0.0.0 is suitable for Azure App Service and local testing.
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=False)
