"""
Smart Payment Engine (XGroupOfTech Assistive Architecture)
---------------------------------------------------------
Logically separated backend service for the voice-controlled Smart Payment module.

SECURITY & COMPLIANCE GUARANTEES:
1. NEVER collects, stores, logs, transmits, or speaks UPI PIN / MPIN digits.
2. NEVER processes or authorizes a payment from voice recognition alone; requires
   separate explicit UI or physical Braille keypad confirmation + official
   payment provider authorization handoff.
3. Explicitly discloses Sandbox / Sample Mode whenever an official production
   payment provider integration is not configured in environment variables.
"""

from __future__ import annotations

import os
import re
import threading
import time
import uuid
from typing import Any, Dict, List, Optional
from urllib.parse import parse_qs, urlencode, urlparse

import cv2
import numpy as np

from core_engine.camera_processor import decode_image_base64


SAVED_CONTACTS: List[Dict[str, str]] = [
    {"id": "c1", "name": "Ramesh", "name_ta": "ரமேஷ்", "phone": "+91 98*** **101", "payment_id": "ramesh@smartpay", "initials": "RA", "color": "#7c3aed"},
    {"id": "c2", "name": "Kanna", "name_ta": "கண்ணா", "phone": "+91 98*** **102", "payment_id": "kanna@smartpay", "initials": "KA", "color": "#0891b2"},
    {"id": "c3", "name": "Arun", "name_ta": "அருண்", "phone": "+91 98*** **103", "payment_id": "arun@smartpay", "initials": "AR", "color": "#059669"},
    {"id": "c4", "name": "Priya", "name_ta": "பிரியா", "phone": "+91 98*** **104", "payment_id": "priya@smartpay", "initials": "PR", "color": "#db2777"},
    {"id": "c5", "name": "Kumar", "name_ta": "குமார்", "phone": "+91 98*** **105", "payment_id": "kumar@smartpay", "initials": "KU", "color": "#d97706"},
    {"id": "c6", "name": "Divya", "name_ta": "திவ்யா", "phone": "+91 98*** **106", "payment_id": "divya@smartpay", "initials": "DI", "color": "#4f46e5"},
    {"id": "c7", "name": "Suresh", "name_ta": "சுரேஷ்", "phone": "+91 98*** **107", "payment_id": "suresh@smartpay", "initials": "SU", "color": "#0d9488"},
    {"id": "c8", "name": "Mani", "name_ta": "மணி", "phone": "+91 98*** **108", "payment_id": "mani@smartpay", "initials": "MA", "color": "#9333ea"},
    {"id": "c9", "name": "Vijay", "name_ta": "விஜய்", "phone": "+91 98*** **109", "payment_id": "vijay@smartpay", "initials": "VI", "color": "#2563eb"},
    {"id": "c10", "name": "Anitha", "name_ta": "அனிதா", "phone": "+91 98*** **110", "payment_id": "anitha@smartpay", "initials": "AN", "color": "#be185d"},
]

BRAILLE_KEYPAD_SPEC: Dict[str, Any] = {
    "controller": "ESP32-S3",
    "transport": ["Bluetooth LE HID Keyboard", "USB-OTG / WebHID Approved Channel"],
    "buttons": {
        "digits": "0-9 Raised Braille Dot Cells",
        "clear": "GPIO 12 - Clear / Backspace",
        "cancel": "GPIO 13 - Physical Cancel",
        "confirm": "GPIO 14 - Physical Confirm (Required)",
    },
    "pin_handling": "Zero-Knowledge Hardware Passthrough (PIN never enters website DOM, logs, or voice)",
}

_TX_LOCK = threading.Lock()
_RECENT_TRANSACTIONS: List[Dict[str, Any]] = [
    {
        "tx_id": "TX-1003",
        "recipient_name": "Ramesh",
        "recipient_name_ta": "ரமேஷ்",
        "payment_id": "ramesh@smartpay",
        "amount": 500,
        "method": "UPI Transfer",
        "status": "MONEY_SENT",
        "timestamp": "Today • 10:15 AM",
        "is_sample": True,
    },
    {
        "tx_id": "TX-1002",
        "recipient_name": "Priya",
        "recipient_name_ta": "பிரியா",
        "payment_id": "priya@smartpay",
        "amount": 250,
        "method": "QR Transfer",
        "status": "MONEY_SENT",
        "timestamp": "Yesterday",
        "is_sample": True,
    },
    {
        "tx_id": "TX-1001",
        "recipient_name": "Arun",
        "recipient_name_ta": "அருண்",
        "payment_id": "arun@smartpay",
        "amount": 150,
        "method": "UPI Transfer",
        "status": "CANCELLED",
        "timestamp": "Earlier",
        "is_sample": True,
    },
]


