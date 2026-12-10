"""
TextBee Emergency SOS SMS Notification Service
Handles automated Emergency SMS dispatch via official TextBee Android Gateway API
(https://api.textbee.dev/api/v1/gateway/send-sms).
Features:
- E.164 phone validation & GPS coordinate validation
- Exact Section 6 Emergency SOS SMS message formatting
- Android gateway online/heartbeat status checking & batch delivery state inspection
- Limited retry logic with strict timeouts and sanitized logging (no API key exposure)
- Mock / simulation mode support for safe pre-production testing
"""

import os
import re
import json
import math
import uuid
import time
import socket
import logging
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime, timezone
from typing import Dict, Any, Optional, Tuple

# Load environment configuration without overriding runtime/test overrides
BASE_DIR = os.path.dirname(os.path.dirname(__file__))
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(BASE_DIR, ".env"), override=False)
except Exception:
    pass

logger = logging.getLogger("TextBeeSOS")
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("[%(asctime)s] [%(name)s] %(levelname)s: %(message)s"))
    logger.addHandler(_handler)
logger.setLevel(logging.INFO)

DEFAULT_TEXTBEE_BASE_URL = "https://api.textbee.dev/api/v1"
DEVICE_HEARTBEAT_MAX_AGE_SECONDS = 900  # 15 minutes heartbeat window
FAST2SMS_API_URL = "https://www.fast2sms.com/dev/bulkV2"
FAST2SMS_WALLET_URL = "https://www.fast2sms.com/dev/wallet"


def validate_and_normalize_indian_mobile(phone_raw: str) -> Tuple[bool, str, str]:
    """
    Validates and normalizes an Indian mobile phone number.
    Returns: (is_valid: bool, national_10: str, e164: str)
    Rules:
    - Must be a 10-digit number after stripping country code/prefixes.
    - Must start with 6, 7, 8, or 9 (TRAI National Numbering Plan).
    """
    if not phone_raw:
        return False, "", ""

    digits = re.sub(r"\D", "", str(phone_raw).strip())

    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]

    # Validate 10 digits starting with 6, 7, 8, or 9
    if len(digits) == 10 and re.match(r"^[6-9]\d{9}$", digits):
        return True, digits, f"+91{digits}"

    return False, digits, f"+91{digits}" if digits else ""


def is_mock_mode_enabled() -> bool:
    """Checks whether Mock Verification Mode is active."""
    val = os.getenv("SOS_MOCK_MODE", "true").strip().lower()
    return val in ["true", "1", "yes", "on", "mock"]


def get_fast2sms_api_key() -> str:
    """Retrieves Fast2SMS API key from smart_currency_web/.env, ensuring no stale cached key."""
    try:
        from dotenv import load_dotenv
        load_dotenv(os.path.join(BASE_DIR, ".env"), override=True)
    except Exception:
        pass
    raw_key = os.getenv("FAST2SMS_API_KEY", "")
    return raw_key.strip().strip('"').strip("'")


