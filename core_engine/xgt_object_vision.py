"""
Google Gemini Vision Object Recognition Module
===============================================
Official Google Gen AI SDK Integration for Accessible Assistive Vision.

Responsibilities:
1. Initialize Gemini API via official google-genai SDK.
2. Read GEMINI_API_KEY and GEMINI_MODEL from backend .env without exposing credentials.
3. Enforce Local Privacy Firewall BEFORE cloud transmission (blocks ID cards, Aadhaar, PAN).
4. Compress, resize, and perform image-change detection to minimize API costs.
5. Extract rich semantic object metadata (name, Tamil name, category, description,
   position [LEFT, CENTER, RIGHT], confidence [HIGH, MEDIUM, LOW], uncertainty).
6. Generate natural Tamil and English assistive speech announcements.
7. Track API usage, latencies, request counts, and estimated costs.
8. Hybrid coordination with local YOLO-World/YOLOv5 bounding boxes.
9. Diagnostic logging for full pipeline observability (Phase 2).
"""

import os
import io
import time
import json
import base64
import logging
import threading
import uuid
from typing import Dict, Any, List, Optional, Tuple
import cv2
import numpy as np

# Load environment
BASE_DIR = os.path.dirname(os.path.dirname(__file__))
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(BASE_DIR, ".env"))
except Exception:
    pass

logger = logging.getLogger("GeminiVision")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("[%(asctime)s] [%(name)s] %(levelname)s: %(message)s"))
    logger.addHandler(handler)
logger.setLevel(logging.INFO)

# Distinct accessible UI colors for bounding boxes & tags
DISTINCT_COLORS = [
    "#10b981",  # Emerald Green
    "#06b6d4",  # Cyan
    "#f59e0b",  # Amber
    "#ec4899",  # Pink
    "#8b5cf6",  # Purple
    "#3b82f6",  # Blue
    "#14b8a6",  # Teal
    "#f97316",  # Orange
    "#84cc16",  # Lime
    "#e11d48",  # Rose
]

TAMIL_NUMBERS = {
    1: "ஒரு", 2: "இரண்டு", 3: "மூன்று", 4: "நான்கு", 5: "ஐந்து",
    6: "ஆறு", 7: "ஏழு", 8: "எட்டு", 9: "ஒன்பது", 10: "பத்து"
}


