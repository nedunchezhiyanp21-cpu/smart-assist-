"""
XGroupOfTech Vision Engine Package
In-house assistive vision & speech modules:
- camera_processor: Frame decoding & preprocessing
- currency_detector: Indian Banknote Recognition & Multi-Currency Cash Calculator
- xgt_currency_vision: XGroupOfTech Cloud Currency Vision Engine
- suspicious_screener: Banknote Security Screening
- object_detector: Real-Time Object Recognition & Spatial Localization
- xgt_object_vision: XGroupOfTech Cloud Vision Engine
- bill_verifier: Smart Bill Reading & Price Summation
"""

from core_engine.camera_processor import decode_image_base64, encode_image_base64
from core_engine.currency_detector import analyze_currency_frame
from core_engine.suspicious_screener import screen_banknote
from core_engine.object_detector import detect_objects_in_frame, hybrid_detect_objects
from core_engine.xgt_object_vision import get_xgt_vision_service
from core_engine.bill_verifier import parse_and_verify_bill_text
from core_engine.smart_payment import (
    get_payment_dashboard_state,
    decode_payment_qr,
    prepare_payment_confirmation,
    authorize_payment_handoff,
)

__all__ = [
    "decode_image_base64",
    "encode_image_base64",
    "analyze_currency_frame",
    "screen_banknote",
    "detect_objects_in_frame",
    "hybrid_detect_objects",
    "get_xgt_vision_service",
    "parse_and_verify_bill_text",
    "get_payment_dashboard_state",
    "decode_payment_qr",
    "prepare_payment_confirmation",
    "authorize_payment_handoff",
]
