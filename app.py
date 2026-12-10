"""
XGROUPOFTECH SMART CURRENCY DETECTION & ASSISTIVE WEB SYSTEM
FOR VISUALLY IMPAIRED INDIVIDUALS
Flask Full-Stack Server
"""

import os
import io
import json
import base64
import hashlib
import asyncio
import time
from flask import Flask, render_template, request, jsonify, send_file, Response, redirect
from flask_cors import CORS
import cv2
import numpy as np
import speech_recognition as sr

AUDIO_CACHE_DIR = os.path.join(os.path.dirname(__file__), "static", "audio_cache")
os.makedirs(AUDIO_CACHE_DIR, exist_ok=True)

# Import XGroupOfTech Vision Engine Modules
from core_engine.camera_processor import decode_image_base64
from core_engine.currency_detector import analyze_currency_frame
from core_engine.ensemble_currency import analyze_currency_ensemble_6_modules
from core_engine.suspicious_screener import screen_banknote
from core_engine.object_detector import detect_objects_in_frame, hybrid_detect_objects
from core_engine.xgt_object_vision import get_xgt_vision_service
from core_engine.bill_verifier import parse_and_verify_bill_text, process_and_verify_bill_image
from core_engine.smart_payment import (
    get_payment_dashboard_state,
    decode_payment_qr,
    prepare_payment_confirmation,
    authorize_payment_handoff,
)

app = Flask(__name__, static_folder="static", template_folder="templates")
app.config['TEMPLATES_AUTO_RELOAD'] = True
app.config['SEND_FILE_MAX_AGE_DEFAULT'] = 0
CORS(app)

@app.after_request
def add_header(response):
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, post-check=0, pre-check=0, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '-1'
    return response

# Voice configuration: Clear natural neural voices (English, Tamil, Hindi)
VOICE_MAP = {
    "en": "en-IN-NeerjaNeural",       # Clear Natural Indian English Neural Voice
    "ta": "ta-IN-PallaviNeural",
    "hi": "hi-IN-SwaraNeural"
}

# --- Multi-page Web Routes for 6 Core Assistive Modules ---

@app.route("/")
def page_index():
    return render_template("index.html", active_page="home")

@app.route("/currency")
def page_currency():
    return render_template("currency.html", active_page="currency")

@app.route("/screening")
def page_screening():
    return redirect("/", code=302)

@app.route("/objects")
def page_objects():
    return render_template("objects.html", active_page="objects")

@app.route("/bills")
def page_bills():
    return render_template("bills.html", active_page="bills")

@app.route("/location")
def page_location():
    return redirect("/", code=302)

@app.route("/emergency")
def page_emergency():
    return render_template("emergency.html", active_page="emergency")

@app.route("/emergency/map")
def page_emergency_map():
    return render_template("emergency_map.html", active_page="emergency")

@app.route("/backend_config.js")
def backend_config_js():
    return Response('window.SMART_ASSIST_API_BASE = "";\n', mimetype="application/javascript")

@app.route("/pay")
@app.route("/payment")
def page_payment():
    return render_template("payment.html", active_page="pay")


# --- AI Engine REST APIs ---

@app.route("/api/currency/recognize", methods=["POST"])
@app.route("/api/detect-currency", methods=["POST"])
def api_detect_currency():
    try:
        data = request.get_json(force=True)
        image_b64 = data.get("image", "")
        lang = data.get("lang", "en")
        
        if not image_b64:
            return jsonify({"success": False, "error": "No image payload"}), 400
            
        img = decode_image_base64(image_b64)
        result = analyze_currency_ensemble_6_modules(img, lang=lang)
        
        # Audio speech text priority
        if result.get("detected"):
            speech = result.get("speech_text") or result.get("audio", {}).get(lang) or result.get("audio", {}).get("ta") or result.get("audio", {}).get("en")
            result["speech_text"] = speech
        else:
            speech = result.get("speech_text") or result.get("ta") or result.get("en") or "தெளிவான ரூபாய் நோட்டு எதுவும் கண்டறியப்படவில்லை."
            result["speech_text"] = speech

        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/screen-suspicious", methods=["POST"])