def send_fast2sms_emergency_alert(
    phone_raw: str,
    message: str,
    mock_mode: Optional[bool] = None,
    mock_simulate_failure: bool = False
) -> Dict[str, Any]:
    """
    Sends an Emergency SMS exclusively through the Fast2SMS API (Route: 'q').
    In Mock Mode, validates payload structure and simulates Fast2SMS API response
    WITHOUT connecting to cellular networks or calling Fast2SMS servers.
    """
    # 1. Validate Indian Mobile Number
    is_valid, national_10, e164_phone = validate_and_normalize_indian_mobile(phone_raw)
    if not is_valid:
        return {
            "sent": False,
            "is_mock": False,
            "provider": "Fast2SMS Gateway",
            "status": "INVALID_PHONE_NUMBER",
            "request_id": None,
            "recipient": national_10,
            "e164_recipient": e164_phone,
            "error": "Invalid Indian mobile number. Must be a 10-digit number starting with 6, 7, 8, or 9."
        }

    # 2. Check Fast2SMS API Key Presence
    api_key = get_fast2sms_api_key()
    if not api_key:
        return {
            "sent": False,
            "is_mock": False,
            "provider": "Fast2SMS Gateway",
            "status": "CONFIG_ERROR",
            "request_id": None,
            "recipient": national_10,
            "e164_recipient": e164_phone,
            "error": "FAST2SMS_API_KEY is not configured in environment variables."
        }

    effective_mock = is_mock_mode_enabled() if mock_mode is None else mock_mode

    # 3. Mock Verification Mode (Zero real SMS sent)
    if effective_mock:
        if mock_simulate_failure:
            return {
                "sent": False,
                "is_mock": True,
                "provider": "Fast2SMS (Simulation Mode)",
                "status": "SIMULATED_FAILURE",
                "request_id": None,
                "recipient": national_10,
                "e164_recipient": e164_phone,
                "error": "Simulated Fast2SMS Gateway failure in Mock Mode."
            }

        mock_req_id = f"MOCK-F2S-{uuid.uuid4().hex[:8].upper()}"
        # Security: Do NOT log the API key or sensitive data
        print(f"[SOS FAST2SMS] [MOCK MODE] SMS validated for +91 {national_10} (Request ID: {mock_req_id}) - NOT SENT TO CARRIER.")
        return {
            "sent": True,
            "is_mock": True,
            "provider": "Fast2SMS (Simulation Mode)",
            "status": "SIMULATED – Message generated but NOT sent over cellular network",
            "request_id": mock_req_id,
            "recipient": national_10,
            "e164_recipient": e164_phone,
            "error": None
        }

    # 4. Live Fast2SMS Dispatch (Route: 'q' Quick SMS)
    payload = {
        "route": "q",
        "message": message,
        "language": "english",
        "flash": 0,
        "numbers": national_10
    }

    try:
        data_bytes = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            FAST2SMS_API_URL,
            data=data_bytes,
            headers={
                "authorization": api_key,
                "Content-Type": "application/json",
                "User-Agent": "SmartAssist-Fast2SMS/1.0"
            }
        )

        # 10-second timeout to handle carrier latency gracefully
        with urllib.request.urlopen(req, timeout=10) as response:
            res_body = response.read().decode("utf-8")
            res_json = json.loads(res_body)

            if res_json.get("return") is True:
                req_id = res_json.get("request_id") or f"F2S-{uuid.uuid4().hex[:6].upper()}"
                return {
                    "sent": True,
                    "is_mock": False,
                    "provider": "Fast2SMS Cellular Gateway",
                    "status": "ACCEPTED_BY_PROVIDER",
                    "request_id": str(req_id),
                    "recipient": national_10,
                    "e164_recipient": e164_phone,
                    "error": None
                }
            else:
                raw_msg = res_json.get("message", "Fast2SMS rejected request")
                err_text = " ".join(raw_msg) if isinstance(raw_msg, list) else str(raw_msg)
                return {
                    "sent": False,
                    "is_mock": False,
                    "provider": "Fast2SMS Cellular Gateway",
                    "status": "PROVIDER_REJECTED",
                    "request_id": None,
                    "recipient": national_10,
                    "e164_recipient": e164_phone,
                    "error": err_text
                }

    except urllib.error.HTTPError as http_err:
        err_body = http_err.read().decode("utf-8") if http_err.fp else ""
        error_msg = f"Fast2SMS HTTP {http_err.code}"
        try:
            err_json = json.loads(err_body)
            if "message" in err_json:
                error_msg += f": {err_json['message']}"
        except Exception:
            if err_body:
                error_msg += f": {err_body[:100]}"

        return {
            "sent": False,
            "is_mock": False,
            "provider": "Fast2SMS Cellular Gateway",
            "status": f"HTTP_{http_err.code}",
            "request_id": None,
            "recipient": national_10,
            "e164_recipient": e164_phone,
            "error": error_msg
        }

    except (urllib.error.URLError, socket.timeout) as net_err:
        return {
            "sent": False,
            "is_mock": False,
            "provider": "Fast2SMS Cellular Gateway",
            "status": "NETWORK_TIMEOUT",
            "request_id": None,
            "recipient": national_10,
            "e164_recipient": e164_phone,
            "error": f"Network timeout while connecting to Fast2SMS: {net_err}"
        }

    except Exception as e:
        return {
            "sent": False,
            "is_mock": False,
            "provider": "Fast2SMS Cellular Gateway",
            "status": "EXECUTION_ERROR",
            "request_id": None,
            "recipient": national_10,
            "e164_recipient": e164_phone,
            "error": str(e)
        }


def check_fast2sms_wallet() -> Dict[str, Any]:
    """
    Checks Fast2SMS account wallet balance and API key validity.
    Queries official endpoint: POST https://www.fast2sms.com/dev/wallet
    Sends only authorization header without Bearer, key not in URL.
    """
    api_key = get_fast2sms_api_key()
    if not api_key:
        return {
            "valid": False,
            "wallet_balance": "0.00",
            "sms_count": 0,
            "error": "FAST2SMS_API_KEY is not configured in .env."
        }

    try:
        url = FAST2SMS_WALLET_URL
        req = urllib.request.Request(
            url,
            data=b"",
            headers={
                "authorization": api_key,
                "User-Agent": "SmartAssist-Fast2SMS/1.0"
            },
            method="POST"
        )
        with urllib.request.urlopen(req, timeout=10) as response:
            res_body = response.read().decode("utf-8")
            res_json = json.loads(res_body)
            if res_json.get("return") is True:
                return {
                    "valid": True,
                    "wallet_balance": str(res_json.get("wallet", "0.00")),
                    "sms_count": int(res_json.get("sms_count", 0)),
                    "error": None
                }
            else:
                return {
                    "valid": False,
                    "wallet_balance": "0.00",
                    "sms_count": 0,
                    "error": res_json.get("message", "Fast2SMS wallet inquiry failed.")
                }
    except urllib.error.HTTPError as http_err:
        err_body = http_err.read().decode("utf-8") if http_err.fp else ""
        err_msg = f"HTTP {http_err.code}"
        try:
            err_json = json.loads(err_body)
            if "message" in err_json:
                err_msg += f" (Status {err_json.get('status_code')}): {err_json.get('message')}"
        except Exception:
            if err_body:
                err_msg += f": {err_body[:80]}"
        return {
            "valid": False,
            "wallet_balance": "0.00",
            "sms_count": 0,
            "error": err_msg
        }
    except Exception as e:
        return {
            "valid": False,
            "wallet_balance": "0.00",
            "sms_count": 0,
            "error": f"Network error during balance check: {e}"
        }