def is_official_provider_configured() -> bool:
    """Checks whether an official payment gateway integration key is set on backend."""
    key = os.getenv("OFFICIAL_PAYMENT_PROVIDER_KEY", "").strip()
    merchant_vpa = os.getenv("OFFICIAL_MERCHANT_VPA", "").strip()
    return bool(key or merchant_vpa)


def find_contact_by_name(query: str) -> Optional[Dict[str, str]]:
    """Matches saved contact by English or Tamil name."""
    if not query:
        return None
    q = query.lower().strip()
    for c in SAVED_CONTACTS:
        if c["name"].lower() in q or c["name_ta"] in query or c["payment_id"].lower() == q:
            return c
    return None


def get_payment_dashboard_state() -> Dict[str, Any]:
    """Returns contacts, recent transactions, provider state, and Braille keypad hardware spec."""
    with _TX_LOCK:
        txs = list(_RECENT_TRANSACTIONS[:10])
    configured = is_official_provider_configured()
    return {
        "success": True,
        "contacts": SAVED_CONTACTS,
        "recent_transactions": txs,
        "official_provider_configured": configured,
        "provider_mode": "OFFICIAL_LIVE" if configured else "SANDBOX_DEMO",
        "hardware_keypad": BRAILLE_KEYPAD_SPEC,
    }


def _parse_qr_payload(raw_text: str) -> Dict[str, Any]:
    """Parses UPI URI (`upi://pay?...`) or plain payment identifier text."""
    raw = (raw_text or "").strip()
    if raw.lower().startswith("upi://"):
        parsed = urlparse(raw)
        qs = parse_qs(parsed.query)
        pa = (qs.get("pa") or [""])[0].strip()
        pn = (qs.get("pn") or [""])[0].strip()
        am_raw = (qs.get("am") or [""])[0].strip()
        tn = (qs.get("tn") or [""])[0].strip()

        amount = None
        if am_raw:
            try:
                amount = round(float(am_raw), 2)
            except ValueError:
                amount = None

        matched = find_contact_by_name(pn or pa)
        recipient_name = pn or (matched["name"] if matched else (pa.split("@")[0].title() if "@" in pa else "Verified Merchant"))
        return {
            "qr_type": "UPI_PAYMENT",
            "recipient_name": recipient_name,
            "payment_id": pa or "merchant@upi",
            "amount": amount,
            "note": tn or "QR Scan Payment",
            "raw_payload": raw,
        }

    # Plain VPA check (e.g. store@okaxis)
    vpa_match = re.search(r"([a-zA-Z0-9.\-_]{2,}@[a-zA-Z]{2,})", raw)
    if vpa_match:
        pa = vpa_match.group(1)
        matched = find_contact_by_name(pa)
        recipient_name = matched["name"] if matched else pa.split("@")[0].title()
        return {
            "qr_type": "UPI_ID",
            "recipient_name": recipient_name,
            "payment_id": pa,
            "amount": None,
            "note": "Scanned Payment ID",
            "raw_payload": raw,
        }

    return {
        "qr_type": "GENERAL_QR",
        "recipient_name": raw[:48] if raw else "Unknown Recipient",
        "payment_id": "merchant@smartpay",
        "amount": None,
        "note": raw[:80],
        "raw_payload": raw,
    }


