"""
AI Camera Stream & Frame Processing Engine
Handles: Base64 decoding, resolution normalization, blur detection, and frame enhancement
for all camera-driven assistive modules.
"""

import cv2
import numpy as np
import base64
from typing import Tuple, Dict, Any, Optional


def decode_image_base64(base64_str: str) -> Optional[np.ndarray]:
    """
    Decodes an incoming base64 camera data URL or raw base64 string
    into an OpenCV BGR numpy array.
    """
    if not base64_str:
        return None
    try:
        if "," in base64_str:
            base64_str = base64_str.split(",")[1]
        img_bytes = base64.b64decode(base64_str)
        nparr = np.frombuffer(img_bytes, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        return img
    except Exception as e:
        print(f"[CameraProcessor] Decode error: {e}")
        return None


def encode_image_base64(img_bgr: np.ndarray, quality: int = 85) -> str:
    """
    Encodes an OpenCV BGR image into a base64 JPEG data URL string.
    """
    try:
        success, buffer = cv2.imencode(".jpg", img_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
        if not success:
            return ""
        b64_str = base64.b64encode(buffer.tobytes()).decode("utf-8")
        return f"data:image/jpeg;base64,{b64_str}"
    except Exception as e:
        print(f"[CameraProcessor] Encode error: {e}")
        return ""


def check_frame_blur(img_bgr: np.ndarray, threshold: float = 25.0) -> Tuple[bool, float]:
    """
    Measures frame sharpness using Laplacian variance.
    Returns (is_sharp: bool, variance_score: float).
    """
    if img_bgr is None or img_bgr.size == 0:
        return False, 0.0
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    variance = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    return variance >= threshold, round(variance, 2)


def resize_frame_max(img_bgr: np.ndarray, max_dimension: int = 1280) -> np.ndarray:
    """
    Maintains aspect ratio while bounding maximum dimension for optimal neural inference.
    """
    if img_bgr is None or img_bgr.size == 0:
        return img_bgr
    h, w = img_bgr.shape[:2]
    if max(h, w) > max_dimension:
        scale = max_dimension / float(max(h, w))
        new_w, new_h = int(w * scale), int(h * scale)
        return cv2.resize(img_bgr, (new_w, new_h), interpolation=cv2.INTER_AREA)
    return img_bgr


def enhance_frame_contrast(img_bgr: np.ndarray) -> np.ndarray:
    """
    Applies CLAHE (Contrast Limited Adaptive Histogram Equalization)
    to enhance banknote security watermarks and micro-features in poor lighting.
    """
    if img_bgr is None or img_bgr.size == 0:
        return img_bgr
    lab = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2LAB)
    l, a, b = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    cl = clahe.apply(l)
    merged = cv2.merge((cl, a, b))
    return cv2.cvtColor(merged, cv2.COLOR_LAB2BGR)