def send_controlled_live_test_sms(phone_raw: str, message: str) -> Dict[str, Any]:
    """
    Executes a single controlled real live SMS test via Fast2SMS.
    Forces mock_mode=False strictly for this explicit invocation.
    Records provider response, request_id, and updated wallet balance.
    """
    result = send_fast2sms_emergency_alert(phone_raw, message, mock_mode=False)
    wallet_info = check_fast2sms_wallet()
    result["wallet_after"] = wallet_info.get("wallet_balance")
    result["sms_count_after"] = wallet_info.get("sms_count")
    return result


# =========================================================================
# TEXTBEE ANDROID SMS GATEWAY EMERGENCY SOS INTEGRATION
# =========================================================================

def get_textbee_credentials() -> Tuple[str, str, str]:
    """
    Retrieves TextBee gateway credentials exclusively from backend env variables.
    Returns: (api_key, device_id, base_url)
    """
    api_key = os.getenv("TEXTBEE_API_KEY", "").strip().strip('"').strip("'")
    device_id = os.getenv("TEXTBEE_DEVICE_ID", "").strip().strip('"').strip("'")
    base_url = os.getenv("TEXTBEE_BASE_URL", DEFAULT_TEXTBEE_BASE_URL).strip().strip('"').strip("'").rstrip("/")
    if not base_url:
        base_url = DEFAULT_TEXTBEE_BASE_URL
    return api_key, device_id, base_url


def validate_and_normalize_sos_phone(phone_raw: str) -> Tuple[bool, str, str]:
    """
    Validates and normalizes the target SOS phone number into E.164 format.
    Supports Indian 10-digit/12-digit numbers as well as general E.164 (+<country><number>).
    Returns: (is_valid: bool, key_id: str, e164: str)
    """
    if not phone_raw:
        return False, "", ""

    raw = str(phone_raw).strip()
    is_in_valid, nat_10, in_e164 = validate_and_normalize_indian_mobile(raw)
    if is_in_valid:
        return True, nat_10, in_e164

    cleaned = re.sub(r"[\s\-()]", "", raw)
    if re.match(r"^\+[1-9]\d{7,14}$", cleaned):
        return True, cleaned.lstrip("+"), cleaned

    return False, "", ""


def mask_phone_for_log(phone_str: str) -> str:
    """Masks phone number in logs to avoid exposing PII while aiding debugging."""
    if not phone_str:
        return "***"
    if len(phone_str) <= 4:
        return "****"
    return f"{phone_str[:-4].replace(phone_str[3:-4], '*' * max(0, len(phone_str) - 7))}{phone_str[-4:]}"


def validate_gps_coordinates(lat: Optional[Any], lng: Optional[Any]) -> Tuple[bool, Optional[float], Optional[float], Optional[str]]:
    """
    Validates optional GPS coordinates.
    Returns: (has_valid_gps, parsed_lat, parsed_lng, validation_error)
    - If lat/lng are both None or empty string: (False, None, None, None)
    - If only one is provided or values are invalid/out-of-range: (False, None, None, error_msg)
    """
    if (lat is None or lat == "") and (lng is None or lng == ""):
        return False, None, None, None

    if lat is None or lng is None or lat == "" or lng == "":
        return False, None, None, "Both latitude and longitude must be provided together."

    if isinstance(lat, bool) or isinstance(lng, bool):
        return False, None, None, "Latitude and longitude must be numeric values."

    try:
        plat = float(lat)
        plng = float(lng)
    except (ValueError, TypeError):
        return False, None, None, "Latitude and longitude must be valid numbers."

    if not (math.isfinite(plat) and math.isfinite(plng)):
        return False, None, None, "Latitude and longitude must be finite numbers."

    if not (-90.0 <= plat <= 90.0) or not (-180.0 <= plng <= 180.0):
        return False, None, None, "GPS coordinates out of valid geographic range."

    # Treat exact (0, 0) as unavailable sentinel
    if abs(plat) < 0.0001 and abs(plng) < 0.0001:
        return False, None, None, None

    return True, round(plat, 6), round(plng, 6), None