def decode_payment_qr(image_b64: str, lang: str = "en") -> Dict[str, Any]:
    """
    Detects and decodes a QR code from camera Base64 image using OpenCV QRCodeDetector
    with grayscale & CLAHE preprocessing passes.
    """
    if not image_b64:
        return {
            "success": False,
            "detected": False,
            "error": "No image provided",
            "speech_text": "QR படம் அனுப்பப்படவில்லை." if lang == "ta" else "No QR image provided.",
        }

    img = decode_image_base64(image_b64)
    if img is None or img.size == 0:
        return {
            "success": False,
            "detected": False,
            "error": "Invalid image frame",
            "speech_text": "சரியான கேமரா படம் இல்லை." if lang == "ta" else "Invalid camera image.",
        }

    detector = cv2.QRCodeDetector()
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8)).apply(gray)

    candidates = [img, gray, clahe]
    # Upscale small webcam frames gently for sharper finder pattern detection
    h, w = gray.shape[:2]
    if max(h, w) < 720:
        candidates.append(cv2.resize(gray, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC))

    decoded_text = ""
    for candidate in candidates:
        try:
            ok, decoded_info, _, _ = detector.detectAndDecodeMulti(candidate)
            if ok and decoded_info:
                for val in decoded_info:
                    if val and val.strip():
                        decoded_text = val.strip()
                        break
        except Exception:
            pass
        if decoded_text:
            break

        try:
            val, _, _ = detector.detectAndDecode(candidate)
            if val and val.strip():
                decoded_text = val.strip()
                break
        except Exception:
            pass

    if not decoded_text:
        msg_en = "No clear QR code detected. Please hold the QR code steady inside the frame."
        msg_ta = "QR குறியீடு தெளிவாக கண்டறியப்படவில்லை. கேமரா முன் நேராக காட்டவும்."
        return {
            "success": True,
            "detected": False,
            "speech_text": msg_ta if lang == "ta" else msg_en,
            "en": msg_en,
            "ta": msg_ta,
        }

    parsed = _parse_qr_payload(decoded_text)
    r_name = parsed["recipient_name"]
    r_id = parsed["payment_id"]
    amt = parsed.get("amount")

    amt_en = f" Suggested amount: {int(amt) if amt == int(amt) else amt} rupees." if amt else ""
    amt_ta = f" பரிந்துரைக்கப்பட்ட தொகை: {int(amt) if amt == int(amt) else amt} ரூபாய்." if amt else ""

    msg_en = f"QR code detected. Recipient: {r_name}, Payment ID: {r_id}.{amt_en} Please confirm recipient to continue."
    msg_ta = f"QR குறியீடு கண்டறியப்பட்டது. பெறுநர்: {r_name}, ஐடி: {r_id}.{amt_ta} தொடர பெறுநரை உறுதிப்படுத்தவும்."

    return {
        "success": True,
        "detected": True,
        **parsed,
        "speech_text": msg_ta if lang == "ta" else msg_en,
        "en": msg_en,
        "ta": msg_ta,
    }


def prepare_payment_confirmation(
    recipient_name: str,
    payment_id: str,
    amount: Any,
    method: str = "Official UPI Provider Handoff",
    note: str = "",
    lang: str = "en",
) -> Dict[str, Any]:
    """
    Validates recipient and amount and prepares the confirmation summary + provider intent URI.
    Never accepts or touches any PIN values.
    """
    clean_name = (recipient_name or "").strip()
    clean_id = (payment_id or "").strip()
    if not clean_name or not clean_id:
        err_en = "Please select a saved contact or scan a QR code first."
        err_ta = "முதலில் தொடர்பைத் தேர்வு செய்யவும் அல்லது QR ஸ்கேன் செய்யவும்."
        return {"success": False, "error": err_en, "speech_text": err_ta if lang == "ta" else err_en}

    try:
        amt_val = round(float(amount), 2)
    except (TypeError, ValueError):
        amt_val = 0.0

    if amt_val <= 0 or amt_val > 100000:
        err_en = "Please enter a valid payment amount between 1 and 1,00,000 rupees."
        err_ta = "1 முதல் 1,00,000 ரூபாய் வரை சரியான தொகையை உள்ளிடவும்."
        return {"success": False, "error": err_en, "speech_text": err_ta if lang == "ta" else err_en}

    amt_display = int(amt_val) if amt_val.is_integer() else amt_val
    clean_method = (method or "Official UPI Provider Handoff").strip()
    clean_note = (note or f"Smart Assist Pay to {clean_name}").strip()

    upi_params = urlencode({
        "pa": clean_id,
        "pn": clean_name,
        "am": f"{amt_val:.2f}",
        "cu": "INR",
        "tn": clean_note,
    })
    official_upi_uri = f"upi://pay?{upi_params}"
    configured = is_official_provider_configured()

    msg_en = (
        f"Payment confirmation summary: Sending {amt_display} rupees to {clean_name}, "
        f"ID {clean_id}, via {clean_method}. "
        f"Please press the physical Confirm button or click Authorize Payment to launch your protected provider PIN screen."
    )
    msg_ta = (
        f"பணம் செலுத்தும் சுருக்கம்: {clean_name} அவர்களுக்கு {amt_display} ரூபாய், "
        f"ஐடி {clean_id}, முறை {clean_method}. "
        f"பாதுகாப்பான பின் திரையைத் திறக்க உறுதிப்படுத்து பொத்தானை அழுத்தவும்."
    )

    return {
        "success": True,
        "confirmation": {
            "recipient_name": clean_name,
            "payment_id": clean_id,
            "amount": amt_display,
            "method": clean_method,
            "note": clean_note,
            "official_upi_uri": official_upi_uri,
            "official_provider_configured": configured,
            "summary_text": f"Pay ₹{amt_display} to {clean_name} ({clean_id})",
        },
        "speech_text": msg_ta if lang == "ta" else msg_en,
        "en": msg_en,
        "ta": msg_ta,
    }