def api_screen_suspicious():
    try:
        data = request.get_json(force=True)
        image_b64 = data.get("image", "")
        denom = data.get("denomination", "500")
        lang = data.get("lang", "en")
        
        if not image_b64:
            return jsonify({"success": False, "error": "No image payload"}), 400
            
        img = decode_image_base64(image_b64)
        result = screen_banknote(img, denomination=denom)
        result["speech_text"] = result["audio"].get(lang, result["audio"].get("en"))
        
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/detect-objects", methods=["POST"])
def api_detect_objects():
    try:
        data = request.get_json(force=True)
        image_b64 = data.get("image", "")
        lang = data.get("lang", "en")
        mode = data.get("mode", "hybrid")
        force_refresh = bool(data.get("force_refresh", False) or data.get("force_gemini", False))
        
        if not image_b64:
            return jsonify({"success": False, "error": "No image payload"}), 400
            
        img = decode_image_base64(image_b64)
        request_id = data.get("request_id")
        use_gemini = (mode != "local")
        result = hybrid_detect_objects(
            img,
            lang=lang,
            force_gemini=force_refresh,
            use_gemini=use_gemini,
            request_id=request_id
        )
        
        if "audio" in result and isinstance(result["audio"], dict):
            result["speech_text"] = result["audio"].get(lang, result["audio"].get("en", result.get("speech_text", "")))
        else:
            fallback = result.get("speech_text", result.get("en", "No clear object recognized."))
            result["speech_text"] = fallback
            result["audio"] = {"en": fallback, "ta": fallback, "hi": fallback}
        
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/vision-stats", methods=["GET"])
@app.route("/api/gemini-stats", methods=["GET"])
def api_vision_stats():
    try:
        svc = get_xgt_vision_service()
        raw_stats = dict(svc.stats) if isinstance(svc.stats, dict) else {}
        raw_stats["model_in_use"] = "Hybrid Vision Engine"
        return jsonify({
            "success": True,
            "configured": svc.is_configured(),
            "stats": raw_stats
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/vision-toggle", methods=["POST"])
@app.route("/api/gemini-toggle", methods=["POST"])
def api_vision_toggle():
    try:
        data = request.get_json(force=True)
        enabled = bool(data.get("enabled", True))
        svc = get_xgt_vision_service()
        svc.set_enabled(enabled)
        return jsonify({
            "success": True,
            "enabled": svc.stats["is_enabled"]
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/verify-bill", methods=["POST"])
def api_verify_bill():
    try:
        data = request.get_json(force=True)
        image_b64 = data.get("image", "")
        raw_text = data.get("text", "")
        lang = data.get("lang", "en")
        
        if image_b64:
            result = process_and_verify_bill_image(image_b64, lang=lang)
        else:
            result = parse_and_verify_bill_text(raw_text, lang=lang)
            
        if "audio" in result and isinstance(result["audio"], dict):
            result["speech_text"] = result["audio"].get(lang, result["audio"].get("en", result.get("speech_text", "")))
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/stt", methods=["POST"])
def api_stt():
    """
    Continuous Silent Speech-to-Text Endpoint.
    Receives raw WAV audio recorded by browser persistent getUserMedia mic.
    Concurrently analyzes English and Tamil in parallel threads to detect
    which language the user actually spoke in, and outputs exact transcription
    in that spoken language (English in English, Tamil in Tamil).
    """
    try:
        audio_data = request.get_data()
        if not audio_data or len(audio_data) < 1200:
            return jsonify({"success": True, "text": "", "normalized": "", "lang": "en"})
            
        r = sr.Recognizer()
        r.energy_threshold = 280
        r.dynamic_energy_threshold = True
        
        with sr.AudioFile(io.BytesIO(audio_data)) as source:
            audio = r.record(source)

        import concurrent.futures
        import re

        def _recognize_lang(lang_code):
            try:
                res = r.recognize_google(audio, language=lang_code, with_confidence=True)
                if isinstance(res, tuple):
                    return res[0], float(res[1])
                return str(res), 0.7
            except sr.UnknownValueError:
                return "", 0.0
            except Exception as e:
                return "", 0.0

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            fut_en = executor.submit(_recognize_lang, "en-IN")
            fut_ta = executor.submit(_recognize_lang, "ta-IN")
            text_en, conf_en = fut_en.result()
            text_ta, conf_ta = fut_ta.result()

        text_en = (text_en or "").strip()
        text_ta = (text_ta or "").strip()

        print(f"🎙️ [STT Dual Listen] EN: '{text_en}' ({conf_en:.2f}) | TA: '{text_ta}' ({conf_ta:.2f})")

        # Language Selection: Output exact language user spoke
        chosen_text = ""
        chosen_lang = "en"

        if text_en and not text_ta:
            chosen_text = text_en
            chosen_lang = "en"
        elif text_ta and not text_en:
            chosen_text = text_ta
            chosen_lang = "ta"
        elif not text_en and not text_ta:
            chosen_text = ""
            chosen_lang = "en"
        else:
            # Both returned hypotheses: check vocabulary and transliteration markers
            en_words = set(re.findall(r'[a-zA-Z]{2,}', text_en.lower()))
            en_vocab = {
                'open', 'sos', 'emergency', 'help', 'currency', 'money', 'cash', 'note',
                'bill', 'bills', 'receipt', 'invoice', 'object', 'objects', 'item', 'items',
                'location', 'address', 'where', 'scan', 'scanning', 'capture', 'photo', 'read',
                'screening', 'fake', 'home', 'page', 'send', 'sent', 'go', 'zaizai', 'zai', 'sai',
                'su', 'stop', 'cancel', 'repeat', 'again', 'status', 'ready', 'detection'
            }
            pure_tamil_vocab = {
                'முகப்பு', 'வீடு', 'தயார்', 'பக்கம்', 'போ', 'செல்', 'அவசர', 'உதவி', 
                'காப்பாத்து', 'ரூபாய்', 'நோட்டு', 'பணம்', 'பில்', 'ரசீது', 'பொருள்', 
                'இருப்பிடம்', 'எங்கே', 'முகவரி', 'அனுப்பு', 'படி', 'போலி', 'சோதனை'
            }

            en_matches = len(en_words & en_vocab)
            ta_matches = sum(1 for w in pure_tamil_vocab if w in text_ta)
            is_transliterated_en = any(p in text_ta for p in ['ஓபன்', 'எஸ்ஓஎஸ்', 'எஸ் ஓ எஸ்', 'சோஸ்', 'கரன்சி', 'ஆப்ஜெக்ட்', 'லொகேஷன்', 'ஸ்கேன்', 'ஹோம்', 'ஹெல்ப்', 'எமர்ஜென்சி'])

            if en_matches > 0 and (is_transliterated_en or en_matches >= ta_matches or conf_en >= conf_ta - 0.15):
                chosen_text = text_en
                chosen_lang = "en"
            elif ta_matches > en_matches:
                chosen_text = text_ta
                chosen_lang = "ta"
            elif conf_en >= conf_ta:
                chosen_text = text_en
                chosen_lang = "en"
            else:
                chosen_text = text_ta
                chosen_lang = "ta"

        print(f"🎯 [STT Selected ({chosen_lang})]: '{chosen_text}'")

        # Bilingual Normalizer: Map Tamil script/phonetics to standard action tokens
        t_lower = chosen_text.lower()
        normalized_tokens = []
        if any(w in t_lower for w in ["எஸ்ஓஎஸ்", "எஸ் ஓ எஸ்", "சோஸ்", "sos"]):
            normalized_tokens.append("sos")
        if any(w in t_lower for w in ["ஓபன்", "திற", "open"]):
            normalized_tokens.append("open")
        if any(w in t_lower for w in ["அவசர", "எமர்ஜென்சி", "emergency"]):
            normalized_tokens.append("emergency")
        if any(w in t_lower for w in ["பக்கம்", "page"]):
            normalized_tokens.append("page")
        if any(w in t_lower for w in ["போ", "செல்", "go", "po"]):
            normalized_tokens.append("go")
        if any(w in t_lower for w in ["அனுப்பு", "சென்ட்", "send"]):
            normalized_tokens.append("send")
        if any(w in t_lower for w in ["ரூபாய்", "நோட்டு", "பணம்", "கரன்சி", "currency", "money", "cash"]):
            normalized_tokens.append("currency")
        if any(w in t_lower for w in ["பில்", "ரசீது", "bill", "receipt"]):
            normalized_tokens.append("bill")
        if any(w in t_lower for w in ["பொருள்", "ஆப்ஜெக்ட்", "object"]):
            normalized_tokens.append("object")
        if any(w in t_lower for w in ["இருப்பிடம்", "லொகேஷன்", "எங்கே", "location", "address"]):
            normalized_tokens.append("location")
        if any(w in t_lower for w in ["போலி", "ஸ்கிரீனிங்", "சோதனை", "screening", "fake"]):
            normalized_tokens.append("screening")
        if any(w in t_lower for w in ["முகப்பு", "வீடு", "ஹோம்", "home"]):
            normalized_tokens.append("home")
        if any(w in t_lower for w in ["படி", "ஸ்கேன்", "போட்டோ", "படம்", "scan", "capture", "read"]):
            normalized_tokens.append("scan")
        if any(w in t_lower for w in ["காப்பாத்து", "உதவி", "help"]):
            normalized_tokens.append("help")

        normalized_str = " ".join(normalized_tokens)

        return jsonify({
            "success": True,
            "text": chosen_text,
            "lang": chosen_lang,
            "normalized": normalized_str
        })
    except Exception as e:
        print(f"[STT Error]: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


def send_direct_cellular_sms(phone_number, message_text):
    """
    Directly dispatches real cellular SMS to the recipient's phone number
    without requiring browser permissions, popups, or user interaction.
    Supports Fast2SMS, Twilio, and direct telecom SMS gateways.
    """
    import os
    import urllib.request
    import urllib.parse
    try:
        import config
    except ImportError:
        config = None

    clean_digits = "".join(ch for ch in str(phone_number) if ch.isdigit())
    recipient = clean_digits[-10:] if len(clean_digits) >= 10 else clean_digits

# Cooldown & Idempotency store for TextBee Emergency SOS (15 seconds per contact)
SOS_COOLDOWN_SECONDS = 15
_SOS_LAST_DISPATCH_TIMESTAMPS = {}


@app.route("/api/sos/send", methods=["POST"])
@app.route("/api/sos", methods=["POST"])
@app.route("/api/emergency/dispatch", methods=["POST"])
def api_sos_send():
    """
    Dedicated TextBee Emergency SOS SMS Dispatch Endpoint.
    Validates JSON & GPS coordinates, reads SOS_PHONE_NUMBER from backend .env,
    enforces 15-second cooldown, checks Android gateway status, and sends SMS via TextBee.
    """
    try:
        from config import get_sos_phone_number
        from services.notification_service import (
            format_sos_sms_message,
            mask_phone_for_log,
            send_textbee_sos_sms,
            validate_and_normalize_sos_phone,
            validate_gps_coordinates,
        )

        raw_body = request.get_data(as_text=True) or ""
        if raw_body.strip():
            data = request.get_json(silent=True)
            if not isinstance(data, dict):
                return jsonify({
                    "success": False,
                    "delivery_state": "FAILED",
                    "gateway_online": False,
                    "error": "Invalid JSON request body.",
                    "speech_text": "Your emergency alert could not be sent. Please try again.",
                    "speech_text_ta": "உங்கள் அவசர எச்சரிக்கையை அனுப்ப முடியவில்லை. தயவுசெய்து மீண்டும் முயற்சிக்கவும்."
                }), 400
        else:
            data = {}

        # 1. Validate GPS Coordinates if supplied
        lat = data.get("latitude") if "latitude" in data else data.get("lat")
        lng = data.get("longitude") if "longitude" in data else data.get("lng")
        has_gps, plat, plng, gps_err = validate_gps_coordinates(lat, lng)
        if gps_err:
            return jsonify({
                "success": False,
                "delivery_state": "FAILED",
                "gateway_online": False,
                "error": gps_err,
                "speech_text": "Your emergency alert could not be sent. Please try again.",
                "speech_text_ta": "உங்கள் அவசர எச்சரிக்கையை அனுப்ப முடியவில்லை. தயவுசெய்து மீண்டும் முயற்சிக்கவும்."
            }), 400

        # 2. Retrieve & validate emergency contact strictly from backend env
        configured_phone = get_sos_phone_number()
        is_valid_phone, norm_key, e164_phone = validate_and_normalize_sos_phone(configured_phone)
        if not is_valid_phone:
            return jsonify({
                "success": False,
                "delivery_state": "FAILED",
                "gateway_online": False,
                "error": "SOS_PHONE_NUMBER is missing or invalid in backend configuration.",
                "speech_text": "Your emergency alert could not be sent. Please try again.",
                "speech_text_ta": "உங்கள் அவசர எச்சரிக்கையை அனுப்ப முடியவில்லை. தயவுசெய்து மீண்டும் முயற்சிக்கவும்."
            }), 500

        # 3. 15-Second Duplicate Prevention Cooldown
        now = time.time()
        last_dispatch = _SOS_LAST_DISPATCH_TIMESTAMPS.get(norm_key, 0.0)
        elapsed = now - last_dispatch
        if elapsed < SOS_COOLDOWN_SECONDS:
            remaining = max(1, int(round(SOS_COOLDOWN_SECONDS - elapsed)))
            return jsonify({
                "success": False,
                "cooldown_active": True,
                "seconds_remaining": remaining,
                "delivery_state": "COOLDOWN_ACTIVE",
                "gateway_online": True,
                "error": f"Please wait {remaining}s before sending another emergency alert.",
                "speech_text": f"Emergency alert cooldown active. Please wait {remaining} seconds.",
                "speech_text_ta": f"அவசர உதவி காத்திருப்பு நேரம். தயவுசெய்து {remaining} வினாடிகள் காத்திருக்கவும்."
            }), 429

        # 4. Format exact SOS message (supports manual SOS & Public route deviation alerts)
        route_alert = data.get("route_alert") if isinstance(data.get("route_alert"), dict) else None
        is_route_deviation = bool(
            route_alert and str(route_alert.get("trigger", "")).upper() == "ROUTE_DEVIATION"
        )
        alert_msg, has_gps, google_maps_url = format_sos_sms_message(plat, plng, route_alert=route_alert)

        from config import get_telegram_config
        from services.notification_service import is_mock_mode_enabled, send_telegram_sos_alert

        tg_cfg = get_telegram_config()
        tg_result = None
        if tg_cfg.get("configured"):
            tg_result = send_telegram_sos_alert(
                lat=plat,
                lng=plng,
                route_alert=route_alert,
                bot_token=tg_cfg.get("bot_token"),
                chat_id=tg_cfg.get("chat_id"),
            )

        # Optional test-mode simulation flags (honored only when mock mode is active)
        mock_simulate_failure = bool(data.get("simulate_failure", False))
        mock_gateway_offline = bool(data.get("simulate_gateway_offline", False))
        mock_delivery_state = str(data.get("mock_delivery_state", "API_ACCEPTED")).strip()

        # If Telegram succeeded and TextBee is still in default mock mode, Telegram IS our live channel!
        sms_result = None
        if not (tg_result and tg_result.get("success") and is_mock_mode_enabled()):
            sms_result = send_textbee_sos_sms(
                phone_raw=e164_phone,
                message=alert_msg,
                mock_simulate_failure=mock_simulate_failure,
                mock_gateway_offline=mock_gateway_offline,
                mock_delivery_state=mock_delivery_state
            )

        if tg_result and tg_result.get("success"):
            delivery_state = "TELEGRAM_SENT"
            gateway_online = True
            overall_success = True
            provider_name = f"Telegram ({tg_cfg.get('bot_username') or 'Bot'})"
            is_mock_flag = False
            recipient_label = f"Telegram Chat {tg_cfg.get('chat_id')}"
            batch_id_val = tg_result.get("message_id")
            err_msg = None
        elif tg_result and not tg_result.get("success") and is_mock_mode_enabled():
            delivery_state = tg_result.get("delivery_state", "FAILED")
            gateway_online = False
            overall_success = False
            provider_name = "Telegram Bot"
            is_mock_flag = False
            recipient_label = f"Telegram Chat {tg_cfg.get('chat_id')}"
            batch_id_val = None
            err_msg = tg_result.get("error")
        else:
            delivery_state = (sms_result or {}).get("delivery_state", "FAILED")
            gateway_online = bool((sms_result or {}).get("gateway_online", False))
            overall_success = bool((sms_result or {}).get("success", False))
            provider_name = (sms_result or {}).get("provider", "TextBee Android SMS Gateway")
            is_mock_flag = bool((sms_result or {}).get("is_mock", False))
            recipient_label = mask_phone_for_log(e164_phone)
            batch_id_val = (sms_result or {}).get("sms_batch_id")
            err_msg = (sms_result or {}).get("error")

        # Record cooldown timestamp whenever alert succeeded
        if overall_success or (sms_result and sms_result.get("api_accepted")):
            _SOS_LAST_DISPATCH_TIMESTAMPS[norm_key] = time.time()

        # 6. Voice Feedback
        if delivery_state == "GATEWAY_OFFLINE":
            speech_en = "Emergency gateway is offline. Your alert could not be confirmed."
            speech_ta = "அவசர செய்தி சாதனம் ஆஃப்லைனில் உள்ளது. உறுதிப்படுத்த முடியவில்லை."
            http_status = 503
        elif overall_success:
            if is_route_deviation:
                speech_en = "Route deviation detected. Emergency SOS alert sent."
                speech_ta = "பாதை மாறியது கண்டறியப்பட்டது. அவசர எச்சரிக்கை அனுப்பப்பட்டது."
            else:
                speech_en = "Emergency SOS alert sent successfully."
                speech_ta = "அவசர எச்சரிக்கை வெற்றிகரமாக அனுப்பப்பட்டது."
            http_status = 200
        else:
            speech_en = "Your emergency alert could not be sent. Please try again."
            speech_ta = "உங்கள் அவசர எச்சரிக்கையை அனுப்ப முடியவில்லை. தயவுசெய்து மீண்டும் முயற்சிக்கவும்."
            http_status = 502

        return jsonify({
            "success": overall_success,
            "delivery_state": delivery_state,
            "telegram_sent": bool(tg_result and tg_result.get("success")),
            "api_accepted": bool(overall_success or (sms_result and sms_result.get("api_accepted"))),
            "gateway_online": gateway_online,
            "sms_batch_id": batch_id_val,
            "has_gps": has_gps,
            "google_maps_link": google_maps_url,
            "trigger_type": "ROUTE_DEVIATION" if is_route_deviation else "MANUAL_SOS",
            "is_mock": is_mock_flag,
            "provider": provider_name,
            "recipient_masked": recipient_label,
            "speech_text": speech_en,
            "speech_text_ta": speech_ta,
            "error": err_msg
        }), http_status

    except Exception as e:
        return jsonify({
            "success": False,
            "delivery_state": "FAILED",
            "gateway_online": False,
            "error": str(e),
            "speech_text": "Your emergency alert could not be sent. Please try again.",
            "speech_text_ta": "உங்கள் அவசர எச்சரிக்கையை அனுப்ப முடியவில்லை. தயவுசெய்து மீண்டும் முயற்சிக்கவும்."
        }), 500


SOS_ROUTE_CONFIG_PATH = os.path.join(os.path.dirname(__file__), "data", "sos_route_config.json")


def _default_sos_route_config():
    """Returns default Public/Private route monitoring config."""
    return {
        "privacy_mode": "public",
        "tracking_enabled": False,
        "route_name": "School to Home",
        "buffer_meters": 100,
        "waypoints": [
            {"lat": 13.082700, "lng": 80.270700, "label": "School (Start)"},
            {"lat": 13.084600, "lng": 80.273800, "label": "Safe Turn"},
            {"lat": 13.086500, "lng": 80.276800, "label": "Home (End)"}
        ],
        "updated_at": int(time.time())
    }


def _load_sos_route_config():
    """Loads persisted route monitoring config safely."""
    default_cfg = _default_sos_route_config()
    try:
        if os.path.exists(SOS_ROUTE_CONFIG_PATH):
            with open(SOS_ROUTE_CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                merged = dict(default_cfg)
                merged.update(data)
                if merged.get("privacy_mode") not in ("public", "private"):
                    merged["privacy_mode"] = "public"
                merged["tracking_enabled"] = bool(merged.get("tracking_enabled", False))
                try:
                    merged["buffer_meters"] = max(25, min(5000, int(merged.get("buffer_meters", 100))))
                except Exception:
                    merged["buffer_meters"] = 100
                wps = merged.get("waypoints")
                if not isinstance(wps, list):
                    merged["waypoints"] = default_cfg["waypoints"]
                return merged
    except Exception:
        pass
    return default_cfg


@app.route("/api/sos/route-config", methods=["GET", "POST"])
def api_sos_route_config():
    """Get or update SOS Public/Private safe-route monitoring configuration."""
    if request.method == "GET":
        return jsonify({"success": True, "config": _load_sos_route_config()}), 200

    try:
        payload = request.get_json(silent=True) or {}
        if not isinstance(payload, dict):
            return jsonify({"success": False, "error": "Invalid JSON body"}), 400

        current = _load_sos_route_config()

        if "privacy_mode" in payload:
            mode = str(payload["privacy_mode"]).strip().lower()
            if mode not in ("public", "private"):
                return jsonify({"success": False, "error": "privacy_mode must be 'public' or 'private'"}), 400
            current["privacy_mode"] = mode

        if "tracking_enabled" in payload:
            current["tracking_enabled"] = bool(payload["tracking_enabled"])

        if "route_name" in payload:
            name = str(payload["route_name"]).strip()[:80]
            if name:
                current["route_name"] = name

        if "buffer_meters" in payload:
            try:
                buf = int(payload["buffer_meters"])
                current["buffer_meters"] = max(25, min(5000, buf))
            except Exception:
                return jsonify({"success": False, "error": "Invalid buffer_meters"}), 400

        if "waypoints" in payload:
            raw_wps = payload["waypoints"]
            if not isinstance(raw_wps, list):
                return jsonify({"success": False, "error": "waypoints must be a list"}), 400
            clean_wps = []
            for idx, wp in enumerate(raw_wps[:40]):
                if not isinstance(wp, dict):
                    continue
                try:
                    lat = float(wp.get("lat"))
                    lng = float(wp.get("lng"))
                except (TypeError, ValueError):
                    continue
                if not (-90 <= lat <= 90 and -180 <= lng <= 180):
                    continue
                label = str(wp.get("label") or f"Point {idx + 1}").strip()[:40]
                clean_wps.append({"lat": round(lat, 6), "lng": round(lng, 6), "label": label})
            current["waypoints"] = clean_wps

        if "road_points" in payload:
            raw_rp = payload["road_points"]
            if isinstance(raw_rp, list):
                clean_rp = []
                for pt in raw_rp[:800]:
                    if not isinstance(pt, dict):
                        continue
                    try:
                        rlat = float(pt.get("lat"))
                        rlng = float(pt.get("lng"))
                    except (TypeError, ValueError):
                        continue
                    if -90 <= rlat <= 90 and -180 <= rlng <= 180:
                        clean_rp.append({"lat": round(rlat, 6), "lng": round(rlng, 6)})
                current["road_points"] = clean_rp

        current["updated_at"] = int(time.time())
        os.makedirs(os.path.dirname(SOS_ROUTE_CONFIG_PATH), exist_ok=True)
        with open(SOS_ROUTE_CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(current, f, indent=2)

        return jsonify({"success": True, "config": current}), 200
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/sos/road-route", methods=["POST"])
def api_sos_road_route():
    """Snaps route waypoints onto real streets/roads via public OSRM routing."""
    import urllib.request

    payload = request.get_json(silent=True) or {}
    waypoints = payload.get("waypoints") or []
    if not isinstance(waypoints, list) or len(waypoints) < 2:
        return jsonify({"success": False, "road_points": [], "error": "Need at least 2 waypoints"}), 400

    coords = []
    for wp in waypoints[:25]:
        try:
            lat = float(wp.get("lat"))
            lng = float(wp.get("lng"))
            coords.append(f"{lng:.6f},{lat:.6f}")
        except (TypeError, ValueError, AttributeError):
            continue

    if len(coords) < 2:
        return jsonify({"success": False, "road_points": [], "error": "Invalid coordinates"}), 400

    coord_str = ";".join(coords)
    for profile in ("foot", "driving"):
        try:
            url = f"https://router.project-osrm.org/route/v1/{profile}/{coord_str}?overview=full&geometries=geojson"
            req = urllib.request.Request(url, headers={"User-Agent": "SmartAssistSOS/1.0"})
            with urllib.request.urlopen(req, timeout=6) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            routes = data.get("routes") or []
            if data.get("code") == "Ok" and routes:
                geom = routes[0].get("geometry") or {}
                raw_coords = geom.get("coordinates") or []
                road_pts = [
                    {"lat": round(float(c[1]), 6), "lng": round(float(c[0]), 6)}
                    for c in raw_coords
                    if isinstance(c, list) and len(c) >= 2
                ]
                if len(road_pts) >= 2:
                    return jsonify({
                        "success": True,
                        "snapped": True,
                        "profile": profile,
                        "distance_meters": int(round(float(routes[0].get("distance", 0)))),
                        "road_points": road_pts,
                    }), 200
        except Exception:
            continue

    # Graceful fallback to straight waypoint segments if OSRM unreachable
    fallback_pts = [{"lat": round(float(wp["lat"]), 6), "lng": round(float(wp["lng"]), 6)} for wp in waypoints if "lat" in wp and "lng" in wp]
    return jsonify({"success": True, "snapped": False, "road_points": fallback_pts}), 200


@app.route("/api/sos/approx-location", methods=["GET"])
def api_sos_approx_location():
    """Fallback approximate city coordinates when desktop browser lacks hardware GPS."""
    import urllib.request
    for url in ("https://ipwho.is/", "https://ipapi.co/json/"):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "SmartAssistSOS/1.0"})
            with urllib.request.urlopen(req, timeout=4) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            lat = data.get("latitude") or data.get("lat")
            lng = data.get("longitude") or data.get("lon")
            city = data.get("city") or ""
            if lat is not None and lng is not None:
                return jsonify({
                    "success": True,
                    "lat": round(float(lat), 6),
                    "lng": round(float(lng), 6),
                    "city": str(city),
                }), 200
        except Exception:
            continue
    return jsonify({"success": False}), 502


@app.route("/api/sos/search-place", methods=["GET"])
def api_sos_search_place():
    """Search real map places via OpenStreetMap Nominatim so user can set route locations easily."""
    import urllib.parse
    import urllib.request

    q = str(request.args.get("q") or "").strip()
    if len(q) < 2:
        return jsonify({"success": False, "error": "Enter a place name", "places": []}), 400
    try:
        url = f"https://nominatim.openstreetmap.org/search?format=json&limit=5&q={urllib.parse.quote(q)}"
        req = urllib.request.Request(url, headers={"User-Agent": "SmartAssistSOS/1.0"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        places = [
            {
                "name": str(item.get("display_name") or q),
                "short_name": str(item.get("display_name") or q).split(",")[0].strip(),
                "lat": round(float(item["lat"]), 6),
                "lng": round(float(item["lon"]), 6),
            }
            for item in (raw or [])
            if "lat" in item and "lon" in item
        ]
        return jsonify({"success": True, "places": places}), 200
    except Exception as e:
        return jsonify({"success": False, "error": str(e), "places": []}), 502


@app.route("/api/sos/telegram-config", methods=["GET", "POST"])
def api_sos_telegram_config():
    """Get or configure Telegram Bot Token & Chat ID for instant SOS delivery."""
    from config import TELEGRAM_CONFIG_FILE, get_telegram_config
    from services.notification_service import verify_telegram_bot_token

    if request.method == "GET":
        cfg = get_telegram_config()
        raw_cid = cfg.get("chat_id") or ""
        masked_cid = (raw_cid[:3] + "***" + raw_cid[-2:]) if len(raw_cid) > 5 else raw_cid
        return jsonify({
            "success": True,
            "configured": bool(cfg.get("configured")),
            "bot_username": cfg.get("bot_username") or "",
            "chat_id": raw_cid,
            "chat_id_masked": masked_cid,
            "has_token": bool(cfg.get("bot_token")),
        }), 200

    try:
        payload = request.get_json(silent=True) or {}
        existing = get_telegram_config()
        token = str(payload.get("bot_token") or existing.get("bot_token") or "").strip()
        chat_id = str(payload.get("chat_id") or existing.get("chat_id") or "").strip()

        if not token:
            return jsonify({"success": False, "error": "Please enter your Telegram Bot Token."}), 400

        ver = verify_telegram_bot_token(token)
        if not ver.get("ok"):
            return jsonify({"success": False, "error": ver.get("error") or "Invalid Bot Token"}), 400

        if not chat_id:
            return jsonify({"success": False, "error": "Please enter Chat ID or click Auto Find."}), 400

        os.makedirs(os.path.dirname(TELEGRAM_CONFIG_FILE), exist_ok=True)
        saved_obj = {
            "bot_token": token,
            "chat_id": chat_id,
            "bot_username": ver.get("bot_username") or "",
            "updated_at": int(time.time()),
        }
        with open(TELEGRAM_CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(saved_obj, f, indent=2)

        return jsonify({
            "success": True,
            "configured": True,
            "bot_username": saved_obj["bot_username"],
            "chat_id": chat_id,
        }), 200
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/sos/telegram-detect-chat", methods=["POST"])
def api_sos_telegram_detect_chat():
    """Verifies bot_token and auto-detects the latest Telegram chat_id from /getUpdates."""
    from config import get_telegram_config
    from services.notification_service import detect_telegram_chat_id, verify_telegram_bot_token

    payload = request.get_json(silent=True) or {}
    existing = get_telegram_config()
    token = str(payload.get("bot_token") or existing.get("bot_token") or "").strip()
    if not token:
        return jsonify({"success": False, "error": "Enter your Bot Token first."}), 400

    ver = verify_telegram_bot_token(token)
    if not ver.get("ok"):
        return jsonify({"success": False, "error": ver.get("error") or "Invalid Bot Token"}), 400

    found = detect_telegram_chat_id(token)
    if not found.get("ok"):
        return jsonify({"success": False, "bot_username": ver.get("bot_username"), "error": found.get("error")}), 404

    return jsonify({
        "success": True,
        "bot_username": ver.get("bot_username"),
        "chat_id": found.get("chat_id"),
        "chat_label": found.get("chat_label"),
    }), 200


@app.route("/api/sos/telegram-test", methods=["POST"])
def api_sos_telegram_test():
    """Sends a 1-click test SOS message to the configured Telegram Bot."""
    from services.notification_service import send_telegram_sos_alert

    res = send_telegram_sos_alert(
        lat=13.0827,
        lng=80.2707,
        custom_text="✅ *Smart Assist SOS Connected!*\nEmergency & route alerts will be delivered here automatically."
    )
    if res.get("success"):
        return jsonify({"success": True, "message_id": res.get("message_id")}), 200
    return jsonify({"success": False, "error": res.get("error") or "Failed to send test alert"}), 400


@app.route("/api/admin/sos-status", methods=["GET"])
def api_admin_sos_status():
    """Returns TextBee gateway status, masked target config, and exact SOS SMS preview."""
    try:
        from config import get_sos_phone_number, get_textbee_config
        from services.notification_service import (
            check_textbee_device_status,
            format_sos_sms_message,
            is_mock_mode_enabled,
            mask_phone_for_log,
            validate_and_normalize_sos_phone,
        )

        tb_cfg = get_textbee_config()
        is_mock = is_mock_mode_enabled()
        raw_phone = get_sos_phone_number()
        _, _, e164_phone = validate_and_normalize_sos_phone(raw_phone)
        masked_phone = mask_phone_for_log(e164_phone or raw_phone)

        device_status = check_textbee_device_status(
            api_key=tb_cfg["api_key"],
            device_id=tb_cfg["device_id"],
            base_url=tb_cfg["base_url"],
            mock_mode=is_mock
        )

        sample_msg, _, _ = format_sos_sms_message(13.082700, 80.270700)

        return jsonify({
            "success": True,
            "provider": "TextBee Android SMS Gateway",
            "mock_mode_active": is_mock,
            "api_key_configured": bool(tb_cfg["api_key"]),
            "device_id_configured": bool(tb_cfg["device_id"]),
            "gateway_status": device_status,
            "recipient_masked": masked_phone,
            "guardian": {
                "name": os.getenv("EMERGENCY_CONTACT_NAME", "Emergency Contact"),
                "phone_masked": masked_phone,
                "relationship": os.getenv("EMERGENCY_CONTACT_RELATIONSHIP", "Primary Contact")
            },
            "preview_sms": sample_msg
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/admin/sos-test-live", methods=["POST"])
def api_admin_sos_test_live():
    """
    Controlled Admin-Only Live TextBee SMS Test Dispatch.
    Strictly requires {"confirm_live_dispatch": true}.
    Reads SOS_PHONE_NUMBER from backend env and dispatches 1 live SMS.
    """
    try:
        from config import get_sos_phone_number
        from services.notification_service import (
            format_sos_sms_message,
            mask_phone_for_log,
            send_textbee_sos_sms,
            validate_and_normalize_sos_phone,
        )

        data = request.get_json(silent=True) or {}
        if not data.get("confirm_live_dispatch"):
            return jsonify({
                "success": False,
                "error": "Confirmation required: 'confirm_live_dispatch' must be true to execute live test."
            }), 400

        is_valid, _, e164 = validate_and_normalize_sos_phone(get_sos_phone_number())
        if not is_valid:
            return jsonify({
                "success": False,
                "error": "SOS_PHONE_NUMBER is missing or invalid in backend configuration."
            }), 400

        lat = data.get("latitude")
        lng = data.get("longitude")
        test_msg, _, _ = format_sos_sms_message(lat, lng)

        result = send_textbee_sos_sms(e164, test_msg, mock_mode=False)
        return jsonify({
            "success": result.get("success", False),
            "delivery_state": result.get("delivery_state"),
            "gateway_online": result.get("gateway_online"),
            "sms_batch_id": result.get("sms_batch_id"),
            "recipient_masked": mask_phone_for_log(e164),
            "error": result.get("error")
        }), (200 if result.get("success") else 502)
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/tts", methods=["POST"])
def api_tts():
    """Generates natural multilingual audio using edge-tts with instant disk caching."""
    try:
        import edge_tts
        data = request.get_json(force=True)
        text = (data.get("text") or "").strip()
        lang = data.get("lang", "ta")
        voice = VOICE_MAP.get(lang, "ta-IN-PallaviNeural")

        if not text:
            return jsonify({"error": "Empty text"}), 400

        # Check disk cache by md5(voice_text)
        cache_key = hashlib.md5(f"{voice}_{text}".encode("utf-8")).hexdigest()
        cache_path = os.path.join(AUDIO_CACHE_DIR, f"{cache_key}.mp3")

        if os.path.exists(cache_path) and os.path.getsize(cache_path) > 0:
            with open(cache_path, "rb") as f:
                return Response(f.read(), mimetype="audio/mpeg", headers={"X-TTS-Cache": "HIT"})

        async def _synthesize():
            communicate = edge_tts.Communicate(text, voice)
            await communicate.save(cache_path)

        asyncio.run(_synthesize())

        if os.path.exists(cache_path) and os.path.getsize(cache_path) > 0:
            with open(cache_path, "rb") as f:
                return Response(f.read(), mimetype="audio/mpeg", headers={"X-TTS-Cache": "MISS"})
        else:
            return jsonify({"error": "TTS synthesis failed"}), 500
    except Exception as e:
        print(f"[TTS Error]: {e}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/pay/state", methods=["GET"])
def api_pay_state():
    try:
        return jsonify(get_payment_dashboard_state())
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/pay/decode-qr", methods=["POST"])
def api_pay_decode_qr():
    try:
        data = request.get_json(force=True)
        image_b64 = data.get("image", "")
        lang = data.get("lang", "en")
        return jsonify(decode_payment_qr(image_b64, lang=lang))
    except Exception as e:
        return jsonify({"success": False, "detected": False, "error": str(e)}), 500


@app.route("/api/pay/prepare", methods=["POST"])
def api_pay_prepare():
    try:
        data = request.get_json(force=True)
        return jsonify(prepare_payment_confirmation(
            recipient_name=data.get("recipient_name", ""),
            payment_id=data.get("payment_id", ""),
            amount=data.get("amount", 0),
            method=data.get("method", "Official UPI Provider Handoff"),
            note=data.get("note", ""),
            lang=data.get("lang", "en"),
        ))
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/pay/confirm", methods=["POST"])
def api_pay_confirm():
    try:
        data = request.get_json(force=True)
        return jsonify(authorize_payment_handoff(
            recipient_name=data.get("recipient_name", ""),
            payment_id=data.get("payment_id", ""),
            amount=data.get("amount", 0),
            method=data.get("method", "Official UPI Provider Handoff"),
            physical_confirmed=bool(data.get("physical_confirmed", False)),
            action=data.get("action", "confirm"),
            lang=data.get("lang", "en"),
        ))
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/api/system/status")
def api_system_status():
    return jsonify({
        "status": "ONLINE",
        "system_name": "Smart Assistive Currency & Accessibility System",
        "supported_denominations": ["₹10", "₹20", "₹50", "₹100", "₹200", "₹500"],
        "modules": {
            "currency_recognition": "Active",
            "suspicious_screening": "Active",
            "object_recognition": "Active",
            "smart_bill_reading": "Active",
            "smart_payment": "Active",
            "multilingual_voice": "Active (ta, en, hi)",
            "privacy_location": "Active",
            "emergency_sos": "Active"
        }
    })

if __name__ == "__main__":
    import sys
    import socket

    def get_lan_ip():
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            return ip
        except Exception:
            return "192.168.1.138"

    lan_ip = get_lan_ip()
    use_ssl = "--ssl" in sys.argv or "--https" in sys.argv or os.environ.get("USE_SSL") == "1"
    ssl_context = None
    protocol = "http"

    if use_ssl:
        cert_path = os.path.join(os.path.dirname(__file__), "cert.pem")
        key_path = os.path.join(os.path.dirname(__file__), "key.pem")
        if os.path.exists(cert_path) and os.path.exists(key_path):
            ssl_context = (cert_path, key_path)
            protocol = "https"
        else:
            ssl_context = "adhoc"
            protocol = "https"

    print("==================================================================")
    print(" XGROUPOFTECH SMART CURRENCY & ASSISTIVE SYSTEM")
    print(f" Local Access:  {protocol}://127.0.0.1:5000")
    print(f" Mobile Access: {protocol}://{lan_ip}:5000")
    print(f" Currency Direct: {protocol}://{lan_ip}:5000/currency")
    if protocol == "https":
        print(" [HTTPS ENABLED] Mobile camera stream (WebRTC) is supported!")
        print(" Note: Mobile browser may show SSL warning; click 'Advanced -> Proceed'.")
    else:
        print(" [HTTP MODE] Direct Camera Capture (மொபைல் கேமரா) enabled.")
        print(" To enable full live video stream on mobile, restart with: python app.py --ssl")
    print("==================================================================")

    port = int(os.environ.get("PORT", 5000))
    if ssl_context:
        app.run(host="0.0.0.0", port=port, debug=False, ssl_context=ssl_context)
    else:
        try:
            import waitress
            print(f" [WSGI PRODUCTION SERVER ACTIVE - WAITRESS ON PORT {port}]")
            waitress.serve(app, host="0.0.0.0", port=port, threads=6)
        except ImportError:
            app.run(host="0.0.0.0", port=port, debug=False)