def format_sos_sms_message(
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    route_alert: Optional[Dict[str, Any]] = None
) -> Tuple[str, bool, Optional[str]]:
    """
    Formats the Emergency SOS SMS message.
    Supports standard manual SOS alerts as well as Public Mode route deviation alerts.
    """
    has_gps, plat, plng, _ = validate_gps_coordinates(lat, lng)
    if has_gps and plat is not None and plng is not None:
        maps_link = f"https://www.google.com/maps?q={plat:.6f},{plng:.6f}"
        location_line = maps_link
    else:
        maps_link = None
        location_line = "Location unavailable."

    if isinstance(route_alert, dict) and str(route_alert.get("trigger", "")).upper() == "ROUTE_DEVIATION":
        route_name = str(route_alert.get("route_name") or "Configured Safe Route").strip()
        dev_meters = route_alert.get("deviation_meters")
        dev_text = f" (~{int(round(float(dev_meters)))}m off-route)" if dev_meters is not None else ""
        msg = (
            "EMERGENCY SOS ALERT! (ROUTE DEVIATION)\n\n"
            f"A visually impaired user moved outside their Public safe route: {route_name}{dev_text}.\n\n"
            "Current Location:\n"
            f"{location_line}\n\n"
            "Please contact them immediately.\n\n"
            "This is an automated route safety alert."
        )
    else:
        msg = (
            "EMERGENCY SOS ALERT!\n\n"
            "A visually impaired person needs immediate assistance.\n\n"
            "Current Location:\n"
            f"{location_line}\n\n"
            "Please contact them immediately.\n\n"
            "This is an automated emergency alert."
        )
    return msg, has_gps, maps_link


def _parse_iso_heartbeat_age(heartbeat_str: Optional[str]) -> Optional[float]:
    """Parses ISO 8601 heartbeat string into age in seconds, or None if unparseable."""
    if not heartbeat_str:
        return None
    try:
        cleaned = str(heartbeat_str).strip()
        if cleaned.endswith("Z"):
            cleaned = cleaned[:-1] + "+00:00"
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds())
    except Exception:
        return None


def _textbee_http_json(
    url: str,
    api_key: str,
    method: str = "GET",
    payload: Optional[Dict[str, Any]] = None,
    timeout: int = 8
) -> Tuple[int, Dict[str, Any]]:
    """Low-level TextBee HTTP JSON helper that never logs API secrets."""
    data_bytes = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {
        "x-api-key": api_key,
        "Content-Type": "application/json",
        "User-Agent": "SmartAssist-TextBeeSOS/1.0"
    }
    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        status_code = getattr(resp, "status", 200)
        body = resp.read().decode("utf-8")
        return status_code, json.loads(body) if body else {}


