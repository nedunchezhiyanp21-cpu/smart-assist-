"""
AI Engine Package
assistive AI modules:
- camera_processor: Camera feed decoding & preprocessing
- currency_detector: Indian Banknote Recognition & Multi-Currency Cash Calculator
- suspicious_screener: Fake/Suspicious Banknote Security Screening
- object_detector: Real-Time Object Recognition
- bill_verifier: Smart Bill Reading & Price Summation
"""

from ai_engine.camera_processor import decode_image_base64, encode_image_base64
from ai_engine.currency_detector import analyze_currency_frame
from ai_engine.suspicious_screener import screen_banknote
from ai_engine.object_detector import detect_objects_in_frame, hybrid_detect_objects
from ai_engine.gemini_object_recognition import get_gemini_recognition_service
from ai_engine.bill_verifier import parse_and_verify_bill_text

__all__ = [
    "decode_image_base64",
    "encode_image_base64",
    "analyze_currency_frame",
    "screen_banknote",
    "detect_objects_in_frame",
    "hybrid_detect_objects",
    "get_gemini_recognition_service",
    "parse_and_verify_bill_text"
]