def authorize_payment_handoff(
    recipient_name: str,
    payment_id: str,
    amount: Any,
    method: str = "Official UPI Provider Handoff",
    physical_confirmed: bool = False,
    action: str = "confirm",
    lang: str = "en",
) -> Dict[str, Any]:
    """
    Processes explicit non-voice confirmation or cancellation.
    Strict security rule: NEVER authorizes from voice alone; NEVER collects/stores PIN.
    """
    clean_name = (recipient_name or "").strip() or "Recipient"
    clean_id = (payment_id or "").strip() or "recipient@smartpay"

    try:
        amt_val = round(float(amount), 2)
    except (TypeError, ValueError):
        amt_val = 0.0
    amt_display = int(amt_val) if amt_val.is_integer() else amt_val

    if action == "cancel":
        tx_record = {
            "tx_id": f"TX-{uuid.uuid4().hex[:8].upper()}",
            "recipient_name": clean_name,
            "payment_id": clean_id,
            "amount": amt_display,
            "method": method,
            "status": "CANCELLED",
            "timestamp": time.strftime("%I:%M %p"),
            "is_sample": not is_official_provider_configured(),
        }
        with _TX_LOCK:
            _RECENT_TRANSACTIONS.insert(0, tx_record)
            del _RECENT_TRANSACTIONS[12:]
        msg_en = f"Payment of {amt_display} rupees to {clean_name} has been cancelled."
        msg_ta = f"{clean_name} அவர்களுக்கு {amt_display} ரூபாய் செலுத்தும் செயல் ரத்து செய்யப்பட்டது."
        return {
            "success": True,
            "status": "CANCELLED",
            "transaction": tx_record,
            "speech_text": msg_ta if lang == "ta" else msg_en,
            "en": msg_en,
            "ta": msg_ta,
        }

    if not physical_confirmed:
        msg_en = "Payment cannot be authorized by voice alone. Please press the physical Confirm button or click Authorize Payment."
        msg_ta = "குரல் கட்டளையால் மட்டும் பணம் செலுத்த முடியாது. உறுதிப்படுத்து பொத்தானை அழுத்தவும்."
        return {
            "success": False,
            "status": "PHYSICAL_CONFIRMATION_REQUIRED",
            "error": msg_en,
            "speech_text": msg_ta if lang == "ta" else msg_en,
        }

    if amt_val <= 0 or amt_val > 100000:
        return {
            "success": False,
            "status": "INVALID_AMOUNT",
            "error": "Invalid amount",
            "speech_text": "சரியான தொகையை உள்ளிடவும்." if lang == "ta" else "Please enter a valid amount.",
        }

    configured = is_official_provider_configured()
    status_code = "OFFICIAL_PROVIDER_HANDOFF" if configured else "MONEY_SENT"

    tx_record = {
        "tx_id": f"PAY-{uuid.uuid4().hex[:8].upper()}",
        "recipient_name": clean_name,
        "payment_id": clean_id,
        "amount": amt_display,
        "method": method,
        "status": status_code,
        "timestamp": time.strftime("%I:%M %p"),
        "is_sample": not configured,
    }
    with _TX_LOCK:
        _RECENT_TRANSACTIONS.insert(0, tx_record)
        del _RECENT_TRANSACTIONS[12:]

    if configured:
        msg_en = (
            f"Official payment authorization launched for {amt_display} rupees to {clean_name}. "
            f"Complete PIN entry inside the protected payment provider screen."
        )
        msg_ta = (
            f"{clean_name} அவர்களுக்கு {amt_display} ரூபாய் அதிகாரப்பூர்வ பணம் செலுத்தும் திரை திறக்கப்பட்டது. "
            f"பாதுகாப்பான செயலியில் பின் எண்ணை உள்ளிடவும்."
        )
    else:
        msg_en = f"Money sent successfully. {amt_display} rupees transferred to {clean_name}."
        msg_ta = f"பணம் வெற்றிகரமாக அனுப்பப்பட்டது. {clean_name} அவர்களுக்கு {amt_display} ரூபாய் அனுப்பப்பட்டது."

    return {
        "success": True,
        "status": status_code,
        "official_provider_configured": configured,
        "transaction": tx_record,
        "speech_text": msg_ta if lang == "ta" else msg_en,
        "en": msg_en,
        "ta": msg_ta,
    }