def check_textbee_device_status(
    api_key: str,
    device_id: str = "",
    base_url: str = DEFAULT_TEXTBEE_BASE_URL,
    mock_mode: Optional[bool] = None,
    mock_gateway_offline: bool = False
) -> Dict[str, Any]:
    """
    Checks TextBee Android device status via GET /gateway/devices.
    Returns online status, resolved deviceId, and human-readable status detail.
    """
    effective_mock = is_mock_mode_enabled() if mock_mode is None else mock_mode
    if effective_mock:
        if mock_gateway_offline:
            return {
                "checked": True,
                "gateway_online": False,
                "device_id": device_id or "MOCK-DEVICE-01",
                "status": "OFFLINE",
                "detail": "Simulated Android SMS gateway is offline."
            }
        return {
            "checked": True,
            "gateway_online": True,
            "device_id": device_id or "MOCK-DEVICE-01",
            "status": "ONLINE",
            "detail": "Simulated Android SMS gateway is online."
        }

    if not api_key:
        return {
            "checked": False,
            "gateway_online": False,
            "device_id": device_id or None,
            "status": "CONFIG_ERROR",
            "detail": "TEXTBEE_API_KEY is not configured."
        }

    url = f"{base_url.rstrip('/')}/gateway/devices"
    try:
        _, res_json = _textbee_http_json(url, api_key, method="GET", timeout=5)
        raw_devices = res_json.get("data") if isinstance(res_json, dict) else res_json
        if isinstance(raw_devices, dict) and "devices" in raw_devices:
            raw_devices = raw_devices["devices"]
        if not isinstance(raw_devices, list):
            raw_devices = []

        if not raw_devices:
            return {
                "checked": True,
                "gateway_online": False,
                "device_id": device_id or None,
                "status": "NO_DEVICES_REGISTERED",
                "detail": "No Android SMS gateway device registered in TextBee."
            }

        target_dev = None
        if device_id:
            for d in raw_devices:
                if str(d.get("_id") or d.get("id") or d.get("deviceId") or "") == device_id:
                    target_dev = d
                    break
            if target_dev is None:
                return {
                    "checked": True,
                    "gateway_online": False,
                    "device_id": device_id,
                    "status": "DEVICE_NOT_FOUND",
                    "detail": "Configured TextBee Android device ID was not found."
                }
        else:
            # Prefer enabled device with latest heartbeat
            enabled_devs = [d for d in raw_devices if d.get("enabled", True)]
            target_dev = enabled_devs[0] if enabled_devs else raw_devices[0]

        resolved_id = str(target_dev.get("_id") or target_dev.get("id") or target_dev.get("deviceId") or device_id or "")
        enabled = bool(target_dev.get("enabled", True))
        explicit_online = target_dev.get("isOnline")
        heartbeat = target_dev.get("lastHeartbeat") or target_dev.get("updatedAt")
        age_sec = _parse_iso_heartbeat_age(heartbeat)

        if not enabled:
            return {
                "checked": True,
                "gateway_online": False,
                "device_id": resolved_id,
                "status": "DEVICE_DISABLED",
                "detail": "Android SMS gateway device is disabled."
            }

        if explicit_online is False:
            return {
                "checked": True,
                "gateway_online": False,
                "device_id": resolved_id,
                "status": "OFFLINE",
                "detail": "Android SMS gateway reports offline status."
            }

        if age_sec is not None and age_sec > DEVICE_HEARTBEAT_MAX_AGE_SECONDS:
            return {
                "checked": True,
                "gateway_online": False,
                "device_id": resolved_id,
                "status": "HEARTBEAT_STALE",
                "detail": f"Android SMS gateway appears offline (last heartbeat {int(age_sec)}s ago)."
            }

        return {
            "checked": True,
            "gateway_online": True,
            "device_id": resolved_id,
            "status": "ONLINE",
            "detail": "Android SMS gateway is active."
        }

    except urllib.error.HTTPError as http_err:
        return {
            "checked": False,
            "gateway_online": None,
            "device_id": device_id or None,
            "status": f"HTTP_{http_err.code}",
            "detail": f"Unable to verify Android gateway status (HTTP {http_err.code})."
        }
    except Exception as err:
        return {
            "checked": False,
            "gateway_online": None,
            "device_id": device_id or None,
            "status": "CHECK_ERROR",
            "detail": f"Device status check unavailable: {type(err).__name__}"
        }


def check_textbee_batch_status(
    api_key: str,
    device_id: str,
    sms_batch_id: str,
    base_url: str = DEFAULT_TEXTBEE_BASE_URL
) -> Optional[str]:
    """
    Queries GET /gateway/devices/{id}/sms-batch/{smsBatchId} once to refine delivery_state.
    Returns one of: SMS_DELIVERED, SMS_SENT, API_ACCEPTED, FAILED, or None if unavailable.
    """
    if not (api_key and device_id and sms_batch_id):
        return None
    url = f"{base_url.rstrip('/')}/gateway/devices/{urllib.parse.quote(device_id)}/sms-batch/{urllib.parse.quote(sms_batch_id)}"
    try:
        _, res_json = _textbee_http_json(url, api_key, method="GET", timeout=4)
        data = res_json.get("data") if isinstance(res_json, dict) else res_json
        messages = []
        if isinstance(data, dict):
            messages = data.get("messages") or data.get("sms") or []
            batch_status = str(data.get("status") or "").lower()
        elif isinstance(data, list):
            messages = data
            batch_status = ""
        else:
            batch_status = ""

        statuses = [str(m.get("status") or "").lower() for m in messages if isinstance(m, dict)]
        if batch_status:
            statuses.append(batch_status)

        if any(s == "delivered" for s in statuses):
            return "SMS_DELIVERED"
        if any(s in ("sent", "dispatched") for s in statuses):
            return "SMS_SENT"
        if statuses and all(s == "failed" for s in statuses):
            return "FAILED"
        if any(s == "pending" for s in statuses):
            return "API_ACCEPTED"
    except Exception:
        return None
    return None