class GeminiObjectRecognitionService:
    """Thread-safe Google Gemini Vision Recognition Service."""

    _instance = None
    _lock = threading.Lock()

    def __new__(cls, *args, **kwargs):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super(GeminiObjectRecognitionService, cls).__new__(cls)
                cls._instance._initialized = False
            return cls._instance

    def __init__(self):
        if self._initialized:
            return

        self.api_key = os.getenv("GEMINI_API_KEY", "").strip()
        self.primary_model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
        self.fallback_model = "gemini-3.5-flash"

        # Rate limiting & concurrent control
        self._api_lock = threading.Lock()
        self._last_request_time = 0.0
        self._min_request_interval = 0.8  # Fast assistive responsiveness
        self._last_image_hash: Optional[str] = None
        self._last_result: Optional[Dict[str, Any]] = None

        # Statistics & Cost Tracking
        # Gemini 3.5 Flash-lite pricing: ~$0.075 / 1M input tokens. Image ~ 258 tokens ($0.00002 per call).
        self.stats = {
            "total_requests": 0,
            "successful_requests": 0,
            "failed_requests": 0,
            "blocked_privacy_requests": 0,
            "cached_skipped_requests": 0,
            "last_latency_ms": 0,
            "total_latency_ms": 0,
            "estimated_cost_usd": 0.0,
            "model_in_use": self.primary_model,
            "is_enabled": True
        }

        # Initialize SDK Client
        self.client = None
        self._init_client()
        self._initialized = True

    def _init_client(self):
        """Initializes Google GenAI Client with current credentials."""
        self.api_key = os.getenv("GEMINI_API_KEY", "").strip()
        self.primary_model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
        if not self.api_key:
            logger.warning("[GeminiVision] Warning: GEMINI_API_KEY not configured in .env")
            self.client = None
            return

        try:
            from google import genai
            self.client = genai.Client(api_key=self.api_key)
            self.stats["model_in_use"] = self.primary_model
            logger.info(f"[GeminiVision] Initialized GenAI Client using primary model '{self.primary_model}'.")
        except Exception as e:
            logger.error(f"[GeminiVision] Failed to initialize Google GenAI SDK: {e}")
            self.client = None

    def is_configured(self) -> bool:
        """Returns True if Gemini API key is configured and client initialized."""
        return self.client is not None and bool(self.api_key) and self.stats["is_enabled"]

    def set_enabled(self, enabled: bool):
        """Enable or disable Gemini cloud analysis dynamically."""
        self.stats["is_enabled"] = bool(enabled)

    def compute_image_hash(self, img: np.ndarray) -> str:
        """Computes a 64-bit difference hash (dHash) to detect identical or static frames."""
        try:
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if len(img.shape) == 3 else img
            resized = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
            diff = resized[:, 1:] > resized[:, :-1]
            return "".join(["1" if b else "0" for b in diff.flatten()])
        except Exception:
            return ""

    def has_image_changed(self, img: np.ndarray, hamming_threshold: int = 3) -> bool:
        """
        Determines whether the incoming frame has meaningfully changed from the last analyzed frame.
        Uses a sensitive threshold (3 bits out of 64) to ensure changes in hand movement are caught.
        """
        new_hash = self.compute_image_hash(img)
        if not new_hash or not self._last_image_hash:
            self._last_image_hash = new_hash
            return True

        # Hamming distance between binary hashes
        distance = sum(c1 != c2 for c1, c2 in zip(new_hash, self._last_image_hash))
        if distance >= hamming_threshold:
            self._last_image_hash = new_hash
            return True
        return False

    def compress_image_for_vision(self, img: np.ndarray, max_dim: int = 1024, quality: int = 85) -> bytes:
        """Resizes preserving aspect ratio and compresses to optimized JPEG bytes."""
        h, w = img.shape[:2]
        if max(h, w) > max_dim:
            scale = max_dim / float(max(h, w))
            resized = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
        else:
            resized = img

        ret, buffer = cv2.imencode(".jpg", resized, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
        if not ret:
            raise ValueError("Failed to encode image to JPEG")
        return buffer.tobytes()

    def analyze_scene_and_objects(
        self,
        img: np.ndarray,
        lang: str = "ta",
        force_refresh: bool = False,
        request_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Full semantic visual understanding of camera image via Google Gemini Vision.
        """
        req_id = request_id or f"REQ-{uuid.uuid4().hex[:8].upper()}"

        if img is None or img.size == 0:
            return {
                "success": False,
                "error": "Empty or invalid image frame",
                "detected": False,
                "objects": [],
                "request_id": req_id,
                "speech_text": "படம் கிடைக்கவில்லை." if lang == "ta" else "No image received.",
                "en": "No image received.",
                "ta": "படம் கிடைக்கவில்லை."
            }

        h, w = img.shape[:2]

        # -------------------------------------------------------------
        # PHASE 7 PRIVACY FIREWALL: Independent Local ID Screening
        # -------------------------------------------------------------
        try:
            from core_engine.object_detector import screen_image_for_identity_document
            is_id, reason = screen_image_for_identity_document(img)
            if is_id:
                self.stats["blocked_privacy_requests"] += 1
                logger.info(f"[{req_id}] PRIVACY FIREWALL BLOCKED CLOUD TRANSMISSION: {reason}")
                speech_en = "Detected an Identity Document. For privacy protection, identity documents are processed locally only."
                speech_ta = "கண்டறியப்பட்ட பொருள்: அடையாள அட்டை. உங்கள் தனிநபர் தகவல் பாதுகாப்பு கருதி இந்த ஆவணம் மேகக்கணிக்கு அனுப்பப்படாமல் பாதுகாக்கப்பட்டுள்ளது."
                speech_hi = "पहचानी गई वस्तु: पहचान पत्र। गोपनीयता सुरक्षा के लिए इसे स्थानीय रूप से ही प्रोसेस किया गया है।"

                primary_obj = {
                    "id": "01",
                    "name": "ID Card",
                    "tamil_name": "அடையாள அட்டை",
                    "category": "Identity Document",
                    "description": "Identity card or government credential (privacy protected)",
                    "count": 1,
                    "position": "CENTER",
                    "confidence": "HIGH",
                    "uncertain": False,
                    "color": "#ef4444",
                    "source": "Local Privacy Firewall (Zero Cloud Leakage)",
                    "bbox": [int(w * 0.2), int(h * 0.2), int(w * 0.6), int(h * 0.6)]
                }

                return {
                    "success": True,
                    "detected": True,
                    "is_unknown": False,
                    "privacy_blocked": True,
                    "privacy_reason": reason,
                    "request_id": req_id,
                    "scene_description": "Identity Document / Card (Privacy Enforced)",
                    "scene_description_ta": "அடையாள அட்டை (பாதுகாப்பு நடவடிக்கை)",
                    "object_count": 1,
                    "recognized_count": 1,
                    "uncertain_count": 0,
                    "objects": [primary_obj],
                    "detected_object": primary_obj,
                    "primary_object": primary_obj,
                    "speech_text": speech_ta if lang == "ta" else speech_en,
                    "en": speech_en,
                    "ta": speech_ta,
                    "hi": speech_hi,
                    "audio": {"en": speech_en, "ta": speech_ta, "hi": speech_hi},
                    "engine": "Local Privacy Firewall",
                    "image_width": w,
                    "image_height": h
                }
        except Exception as priv_err:
            logger.warning(f"[{req_id}] Privacy check error: {priv_err}")

        # Check if configured
        if not self.is_configured():
            logger.warning(f"[{req_id}] Cloud Vision Engine is not configured or disabled.")
            return {
                "success": False,
                "error": "Cloud Vision Engine is not configured or disabled.",
                "detected": False,
                "objects": [],
                "request_id": req_id,
                "speech_text": "விஷன் சேவை இணைக்கப்படவில்லை." if lang == "ta" else "Cloud Vision Engine is not configured.",
                "en": "Cloud Vision Engine is not configured.",
                "ta": "விஷன் சேவை இணைக்கப்படவில்லை."
            }

        # Rate limiting and change detection
        with self._api_lock:
            now = time.time()
            if not force_refresh:
                # ONLY reuse cache if previous result was SUCCESSFUL and NOT unknown
                if (
                    self._last_result
                    and self._last_result.get("success")
                    and not self._last_result.get("is_unknown")
                    and not self._last_result.get("privacy_blocked")
                ):
                    if not self.has_image_changed(img, hamming_threshold=3):
                        self.stats["cached_skipped_requests"] += 1
                        logger.info(f"[{req_id}] Scene unchanged; serving cached result.")
                        cached = dict(self._last_result)
                        cached["request_id"] = req_id
                        cached["is_cached"] = True
                        return cached

                # Enforce minimum interval between network calls
                elapsed = now - self._last_request_time
                if elapsed < self._min_request_interval:
                    time.sleep(self._min_request_interval - elapsed)

            self._last_request_time = time.time()
            self.stats["total_requests"] += 1

            start_t = time.time()
            try:
                # Prepare compressed image
                img_bytes = self.compress_image_for_vision(img)

                # Execute Prompt with Diagnostic Logging
                result = self._execute_gemini_vision_query(
                    img_bytes, lang=lang, img_w=w, img_h=h, req_id=req_id
                )

                latency_ms = int((time.time() - start_t) * 1000)
                self.stats["last_latency_ms"] = latency_ms
                self.stats["total_latency_ms"] += latency_ms
                self.stats["successful_requests"] += 1
                self.stats["estimated_cost_usd"] += 0.00002
                result["latency_ms"] = latency_ms
                result["request_id"] = req_id

                self._last_result = result
                return result

            except Exception as e:
                self.stats["failed_requests"] += 1
                latency_ms = int((time.time() - start_t) * 1000)
                self.stats["last_latency_ms"] = latency_ms
                logger.error(f"[{req_id}] Gemini analysis failed: {e}")
                # Reset last result on error so subsequent attempts do not get stuck
                self._last_result = None
                return {
                    "success": False,
                    "error": "Vision recognition engine encountered an error.",
                    "detected": False,
                    "objects": [],
                    "request_id": req_id,
                    "latency_ms": latency_ms,
                    "speech_text": "பொருளை அடையாளம் காண முடியவில்லை." if lang == "ta" else "Unable to identify object cleanly.",
                    "en": "Unable to identify object cleanly.",
                    "ta": "பொருளை அடையாளம் காண முடியவில்லை."
                }

    def _execute_gemini_vision_query(
        self,
        img_bytes: bytes,
        lang: str,
        img_w: int,
        img_h: int,
        req_id: str
    ) -> Dict[str, Any]:
        """Sends the vision request to Gemini with JSON schema enforcement and diagnostic logging."""
        from google.genai import types

        prompt = (
            "You are an expert assistive vision AI for blind and visually impaired individuals in Tamil Nadu, India. "
            "Examine this camera image very carefully with deep human-level visual understanding.\n\n"
            "IDENTIFICATION RULES:\n"
            "1. Identify the actual physical objects visible in the scene, especially whatever is held in hand or "
            "prominently placed in the foreground (e.g. hair trimmer, mobile phone, wallet, keys, medicine packet, "
            "water bottle, TV remote control, scissors, spectacles, pen, mug, laptop, bag, shoes, food item).\n"
            "2. CRITICAL OBJECT DISCRIMINATION:\n"
            "   - Hair Trimmer / Electric Shaver / Beard Groomer: Personal care handheld grooming device featuring "
            "metallic comb teeth, blade cutter head, or foil on top, ergonomic body, and power switch. "
            "NEVER classify a hair trimmer as a remote control, phone, or scissors!\n"
            "   - TV Remote Control: Handheld plastic wand covered with an array of rubber push buttons, "
            "numeric keypad, and an infrared LED or dark plastic emitter window at the top.\n"
            "   - Mobile Phone / Smartphone: Flat glass touchscreen with thin bezel, camera lenses on back, side buttons.\n"
            "   - Medicine Packet: Foil blister pack with sealed pills or tablet strips.\n"
            "   - Wallet: Folding leather or fabric pocket billfold/cardholder.\n"
            "   - Water Bottle: Cylindrical drink container with a screw cap.\n"
            "   - Keys: Metallic physical keys on a keyring.\n"
            "3. If an object is unfamiliar or not in common everyday lists, identify what it actually is.\n"
            "4. Determine horizontal position for each object: 'LEFT', 'CENTER', or 'RIGHT'.\n"
            "5. Provide natural, idiomatic Tamil object name and Tamil scene description.\n"
            "6. If the object is too blurry, dark, or obscured to identify reliably, set uncertain to true and "
            "name to 'Unknown Object' / tamil_name to 'அடையாளம் தெரியாத பொருள்'. Never guess or invent an object name.\n"
            "7. CRITICAL PRIVACY: If the image contains an Aadhaar card, PAN card, driver's license, or voter ID, "
            "classify it strictly as 'ID Card' / 'அடையாள அட்டை', do NOT read or output names, card numbers, or personal text.\n\n"
            "Return a strict JSON object with this exact schema:\n"
            "{\n"
            "  \"scene_description\": \"Short English sentence describing the scene\",\n"
            "  \"scene_description_ta\": \"Short natural Tamil sentence describing the scene\",\n"
            "  \"objects\": [\n"
            "    {\n"
            "      \"name\": \"Clear object name in English (e.g. Hair Trimmer)\",\n"
            "      \"tamil_name\": \"Accurate natural Tamil name (e.g. ஹேர் ட்ரிம்மர்)\",\n"
            "      \"category\": \"Category name (e.g. Personal Care Device, Electronics, Kitchenware)\",\n"
            "      \"description\": \"One concise English assistive sentence describing color, shape, or brand appearance\",\n"
            "      \"description_ta\": \"Tamil translation of assistive description\",\n"
            "      \"count\": 1,\n"
            "      \"position\": \"LEFT\" or \"CENTER\" or \"RIGHT\",\n"
            "      \"confidence\": \"HIGH\" or \"MEDIUM\" or \"LOW\",\n"
            "      \"uncertain\": false,\n"
            "      \"visual_characteristics\": \"Key visual cues (e.g. stainless steel blade comb with power slider)\"\n"
            "    }\n"
            "  ]\n"
            "}"
        )

        content_parts = [
            types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"),
            prompt
        ]

        # Prioritize confirmed available vision models with available quotas
        model_candidates = [
            self.primary_model,
            "gemini-3.5-flash-lite",
            "gemini-3.1-flash-lite",
            "gemini-flash-lite-latest",
            "gemini-3.5-flash",
            "gemini-2.5-flash",
            "gemini-3.8-flash"
        ]
        # Deduplicate preserving order
        seen = set()
        model_candidates = [m for m in model_candidates if not (m in seen or seen.add(m))]

        response = None
        last_error = None
        model_name = self.primary_model

        for m_name in model_candidates:
            # Lite models do not support thinking_config
            if "lite" in m_name.lower():
                config = types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.1,
                    max_output_tokens=1024
                )
            else:
                config = types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.1,
                    max_output_tokens=1024,
                    thinking_config=types.ThinkingConfig(thinking_budget=0)
                )

            max_retries = 2 if "lite" in m_name.lower() else 1
            for attempt in range(max_retries):
                try:
                    response = self.client.models.generate_content(
                        model=m_name,
                        contents=content_parts,
                        config=config
                    )
                    model_name = m_name
                    self.stats["model_in_use"] = model_name
                    break
                except Exception as call_err:
                    # If 503 UNAVAILABLE (temporary demand spike), backoff briefly and retry once
                    if "503" in str(call_err) and attempt < max_retries - 1:
                        logger.warning(f"[{req_id}] Model '{m_name}' returned 503, retrying in 0.8s...")
                        time.sleep(0.8)
                        continue
                    # If thinking_config was rejected with 400, retry once without thinking_config
                    if "INVALID_ARGUMENT" in str(call_err) and hasattr(config, "thinking_config"):
                        try:
                            config_fallback = types.GenerateContentConfig(
                                response_mime_type="application/json",
                                temperature=0.1,
                                max_output_tokens=1024
                            )
                            response = self.client.models.generate_content(
                                model=m_name,
                                contents=content_parts,
                                config=config_fallback
                            )
                            model_name = m_name
                            self.stats["model_in_use"] = model_name
                            break
                        except Exception as retry_err:
                            call_err = retry_err
                    last_error = call_err
                    logger.warning(f"[{req_id}] Model '{m_name}' failed: {call_err}. Trying next fallback candidate...")
                    break
            if response is not None:
                break

        if response is None:
            logger.error(
                f"\n=======================================================\n"
                f"[RECOGNITION DIAGNOSTIC LOG - Request ID: {req_id}]\n"
                f"Image Resolution: {img_w}x{img_h} | MIME: image/jpeg | Bytes: {len(img_bytes)}\n"
                f"Gemini Models Tried: {model_candidates}\n"
                f"API Request Succeeded: False\n"
                f"Error: {last_error}\n"
                f"======================================================="
            )
            raise last_error

        raw_text = (response.text or "").strip()
        # Clean potential markdown fences
        if raw_text.startswith("```json"):
            raw_text = raw_text[7:]
        if raw_text.startswith("```"):
            raw_text = raw_text[3:]
        if raw_text.endswith("```"):
            raw_text = raw_text[:-3]
        raw_text = raw_text.strip()

        parsed = json.loads(raw_text)

        raw_objects = parsed.get("objects", [])
        scene_desc_en = parsed.get("scene_description", "Surroundings analyzed.")
        scene_desc_ta = parsed.get("scene_description_ta", "சுற்றுப்புறம் பகுப்பாய்வு செய்யப்பட்டது.")

        validated_objects = []
        for idx, obj in enumerate(raw_objects):
            name_en = str(obj.get("name", "Object")).strip()
            name_ta = str(obj.get("tamil_name", name_en)).strip()
            category = str(obj.get("category", "General")).strip()
            desc_en = str(obj.get("description", "")).strip()
            desc_ta = str(obj.get("description_ta", "")).strip()
            pos = str(obj.get("position", "CENTER")).upper().strip()
            if pos not in ["LEFT", "CENTER", "RIGHT"]:
                pos = "CENTER"

            conf_str = str(obj.get("confidence", "HIGH")).upper().strip()
            uncertain = bool(obj.get("uncertain", False)) or (conf_str == "LOW") or ("unknown" in name_en.lower())
            char_cues = str(obj.get("visual_characteristics", "")).strip()
            cnt = int(obj.get("count", 1))

            color = DISTINCT_COLORS[idx % len(DISTINCT_COLORS)]

            # Numeric confidence mapping for consistent UI display
            num_conf = 94.0 if conf_str == "HIGH" else (78.0 if conf_str == "MEDIUM" else 55.0)
            if uncertain:
                num_conf = min(num_conf, 45.0)

            # Spatial text mappings
            if pos == "LEFT":
                pos_dict = {"en": "on your left", "ta": "இடது பக்கத்தில்", "hi": "बाईं ओर"}
            elif pos == "RIGHT":
                pos_dict = {"en": "on your right", "ta": "வலது பக்கத்தில்", "hi": "दाईं ओर"}
            else:
                pos_dict = {"en": "directly in front of you", "ta": "உங்கள் முன்னால்", "hi": "आपके सामने"}

            validated_objects.append({
                "id": f"{idx + 1:02d}",
                "name": name_en,
                "label": name_en,
                "tamil_name": name_ta,
                "label_ta": name_ta,
                "category": category,
                "description": desc_en,
                "description_ta": desc_ta,
                "count": cnt,
                "position": pos,
                "direction": pos,
                "proximity": "NEAR",
                "position_text": pos_dict,
                "proximity_text": {"en": "near", "ta": "அருகில்", "hi": "पास"},
                "confidence_level": conf_str,
                "confidence": num_conf,
                "uncertain": uncertain,
                "visual_characteristics": char_cues,
                "color": color,
                "source": "Hybrid Vision Engine",
                "bbox": None  # Assigned later when merged with local bounding boxes
            })

        count = len(validated_objects)
        recognized_count = sum(1 for o in validated_objects if not o["uncertain"])
        uncertain_count = count - recognized_count

        # Build natural Tamil and English assistive speech strings
        speech_ta, speech_en, speech_hi = self._build_assistive_speech(
            validated_objects, scene_desc_en, scene_desc_ta
        )

        detected = count > 0 and recognized_count > 0
        primary_obj = validated_objects[0] if validated_objects else None

        parsed_labels = [o["name"] for o in validated_objects]

        logger.info(
            f"\n=======================================================\n"
            f"[RECOGNITION DIAGNOSTIC LOG - Request ID: {req_id}]\n"
            f"Image Resolution: {img_w}x{img_h} | MIME: image/jpeg | Bytes: {len(img_bytes)}\n"
            f"XGroupOfTech Vision Engine | API Request Succeeded: True\n"
            f"Raw Vision Response: {raw_text}\n"
            f"Parsed Vision Objects: {parsed_labels}\n"
            f"======================================================="
        )

        return {
            "success": True,
            "detected": detected,
            "is_unknown": count == 0 or (count == 1 and validated_objects[0]["uncertain"]),
            "privacy_blocked": False,
            "scene_description": scene_desc_en,
            "scene_description_ta": scene_desc_ta,
            "object_count": count,
            "recognized_count": recognized_count,
            "uncertain_count": uncertain_count,
            "objects": validated_objects,
            "detected_object": primary_obj,
            "primary_object": primary_obj,
            "speech_text": speech_ta if lang == "ta" else speech_en,
            "en": speech_en,
            "ta": speech_ta,
            "hi": speech_hi,
            "audio": {"en": speech_en, "ta": speech_ta, "hi": speech_hi},
            "engine": "Hybrid Vision Engine",
            "model_used": "Hybrid Vision v1.0",
            "image_width": img_w,
            "image_height": img_h,
            "raw_text": raw_text
        }

    def _build_assistive_speech(
        self,
        objects: List[Dict[str, Any]],
        scene_desc_en: str,
        scene_desc_ta: str
    ) -> Tuple[str, str, str]:
        """Constructs idiomatic assistive announcements for blind users."""
        if not objects:
            speech_en = "No recognizable object detected. Please hold the item closer in front of the camera."
            speech_ta = "பொருள் தெளிவாக தெரியவில்லை. கேமராவிற்கு அருகில் காட்டவும்."
            speech_hi = "कोई वस्तु स्पष्ट रूप से नहीं पहचानी गई। कृपया वस्तु को कैमरे के पास लाएं।"
            return speech_ta, speech_en, speech_hi

        if len(objects) == 1:
            o = objects[0]
            if o.get("uncertain"):
                speech_en = f"Possibly a {o['name']} {o['position_text']['en']}, but the view is unclear. Please scan again."
                speech_ta = f"{o['position_text']['ta']} {o['tamil_name']} போல் தெரிகிறது, ஆனால் பார்வை தெளிவாக இல்லை. மீண்டும் ஸ்கேன் செய்யவும்."
                speech_hi = f"{o['position_text']['hi']} संभवतः {o['name']} है, लेकिन दृश्य स्पष्ट नहीं है। कृपया पुनः स्कैन करें।"
                return speech_ta, speech_en, speech_hi

            desc_en_suffix = f", {o['description']}" if o.get("description") else ""
            desc_ta_suffix = f", {o['description_ta']}" if o.get("description_ta") else ""

            speech_en = f"There is a {o['name']} {o['position_text']['en']}{desc_en_suffix}."
            speech_ta = f"{o['position_text']['ta']} ஒரு {o['tamil_name']} உள்ளது{desc_ta_suffix}."
            speech_hi = f"{o['position_text']['hi']} एक {o['name']} है।"
            return speech_ta, speech_en, speech_hi

        # Multi-object description
        cnt = len(objects)
        cnt_ta = TAMIL_NUMBERS.get(cnt, str(cnt))
        speech_ta = f"உங்கள் முன்னால் மொத்தம் {cnt_ta} பொருட்கள் உள்ளன."
        speech_en = f"A total of {cnt} objects are detected in front of you."
        speech_hi = f"आपके सामने कुल {cnt} वस्तुएँ हैं।"

        ta_clauses = []
        en_clauses = []
        hi_clauses = []

        for o in objects[:4]:
            t_name = o["tamil_name"]
            e_name = o["name"]
            pos_ta = o["position_text"]["ta"]
            pos_en = o["position_text"]["en"]
            pos_hi = o["position_text"]["hi"]

            ta_clauses.append(f"{pos_ta} {t_name}")
            en_clauses.append(f"{e_name} {pos_en}")
            hi_clauses.append(f"{pos_hi} {e_name}")

        speech_ta += " " + ", ".join(ta_clauses) + "."
        speech_en += " " + ", ".join(en_clauses) + "."
        speech_hi += " " + ", ".join(hi_clauses) + "."

        return speech_ta, speech_en, speech_hi


def get_xgt_vision_service() -> GeminiObjectRecognitionService:
    """Returns singleton instance of the XGroupOfTech Object Vision Service."""
    return GeminiObjectRecognitionService()


def get_gemini_recognition_service() -> GeminiObjectRecognitionService:
    """Backward-compatible alias for XGroupOfTech Object Vision Service."""
    return get_xgt_vision_service()
