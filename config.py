# AI Smart Assist Configuration
import os

BASE_DIR = os.path.dirname(__file__)
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(BASE_DIR, ".env"), override=False)
except Exception:
    pass

PORT = int(os.getenv("PORT", 5000))
HOST = os.getenv("HOST", "0.0.0.0")
DEBUG = os.getenv("DEBUG", "False").lower() in ["true", "1"]
AUDIO_LANG_DEFAULT = "ta"

# Guardian / Concerned Person Details
EMERGENCY_CONTACT_PHONE = os.getenv("EMERGENCY_CONTACT_PHONE", "9092175827")
EMERGENCY_CONTACT_NAME = os.getenv("EMERGENCY_CONTACT_NAME", "Guardian")
EMERGENCY_CONTACT_RELATIONSHIP = os.getenv("EMERGENCY_CONTACT_RELATIONSHIP", "Primary Contact")

# TextBee Android SMS Gateway Settings
SOS_MOCK_MODE = os.getenv("SOS_MOCK_MODE", "true").lower() in ["true", "1"]
SOS_PHONE_NUMBER = os.getenv("SOS_PHONE_NUMBER", "+919092175827")
TEXTBEE_API_KEY = os.getenv("TEXTBEE_API_KEY", "")
TEXTBEE_DEVICE_ID = os.getenv("TEXTBEE_DEVICE_ID", "")
TEXTBEE_BASE_URL = os.getenv("TEXTBEE_BASE_URL", "https://api.textbee.dev/api/v1").rstrip("/")
SMS_GATEWAY_PROVIDER = os.getenv("SMS_GATEWAY_PROVIDER", "textbee")
FAST2SMS_API_KEY = os.getenv("FAST2SMS_API_KEY", "")


def get_sos_phone_number() -> str:
    """Returns configured SOS target phone number from environment variables."""
    val = os.getenv("SOS_PHONE_NUMBER", "").strip().strip('"').strip("'")
    if val:
        return val
    return os.getenv("EMERGENCY_CONTACT_PHONE", EMERGENCY_CONTACT_PHONE).strip().strip('"').strip("'")


def get_textbee_config() -> dict:
    """Returns backend-only TextBee configuration dictionary from environment variables."""
    return {
        "api_key": os.getenv("TEXTBEE_API_KEY", "").strip().strip('"').strip("'"),
        "device_id": os.getenv("TEXTBEE_DEVICE_ID", "").strip().strip('"').strip("'"),
        "base_url": os.getenv("TEXTBEE_BASE_URL", "https://api.textbee.dev/api/v1").strip().rstrip("/"),
    }