def send_textbee_sos_sms(
    phone_raw: str,
    message: str,
    mock_mode: Optional[bool] = None,
    mock_simulate_failure: bool = False,
    mock_gateway_offline: bool = False,
    mock_delivery_state: str = "API_ACCEPTED",
    max_retries: int = 2
) -> Dict[str, Any]:
    """
    Sends an Emergency SOS SMS through the official TextBee Android Gateway API.
    - Endpoint: POST {base_url}/gateway/send-sms
    - Auth header: x-api-key
    - Checks Android device status, performs bounded retries on transient failures,
      distinguishes API_ACCEPTED / SMS_SENT / SMS_DELIVERED / GATEWAY_OFFLINE / FAILED,
      and never logs API secrets.
    """
    is_valid, _, e164_phone = validate_and_normalize_sos_phone(phone_raw)
    if not is_valid:
        logger.warning("[SOS TEXTBEE] Rejected invalid emergency phone number.")
        return {
            "success": False,
            "api_accepted": False,
            "delivery_state": "FAILED",
            "gateway_online": False,
            "sms_batch_id": None,
            "is_mock": False,
            "provider": "TextBee Android SMS Gateway",
            "recipient": e164_phone,
            "error": "Invalid emergency phone number configured."
        }

    api_key, device_id, base_url = get_textbee_credentials()
    effective_mock = is_mock_mode_enabled() if mock_mode is None else mock_mode
    masked_phone = mask_phone_for_log(e164_phone)

    # 1. Mock / Test Mode (No real SMS sent over cellular network)
    if effective_mock:
        dev_status = check_textbee_device_status(
            api_key="",
            device_id=device_id,
            base_url=base_url,
            mock_mode=True,
            mock_gateway_offline=mock_gateway_offline
        )
        if mock_simulate_failure:
            logger.warning(f"[SOS TEXTBEE] [MOCK] Simulated SMS API failure for {masked_phone}.")
            return {
                "success": False,
                "api_accepted": False,
                "delivery_state": "FAILED",
                "gateway_online": dev_status.get("gateway_online", True),
                "sms_batch_id": None,
                "is_mock": True,
                "provider": "TextBee Android SMS Gateway (Mock)",
                "recipient": e164_phone,
                "error": "Simulated TextBee API failure in mock mode."
            }

        if not dev_status.get("gateway_online", False):
            logger.warning(f"[SOS TEXTBEE] [MOCK] Gateway offline for {masked_phone}.")
            return {
                "success": False,
                "api_accepted": False,
                "delivery_state": "GATEWAY_OFFLINE",
                "gateway_online": False,
                "sms_batch_id": None,
                "is_mock": True,
                "provider": "TextBee Android SMS Gateway (Mock)",
                "recipient": e164_phone,
                "error": dev_status.get("detail", "Android SMS gateway is offline.")
            }

        allowed_mock_states = {"API_ACCEPTED", "SMS_SENT", "SMS_DELIVERED"}
        state = mock_delivery_state if mock_delivery_state in allowed_mock_states else "API_ACCEPTED"
        mock_batch_id = f"MOCK-TB-{uuid.uuid4().hex[:10].upper()}"
        logger.info(f"[SOS TEXTBEE] [MOCK] Accepted SOS SMS for {masked_phone} (batch={mock_batch_id}, state={state}).")
        return {
            "success": True,
            "api_accepted": True,
            "delivery_state": state,
            "gateway_online": True,
            "sms_batch_id": mock_batch_id,
            "is_mock": True,
            "provider": "TextBee Android SMS Gateway (Mock)",
            "recipient": e164_phone,
            "error": None
        }

    # 2. Live Mode Configuration Check
    if not api_key:
        logger.error("[SOS TEXTBEE] TEXTBEE_API_KEY is not configured in environment.")
        return {
            "success": False,
            "api_accepted": False,
            "delivery_state": "FAILED",
            "gateway_online": False,
            "sms_batch_id": None,
            "is_mock": False,
            "provider": "TextBee Android SMS Gateway",
            "recipient": e164_phone,
            "error": "TEXTBEE_API_KEY is not configured on backend."
        }

    # 3. Check Android Gateway Online Status before dispatch
    dev_status = check_textbee_device_status(
        api_key=api_key,
        device_id=device_id,
        base_url=base_url,
        mock_mode=False
    )
    resolved_device_id = dev_status.get("device_id") or device_id
    gateway_online = dev_status.get("gateway_online")

    # 4. Dispatch SMS via TextBee with bounded retries on transient failures
    send_url = f"{base_url}/gateway/send-sms"
    payload: Dict[str, Any] = {
        "recipients": [e164_phone],
        "message": message
    }
    if resolved_device_id:
        payload["deviceId"] = resolved_device_id

    attempts = max(1, min(int(max_retries), 3))
    last_error = None
    res_json: Optional[Dict[str, Any]] = None

    for attempt in range(1, attempts + 1):
        try:
            http_status, res_json = _textbee_http_json(
                send_url,
                api_key=api_key,
                method="POST",
                payload=payload,
                timeout=8
            )
            logger.info(f"[SOS TEXTBEE] POST send-sms attempt {attempt} HTTP {http_status} for {masked_phone}.")
            last_error = None
            break
        except urllib.error.HTTPError as http_err:
            err_body = ""
            try:
                err_body = http_err.read().decode("utf-8") if http_err.fp else ""
            except Exception:
                pass
            err_detail = f"TextBee HTTP {http_err.code}"
            try:
                err_json = json.loads(err_body)
                msg = err_json.get("message") or err_json.get("error")
                if msg:
                    err_detail += f": {msg}"
            except Exception:
                if err_body:
                    err_detail += f": {err_body[:120]}"

            last_error = err_detail
            logger.warning(f"[SOS TEXTBEE] Attempt {attempt} failed for {masked_phone}: {err_detail}")

            # Retry only on transient 5xx / 429 errors
            if http_err.code in (429, 500, 502, 503, 504) and attempt < attempts:
                time.sleep(0.5)
                continue
            break
        except (urllib.error.URLError, socket.timeout, TimeoutError) as net_err:
            last_error = f"Network/timeout error connecting to TextBee: {type(net_err).__name__}"
            logger.warning(f"[SOS TEXTBEE] Attempt {attempt} network failure for {masked_phone}: {last_error}")
            if attempt < attempts:
                time.sleep(0.5)
                continue
            break
        except Exception as exc:
            last_error = f"Unexpected TextBee error: {type(exc).__name__}"
            logger.error(f"[SOS TEXTBEE] Unexpected error on attempt {attempt}: {last_error}")
            break

    if last_error is not None or res_json is None:
        final_state = "GATEWAY_OFFLINE" if gateway_online is False else "FAILED"
        return {
            "success": False,
            "api_accepted": False,
            "delivery_state": final_state,
            "gateway_online": bool(gateway_online) if gateway_online is not None else False,
            "sms_batch_id": None,
            "is_mock": False,
            "provider": "TextBee Android SMS Gateway",
            "recipient": e164_phone,
            "error": last_error or "Failed to reach TextBee gateway."
        }

    # Parse TextBee response: {"data": {"success": true, "smsBatchId": "...", ...}}
    data_block = res_json.get("data") if isinstance(res_json, dict) and isinstance(res_json.get("data"), dict) else res_json
    sms_batch_id = (data_block.get("smsBatchId") or data_block.get("batchId") or data_block.get("id")) if isinstance(data_block, dict) else None
    api_ok = bool(data_block.get("success", True)) if isinstance(data_block, dict) else True

    if not api_ok:
        err_msg = (data_block.get("message") if isinstance(data_block, dict) else None) or "TextBee rejected SMS request."
        logger.warning(f"[SOS TEXTBEE] API rejected dispatch for {masked_phone}: {err_msg}")
        return {
            "success": False,
            "api_accepted": False,
            "delivery_state": "FAILED",
            "gateway_online": bool(gateway_online) if gateway_online is not None else False,
            "sms_batch_id": sms_batch_id,
            "is_mock": False,
            "provider": "TextBee Android SMS Gateway",
            "recipient": e164_phone,
            "error": err_msg
        }

    # Check if Android gateway is offline (Section 8: do not falsely report delivered/sent)
    if gateway_online is False:
        logger.warning(
            f"[SOS TEXTBEE] Queued batch={sms_batch_id} for {masked_phone}, but Android gateway is OFFLINE ({dev_status.get('status')})."
        )
        return {
            "success": False,
            "api_accepted": True,
            "delivery_state": "GATEWAY_OFFLINE",
            "gateway_online": False,
            "sms_batch_id": str(sms_batch_id) if sms_batch_id else None,
            "is_mock": False,
            "provider": "TextBee Android SMS Gateway",
            "recipient": e164_phone,
            "error": dev_status.get("detail", "Android SMS gateway is offline. Message queued but cannot be confirmed sent.")
        }

    # Briefly check batch status to distinguish API_ACCEPTED vs SMS_SENT vs SMS_DELIVERED
    delivery_state = "API_ACCEPTED"
    if resolved_device_id and sms_batch_id:
        time.sleep(0.4)
        checked_state = check_textbee_batch_status(
            api_key=api_key,
            device_id=resolved_device_id,
            sms_batch_id=str(sms_batch_id),
            base_url=base_url
        )
        if checked_state == "FAILED":
            logger.warning(f"[SOS TEXTBEE] Batch {sms_batch_id} reported FAILED.")
            return {
                "success": False,
                "api_accepted": True,
                "delivery_state": "FAILED",
                "gateway_online": bool(gateway_online) if gateway_online is not None else True,
                "sms_batch_id": str(sms_batch_id),
                "is_mock": False,
                "provider": "TextBee Android SMS Gateway",
                "recipient": e164_phone,
                "error": "Android SMS gateway failed to send SMS."
            }
        elif checked_state in ("API_ACCEPTED", "SMS_SENT", "SMS_DELIVERED"):
            delivery_state = checked_state

    logger.info(
        f"[SOS TEXTBEE] Dispatch complete for {masked_phone}: state={delivery_state}, batch={sms_batch_id}, gateway_online={gateway_online}."
    )
    return {
        "success": True,
        "api_accepted": True,
        "delivery_state": delivery_state,
        "gateway_online": True if gateway_online is None else bool(gateway_online),
        "sms_batch_id": str(sms_batch_id) if sms_batch_id else None,
        "is_mock": False,
        "provider": "TextBee Android SMS Gateway",
        "recipient": e164_phone,
        "error": None
    }


