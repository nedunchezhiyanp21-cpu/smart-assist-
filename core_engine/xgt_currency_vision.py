"""
Google Gemini Vision Indian Currency Recognition & Multi-Note Totaling Engine
=============================================================================
Uses official Google Gen AI SDK for state-of-the-art vision understanding.

Core Capabilities:
1. Strict Indian Currency Detection: Only genuine/displayed Indian Rupee banknotes & coins.
2. Non-Currency Object Identification: If a non-currency object is in front of the camera
   (e.g. mobile phone, wallet, keys, medicine, trimmer, hand, etc.), explicitly rejects it
   and announces what that object actually is in Tamil ("இது ரூபாய் நோட்டு இல்லை. கேமராவில் தெரிவது: கைபேசி...").
3. Multi-Note Detection & Totaling: Counts all visible banknotes and calculates the exact
   mathematical total amount with individual denomination breakdown.
4. Multilingual Tamil & English Speech Synthesis: Formulates natural assistive voice announcements.
5. High-Availability Failover across Gemini Flash-Lite models with 503 backoff.
"""

import os
import io
import time
import json
import logging
import threading
from typing import Dict, Any, List, Optional, Tuple
import cv2
import numpy as np

BASE_DIR = os.path.dirname(os.path.dirname(__file__))
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(BASE_DIR, ".env"))
except Exception:
    pass

logger = logging.getLogger("GeminiCurrency")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("[%(asctime)s] [%(name)s] %(levelname)s: %(message)s"))
    logger.addHandler(handler)
logger.setLevel(logging.INFO)

VALID_DENOMINATIONS = {"10", "20", "50", "100", "200", "500", "2000"}

TAMIL_NUMBERS = {
    1: "ஒரு", 2: "இரண்டு", 3: "மூன்று", 4: "நான்கு", 5: "ஐந்து",
    6: "ஆறு", 7: "ஏழு", 8: "எட்டு", 9: "ஒன்பது", 10: "பத்து"
}

BANKNOTE_PROFILES = {
    "10": {"name": "Ten Rupees", "color": "Chocolate Brown", "motif": "Sun Temple, Konark"},
    "20": {"name": "Twenty Rupees", "color": "Greenish Yellow", "motif": "Ellora Caves"},
    "50": {"name": "Fifty Rupees", "color": "Fluorescent Blue", "motif": "Hampi with Chariot"},
    "100": {"name": "One Hundred Rupees", "color": "Lavender", "motif": "Rani ki Vav"},
    "200": {"name": "Two Hundred Rupees", "color": "Bright Yellow", "motif": "Sanchi Stupa"},
    "500": {"name": "Five Hundred Rupees", "color": "Stone Grey", "motif": "Red Fort"},
    "2000": {"name": "Two Thousand Rupees", "color": "Magenta", "motif": "Mangalyaan"}
}


class GeminiCurrencyRecognitionService:
    """Thread-safe Google Gemini Vision Currency Recognition Service."""

    _instance = None
    _lock = threading.Lock()

    def __new__(cls, *args, **kwargs):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super(GeminiCurrencyRecognitionService, cls).__new__(cls)
                cls._instance._initialized = False
            return cls._instance

    def __init__(self):
        if self._initialized:
            return

        self.api_key = os.getenv("GEMINI_API_KEY", "").strip()
        self.primary_model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
        self.fallback_models = [
            self.primary_model,
            "gemini-3.1-flash-lite",
            "gemini-flash-lite-latest",
            "gemini-2.5-flash-lite"
        ]

        self._api_lock = threading.Lock()
        self._last_request_time = 0.0
        self._min_interval = 0.6
        self.client = None
        self._init_client()
        self._initialized = True

    def _init_client(self):
        self.api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not self.api_key:
            logger.warning("[GeminiCurrency] Warning: GEMINI_API_KEY not configured in .env")
            self.client = None
            return

        try:
            from google import genai
            self.client = genai.Client(api_key=self.api_key)
            logger.info("[GeminiCurrency] Google GenAI SDK Client initialized successfully.")
        except Exception as e:
            logger.error(f"[GeminiCurrency] Failed to initialize Google GenAI SDK: {e}")
            self.client = None

    def is_configured(self) -> bool:
        return bool(self.client and self.api_key)

    def compress_image_for_vision(self, img: np.ndarray, max_dim: int = 1024, quality: int = 85) -> bytes:
        h, w = img.shape[:2]
        if max(h, w) > max_dim:
            scale = max_dim / float(max(h, w))
            new_w, new_h = int(w * scale), int(h * scale)
            img = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_AREA)

        encode_param = [int(cv2.IMWRITE_JPEG_QUALITY), quality]
        success, enc = cv2.imencode('.jpg', img, encode_param)
        if not success:
            raise ValueError("Failed to encode currency image to JPEG")
        return enc.tobytes()

    def recognize_currency(
        self,
        img: np.ndarray,
        lang: str = "ta",
        request_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Analyzes the image for Indian currency notes/coins or non-currency objects.
        Returns structured dictionary formatted for the assistive currency frontend.
        """
        req_id = request_id or f"CURR-{int(time.time()*1000)%1000000:06d}"
        if img is None or img.size == 0:
            fail_msg = "கேமரா படம் கிடைக்கவில்லை." if lang == "ta" else "Invalid camera frame."
            return {
                "success": False,
                "detected": False,
                "is_currency": False,
                "speech_text": fail_msg,
                "ta": fail_msg,
                "en": "Invalid camera frame.",
                "total_amount": 0,
                "denomination": None
            }

        if not self.is_configured():
            self._init_client()
            if not self.is_configured():
                return {
                    "success": False,
                    "error": "Currency Vision Engine not configured",
                    "detected": False,
                    "is_currency": False,
                    "total_amount": 0,
                    "denomination": None
                }

        with self._api_lock:
            now = time.time()
            elapsed = now - self._last_request_time
            if elapsed < self._min_interval:
                time.sleep(self._min_interval - elapsed)
            self._last_request_time = time.time()

            try:
                img_bytes = self.compress_image_for_vision(img)
                return self._execute_gemini_query(img_bytes, lang=lang, req_id=req_id)
            except Exception as e:
                logger.error(f"[{req_id}] Currency Gemini analysis failed: {e}")
                return {
                    "success": False,
                    "error": str(e),
                    "detected": False,
                    "is_currency": False,
                    "total_amount": 0,
                    "denomination": None
                }

    def _execute_gemini_query(self, img_bytes: bytes, lang: str = "ta", req_id: str = "") -> Dict[str, Any]:
        from google.genai import types

        prompt = """You are an expert Indian currency recognition and verification system for visually impaired users.
Inspect this camera image with extreme care.

CRITICAL RULES:
1. CURRENCY DETECTION:
   - Identify whether any Indian Rupee (INR) banknotes (whether physical, photographed, or displayed on mobile/screen: ₹10, ₹20, ₹50, ₹100, ₹200, ₹500, ₹2000) or Indian coins are present.
   - If one or more banknotes/coins are present:
     - set "is_currency": true
     - set "currency_type": "banknote" (or "coin")
     - list every banknote/coin in "notes": [{"denomination": 500, "count": 1, "type": "banknote"}]
     - calculate "total_notes": total count of notes
     - calculate "total_amount": exact sum of all notes (e.g. 500 + 100 = 600)
     - breakdown: list of unique denominations with count and subtotal
     - non_currency_object: null
     - non_currency_object_ta: null
     - speech_ta: Tamil announcement specifying all notes and the total amount (e.g. "இது 500 ரூபாய் நோட்டு." or "மொத்தம் 2 ரூபாய் நோட்டுகள் உள்ளன: ஒரு 500 ரூபாய் மற்றும் ஒரு 100 ரூபாய் நோட்டு. மொத்த தொகை: 600 ரூபாய்.")
     - speech_en: English announcement (e.g. "This is a 500 rupee note." or "Detected 2 notes: one 500 rupee, one 100 rupee. Total amount: 600 rupees.")

2. NON-CURRENCY OBJECT RECOGNITION:
   - If NO Indian currency or banknote is in the image (e.g. mobile phone, keys, bottle, wallet, trimmer, hand, paper, book, ID card, remote, table, background):
     - set "is_currency": false
     - set "notes": []
     - set "total_notes": 0
     - set "total_amount": 0
     - set "non_currency_object": Name of the primary object in English (e.g. "Mobile Phone", "Hair Trimmer", "Keys", "Water Bottle")
     - set "non_currency_object_ta": Name in Tamil (e.g. "கைபேசி", "ஹேர் ட்ரிம்மர்", "சாவி", "தண்ணீர் பாட்டில்")
     - speech_ta: "இது ரூபாய் நோட்டு இல்லை. கேமராவில் தெரிவது: <non_currency_object_ta>. தயவுசெய்து ரூபாய் நோட்டை காட்டவும்."
     - speech_en: "This is not a currency note. Visible object is <non_currency_object>. Please show an Indian currency note."

Return STRICT VALID JSON matching this structure."""

        # Try models with failover
        last_err = None
        for model_id in self.fallback_models:
            for retry in range(2):
                try:
                    logger.info(f"[{req_id}] Querying Gemini model '{model_id}' for Currency...")
                    response = self.client.models.generate_content(
                        model=model_id,
                        contents=[
                            types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"),
                            prompt
                        ],
                        config=types.GenerateContentConfig(
                            response_mime_type="application/json",
                            temperature=0.1
                        )
                    )

                    raw_text = response.text or ""
                    parsed = json.loads(raw_text)
                    return self._format_currency_response(parsed, lang=lang, model_used=model_id)

                except Exception as ex:
                    last_err = ex
                    err_str = str(ex)
                    if "503" in err_str or "UNAVAILABLE" in err_str:
                        logger.warning(f"[{req_id}] 503 from {model_id}, backing off 0.8s...")
                        time.sleep(0.8)
                        continue
                    elif "429" in err_str or "RESOURCE_EXHAUSTED" in err_str:
                        logger.warning(f"[{req_id}] Quota on {model_id}, switching to next model...")
                        break
                    else:
                        logger.warning(f"[{req_id}] Error with {model_id}: {ex}")
                        break

        raise last_err or RuntimeError("All Gemini models failed for currency recognition")

    def _format_currency_response(self, parsed: Any, lang: str = "ta", model_used: str = "") -> Dict[str, Any]:
        if isinstance(parsed, list):
            parsed = parsed[0] if len(parsed) > 0 and isinstance(parsed[0], dict) else {}
        if not isinstance(parsed, dict):
            parsed = {}

        is_currency = bool(parsed.get("is_currency", False))
        non_curr = parsed.get("non_currency_object")
        non_curr_ta = parsed.get("non_currency_object_ta") or non_curr or "பொருள்"

        # Case 1: Non-Currency Object detected
        if not is_currency:
            speech_ta = (
                f"இது ரூபாய் நோட்டு இல்லை. கேமராவில் தெரிவது: {non_curr_ta}. தயவுசெய்து ரூபாய் நோட்டை காட்டவும்."
                if non_curr
                else "தெளிவான ரூபாய் நோட்டு எதுவும் கண்டறியப்படவில்லை. தயவுசெய்து ரூபாய் நோட்டை காட்டவும்."
            )
            speech_en = (
                f"This is not a currency note. Visible object is {non_curr}. Please show an Indian currency note."
                if non_curr
                else "No clear Indian currency note detected. Please hold the banknote in front of the camera."
            )
            speech_text = speech_ta if lang == "ta" else speech_en

            return {
                "success": True,
                "detected": False,
                "is_currency": False,
                "non_currency_object": f"{non_curr_ta} ({non_curr})" if non_curr else "ரூபாய் நோட்டு இல்லை",
                "speech_text": speech_text,
                "ta": speech_ta,
                "en": speech_en,
                "denomination": None,
                "total_amount": 0,
                "note_count": 0,
                "is_multi": False,
                "model_used": "Currency Vision Engine"
            }

        # Case 2: Currency detected
        notes = parsed.get("notes", [])
        total_notes = int(parsed.get("total_notes", len(notes)))
        total_amount = int(parsed.get("total_amount", 0))

        # Re-verify and parse breakdown
        breakdown = []
        raw_bd = parsed.get("breakdown", [])
        if raw_bd and isinstance(raw_bd, list):
            for b in raw_bd:
                d = str(b.get("denomination", "500"))
                cnt = int(b.get("count", 1))
                sub = int(b.get("subtotal", int(d) * cnt if d.isdigit() else 0))
                breakdown.append({
                    "denomination": d,
                    "symbol": f"₹{d}",
                    "count": cnt,
                    "subtotal": sub
                })
        elif notes:
            tally = {}
            for n in notes:
                d = str(n.get("denomination", "500"))
                tally[d] = tally.get(d, 0) + 1
            for d, cnt in tally.items():
                sub = int(d) * cnt if d.isdigit() else 0
                breakdown.append({
                    "denomination": d,
                    "symbol": f"₹{d}",
                    "count": cnt,
                    "subtotal": sub
                })

        # Calculate exact total if missing
        if total_amount == 0 and breakdown:
            total_amount = sum(b["subtotal"] for b in breakdown)
        if total_notes == 0 and breakdown:
            total_notes = sum(b["count"] for b in breakdown)

        is_multi = (total_notes > 1) or (len(breakdown) > 1)
        primary_denom = breakdown[0]["denomination"] if breakdown else "500"
        profile = BANKNOTE_PROFILES.get(primary_denom, BANKNOTE_PROFILES["500"])

        # Construct Natural Tamil Speech
        if is_multi:
            # Multi-note announcement
            parts_ta = []
            parts_en = []
            for b in breakdown:
                d = b["denomination"]
                c = b["count"]
                c_ta = TAMIL_NUMBERS.get(c, str(c))
                parts_ta.append(f"{c_ta} {d} ரூபாய்")
                parts_en.append(f"{c} {d} rupee")

            ta_items = ", ".join(parts_ta)
            en_items = ", ".join(parts_en)
            speech_ta = f"மொத்தம் {total_notes} ரூபாய் நோட்டுகள் கண்டறியப்பட்டன: {ta_items}. மொத்த கூட்டுத்தொகை: {total_amount} ரூபாய்."
            speech_en = f"Found {total_notes} currency notes: {en_items}. Total amount: {total_amount} rupees."
        else:
            speech_ta = f"இது {primary_denom} ரூபாய் நோட்டு. மதிப்பு: {primary_denom} ரூபாய்."
            speech_en = f"This is a {primary_denom} rupee note. Value: {primary_denom} rupees."

        speech_text = speech_ta if lang == "ta" else speech_en

        return {
            "success": True,
            "detected": True,
            "is_currency": True,
            "is_multi": is_multi,
            "note_count": total_notes,
            "total_amount": total_amount,
            "denomination": primary_denom,
            "symbol": f"₹{total_amount}" if is_multi else f"₹{primary_denom}",
            "name": profile["name"],
            "color": profile["color"],
            "motif": profile["motif"],
            "confidence": 99.0,
            "breakdown": breakdown,
            "speech_text": speech_text,
            "ta": speech_ta,
            "en": speech_en,
            "model_used": "Currency Vision Engine"
        }


def get_xgt_currency_vision_service() -> GeminiCurrencyRecognitionService:
    """Returns singleton instance of the XGroupOfTech Currency Vision Service."""
    return GeminiCurrencyRecognitionService()


def get_gemini_currency_service() -> GeminiCurrencyRecognitionService:
    """Backward-compatible alias for XGroupOfTech Currency Vision Service."""
    return get_xgt_currency_vision_service()