# =========================================================================
# TELEGRAM BOT SOS ALERT INTEGRATION (Instant Real Alerts + Location Pin)
# =========================================================================

def _telegram_api_request(bot_token: str, method: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Calls Telegram Bot HTTP API with sanitized error handling (never exposes token)."""
    token = (bot_token or "").strip()
    if not token:
        return {"ok": False, "error": "Telegram Bot Token missing"}

    url = f"https://api.telegram.org/bot{token}/{method}"
    try:
        if payload is not None:
            raw = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                url,
                data=raw,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
        else:
            req = urllib.request.Request(url, method="GET")

        with urllib.request.urlopen(req, timeout=8) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        return body if isinstance(body, dict) else {"ok": False, "error": "Invalid Telegram API response"}
    except urllib.error.HTTPError as err:
        try:
            err_body = json.loads(err.read().decode("utf-8"))
            desc = err_body.get("description") or f"HTTP {err.code}"
        except Exception:
            desc = f"Telegram HTTP error {err.code}"
        return {"ok": False, "error": desc}
    except Exception as err:
        return {"ok": False, "error": f"Telegram network error: {type(err).__name__}"}


def verify_telegram_bot_token(bot_token: str) -> Dict[str, Any]:
    """Verifies Telegram Bot token via getMe and returns bot username."""
    res = _telegram_api_request(bot_token, "getMe")
    if res.get("ok") and isinstance(res.get("result"), dict):
        username = res["result"].get("username") or res["result"].get("first_name") or "TelegramBot"
        return {"ok": True, "bot_username": f"@{username}" if not str(username).startswith("@") else username}
    return {"ok": False, "error": res.get("error") or "Invalid Telegram Bot Token"}


def detect_telegram_chat_id(bot_token: str) -> Dict[str, Any]:
    """Finds the latest chat_id that sent /start or a message to the Telegram Bot."""
    res = _telegram_api_request(bot_token, "getUpdates")
    if not res.get("ok"):
        return {"ok": False, "error": res.get("error") or "Failed to fetch updates"}

    updates = res.get("result") or []
    for item in reversed(updates):
        msg = item.get("message") or item.get("edited_message") or item.get("channel_post") or {}
        chat = msg.get("chat") or {}
        cid = chat.get("id")
        if cid is not None:
            label = chat.get("title") or chat.get("username") or chat.get("first_name") or str(cid)
            return {"ok": True, "chat_id": str(cid), "chat_label": str(label)}

    return {
        "ok": False,
        "error": "No messages found yet. Open your bot in Telegram, press Start or send 'Hi', then click Auto Find again."
    }


def send_telegram_sos_alert(
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    route_alert: Optional[Dict[str, Any]] = None,
    bot_token: Optional[str] = None,
    chat_id: Optional[str] = None,
    custom_text: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Sends an Emergency SOS alert message + live GPS pin directly to Telegram Bot chat.
    """
    from config import get_telegram_config
    cfg = get_telegram_config()
    token = (bot_token if bot_token is not None else cfg.get("bot_token", "")).strip()
    target_chat = (chat_id if chat_id is not None else cfg.get("chat_id", "")).strip()

    if not token or not target_chat:
        return {
            "success": False,
            "configured": False,
            "delivery_state": "NOT_CONFIGURED",
            "provider": "Telegram Bot",
            "error": "Telegram Bot Token or Chat ID is not configured yet.",
        }

    msg_text, has_gps, maps_link = format_sos_sms_message(lat, lng, route_alert=route_alert)
    if custom_text:
        msg_text = custom_text

    send_res = _telegram_api_request(token, "sendMessage", {
        "chat_id": target_chat,
        "text": msg_text,
        "disable_web_page_preview": False,
    })

    if not send_res.get("ok"):
        logger.warning(f"[SOS TELEGRAM] Send failed: {send_res.get('error')}")
        return {
            "success": False,
            "configured": True,
            "delivery_state": "FAILED",
            "provider": "Telegram Bot",
            "error": send_res.get("error") or "Telegram API failed to send message.",
        }

    msg_id = (send_res.get("result") or {}).get("message_id")
    # Also send native Telegram Location Pin when valid GPS coordinates exist
    if has_gps and lat is not None and lng is not None:
        _telegram_api_request(token, "sendLocation", {
            "chat_id": target_chat,
            "latitude": float(lat),
            "longitude": float(lng),
        })

    logger.info(f"[SOS TELEGRAM] Alert delivered to Telegram chat (msg_id={msg_id}).")
    return {
        "success": True,
        "configured": True,
        "delivery_state": "TELEGRAM_SENT",
        "provider": "Telegram Bot",
        "message_id": str(msg_id) if msg_id is not None else None,
        "maps_link": maps_link,
        "error": None,
    }



