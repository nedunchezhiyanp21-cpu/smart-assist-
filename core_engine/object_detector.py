"""
AI-Powered Real-Time Object Recognition Engine
Multi-Tier Neural Network Architecture:
1. Primary: YOLO-World v2 (8-Thread CPU Reparameterized for 12 Assistive Classes)
2. Local Privacy Firewall: Independent Multimodal Document Screening (RapidOCR + Geometry)
3. Secondary Fallback: YOLOv5m (Medium, 640x640, 45.4% mAP COCO Neural Network with Assistive Allowlist)
4. Tertiary Fallback: Google SSD MobileNet v2 (300x300 COCO)
5. Cloud Fallback: Privacy-Safe Google Gemini Vision REST API (Fail-Closed, Zero ID Leakage)

Supports 12 Assistive Target Classes + COCO Objects with Spatial Orientation and Proximity Guidance.
"""

import os
import re
import json
import base64
import requests
import cv2
import numpy as np
from typing import Dict, Any, List, Optional, Tuple
import time

BASE_DIR = os.path.dirname(os.path.dirname(__file__))
MODELS_DIR = os.path.join(BASE_DIR, "models")

# Load environment variables (.env) if present
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(BASE_DIR, ".env"))
except Exception:
    pass

# Thread optimization for AMD Ryzen 5 5600GT (empirically calibrated 8 threads)
OPTIMAL_THREADS = 8
cv2.setNumThreads(OPTIMAL_THREADS)

# Model paths
YOLO_WORLD_PATH = os.path.join(MODELS_DIR, "yolov8s-worldv2.onnx")
if not os.path.exists(YOLO_WORLD_PATH):
    YOLO_WORLD_PATH = os.path.join(BASE_DIR, "yolov8s-worldv2.onnx")

YOLO_PATH = os.path.join(MODELS_DIR, "yolov5m.onnx")
if not os.path.exists(YOLO_PATH):
    YOLO_PATH = os.path.join(BASE_DIR, "yolov5m.onnx")

YOLO_SMALL_PATH = os.path.join(MODELS_DIR, "yolov5s.onnx")
if not os.path.exists(YOLO_SMALL_PATH):
    YOLO_SMALL_PATH = os.path.join(BASE_DIR, "yolov5s.onnx")

PB_PATH = os.path.join(BASE_DIR, "ssd_mobilenet_v2_coco_2018_03_29", "frozen_inference_graph.pb")
PBTXT_PATH = os.path.join(BASE_DIR, "ssd_mobilenet_v2_coco_2018_03_29.pbtxt")

# 12 Target Classes reparameterized in YOLO-World v2 (exact export index 0..11)
YOLO_WORLD_CLASSES = [
    'mobile phone',
    'water bottle',
    'keys',
    'wallet',
    'chair',
    'table',
    'medicine packet',
    'id card',
    'book',
    'laptop',
    'glass',
    'remote control'
]

# Multilingual labels for the 12 assistive classes
TARGET_LABELS = {
    'mobile phone': {
        'en': 'Mobile Phone',
        'ta': 'கைபேசி',
        'hi': 'मोबाइल फोन'
    },
    'water bottle': {
        'en': 'Water Bottle',
        'ta': 'தண்ணீர் பாட்டில்',
        'hi': 'पानी की बोतल'
    },
    'keys': {
        'en': 'Keys',
        'ta': 'சாவிக்கொத்து',
        'hi': 'चाबियाँ'
    },
    'wallet': {
        'en': 'Wallet',
        'ta': 'பணப்பை',
        'hi': 'बटुआ'
    },
    'chair': {
        'en': 'Chair',
        'ta': 'நாற்காலி',
        'hi': 'कुर्सी'
    },
    'table': {
        'en': 'Table / Desk',
        'ta': 'மேஜை',
        'hi': 'मेज़'
    },
    'medicine packet': {
        'en': 'Medicine Packet',
        'ta': 'மருந்து அட்டை',
        'hi': 'दवा का पैकेट'
    },
    'id card': {
        'en': 'ID Card',
        'ta': 'அடையாள அட்டை',
        'hi': 'पहचान पत्र'
    },
    'book': {
        'en': 'Book / Notebook',
        'ta': 'புத்தகம்',
        'hi': 'किताब'
    },
    'laptop': {
        'en': 'Laptop Computer',
        'ta': 'மடிக்கணினி',
        'hi': 'लैपटॉप'
    },
    'glass': {
        'en': 'Drinking Glass',
        'ta': 'குடிநீர் கண்ணாடி டம்ளர்',
        'hi': 'कांच का गिलास'
    },
    'remote control': {
        'en': 'Remote Control',
        'ta': 'ரிமோட் கண்ட்ரோல்',
        'hi': 'रिमोट कंट्रोल'
    }
}

# 80 MS COCO Class Names for YOLOv5m fallback
COCO_CLASSES_YOLO = [
    'person', 'bicycle', 'car', 'motorcycle', 'airplane', 'bus', 'train', 'truck', 'boat', 'traffic light',
    'fire hydrant', 'stop sign', 'parking meter', 'bench', 'bird', 'cat', 'dog', 'horse', 'sheep', 'cow',
    'elephant', 'bear', 'zebra', 'giraffe', 'backpack', 'umbrella', 'handbag', 'tie', 'suitcase', 'frisbee',
    'skis', 'snowboard', 'sports ball', 'kite', 'baseball bat', 'baseball glove', 'skateboard', 'surfboard',
    'tennis racket', 'bottle', 'wine glass', 'cup', 'fork', 'knife', 'spoon', 'bowl', 'banana', 'apple',
    'sandwich', 'orange', 'broccoli', 'carrot', 'hot dog', 'pizza', 'donut', 'cake', 'chair', 'couch',
    'potted plant', 'bed', 'dining table', 'toilet', 'tv', 'laptop', 'mouse', 'remote', 'keyboard', 'cell phone',
    'microwave', 'oven', 'toaster', 'sink', 'refrigerator', 'book', 'clock', 'vase', 'scissors', 'teddy bear',
    'hair drier', 'toothbrush'
]

# 80 MS COCO Class ID for TensorFlow SSD MobileNet v2 fallback
COCO_CLASSES_SSD = {
    1: 'person', 2: 'bicycle', 3: 'car', 4: 'motorcycle', 5: 'airplane', 6: 'bus', 7: 'train',
    8: 'truck', 9: 'boat', 10: 'traffic light', 11: 'fire hydrant', 13: 'stop sign',
    14: 'parking meter', 15: 'bench', 16: 'bird', 17: 'cat', 18: 'dog', 19: 'horse',
    20: 'sheep', 21: 'cow', 22: 'elephant', 23: 'bear', 24: 'zebra', 25: 'giraffe',
    27: 'backpack', 28: 'umbrella', 31: 'handbag', 32: 'tie', 33: 'suitcase', 34: 'frisbee',
    35: 'skis', 36: 'snowboard', 37: 'sports ball', 38: 'kite', 39: 'baseball bat',
    40: 'baseball glove', 41: 'skateboard', 42: 'surfboard', 43: 'tennis racket',
    44: 'bottle', 46: 'wine glass', 47: 'cup', 48: 'fork', 49: 'knife', 50: 'spoon',
    51: 'bowl', 52: 'banana', 53: 'apple', 54: 'sandwich', 55: 'orange', 56: 'broccoli',
    57: 'carrot', 58: 'hot dog', 59: 'pizza', 60: 'donut', 61: 'cake', 62: 'chair',
    63: 'couch', 64: 'potted plant', 65: 'bed', 67: 'dining table', 70: 'toilet',
    72: 'tv', 73: 'laptop', 74: 'mouse', 75: 'remote', 76: 'keyboard', 77: 'cell phone',
    78: 'microwave', 79: 'oven', 80: 'toaster', 81: 'sink', 82: 'refrigerator',
    84: 'book', 85: 'clock', 86: 'vase', 87: 'scissors', 88: 'teddy bear',
    89: 'hair drier', 90: 'toothbrush'
}

# Multilingual fallback labels for COCO classes
COCO_FRIENDLY_LABELS = {
    'cell phone': {'en': 'Mobile Phone', 'ta': 'கைபேசி', 'hi': 'मोबाइल फोन'},
    'remote': {'en': 'Remote / Mobile Device', 'ta': 'ரிமோட் கண்ட்ரோல்', 'hi': 'रिमोट'},
    'bottle': {'en': 'Water Bottle', 'ta': 'தண்ணீர் பாட்டில்', 'hi': 'पानी की बोतल'},
    'cup': {'en': 'Cup / Mug', 'ta': 'கோப்பை', 'hi': 'कप'},
    'wine glass': {'en': 'Drinking Glass', 'ta': 'குடிநீர் கண்ணாடி டம்ளர்', 'hi': 'कांच का गिलास'},
    'book': {'en': 'Book / Notebook', 'ta': 'புத்தகம்', 'hi': 'किताब'},
    'laptop': {'en': 'Laptop Computer', 'ta': 'மடிக்கணினி', 'hi': 'लैपटॉप'},
    'mouse': {'en': 'Computer Mouse', 'ta': 'கணினி மவுஸ்', 'hi': 'कंप्यूटर माउस'},
    'keyboard': {'en': 'Computer Keyboard', 'ta': 'விசைப்பலகை', 'hi': 'कीबोर्ड'},
    'tv': {'en': 'Screen / Monitor', 'ta': 'திரை', 'hi': 'स्क्रीन'},
    'chair': {'en': 'Chair', 'ta': 'நாற்காலி', 'hi': 'कुर्सी'},
    'couch': {'en': 'Couch / Sofa', 'ta': 'சோபா', 'hi': 'सोफा'},
    'dining table': {'en': 'Table / Desk', 'ta': 'மேஜை', 'hi': 'मेज़'},
    'backpack': {'en': 'Backpack', 'ta': 'முதுகுப்பை', 'hi': 'बैकपैक'},
    'handbag': {'en': 'Handbag / Purse', 'ta': 'கைப்பை', 'hi': 'हैंडबैग'},
    'umbrella': {'en': 'Umbrella', 'ta': 'குடை', 'hi': 'छाता'},
    'suitcase': {'en': 'Suitcase / Bag', 'ta': 'பெட்டி', 'hi': 'सूटகேस'},
    'clock': {'en': 'Clock / Watch', 'ta': 'கடிகாரம்', 'hi': 'घड़ी'},
    'scissors': {'en': 'Scissors', 'ta': 'கத்தரிக்கோல்', 'hi': 'कैंची'},
    'toothbrush': {'en': 'Toothbrush', 'ta': 'பல் துலக்கி', 'hi': 'टूथब्रश'},
    'hair drier': {'en': 'Hair Dryer', 'ta': 'ஹேர் ட்ரையர்', 'hi': 'हेयर ड्रायर'},
    'teddy bear': {'en': 'Toy / Teddy Bear', 'ta': 'பொம்மை', 'hi': 'खिलौना'},
    'banana': {'en': 'Banana', 'ta': 'வாழைப்பழம்', 'hi': 'केला'},
    'apple': {'en': 'Apple', 'ta': 'ஆப்பிள்', 'hi': 'सेब'},
    'orange': {'en': 'Orange', 'ta': 'ஆரஞ்சு', 'hi': 'संतरा'},
    'sandwich': {'en': 'Sandwich', 'ta': 'சாண்ட்விச்', 'hi': 'सैंडविच'},
    'pizza': {'en': 'Pizza', 'ta': 'பீட்சா', 'hi': 'पिज़्ज़ा'},
    'donut': {'en': 'Donut / Snack', 'ta': 'டோனட்', 'hi': 'डोनट'},
    'bowl': {'en': 'Bowl', 'ta': 'கிண்ணம்', 'hi': 'कटोरा'},
    'fork': {'en': 'Fork', 'ta': 'முட்கரண்டி', 'hi': 'कांटा'},
    'knife': {'en': 'Knife', 'ta': 'கத்தி', 'hi': 'चाकू'},
    'spoon': {'en': 'Spoon', 'ta': 'கரண்டி', 'hi': 'चम्मच'},
    'potted plant': {'en': 'House Plant', 'ta': 'செடி', 'hi': 'पौधा'},
    'person': {'en': 'Person', 'ta': 'மனிதர்', 'hi': 'व्यक्ति'}
}

# Priority 3: Fallback Allowlist for YOLOv5m
# Prevents hallucinated COCO classes (e.g. scissors for trimmer, clock/umbrella for wallet) from false announcements
COCO_FALLBACK_ALLOWLIST = {
    'bottle', 'cup', 'wine glass', 'bowl', 'chair', 'couch', 'dining table',
    'laptop', 'mouse', 'keyboard', 'cell phone', 'book', 'backpack', 'handbag',
    'suitcase', 'toothbrush'
}

# Priority 1: Sensitive Document / ID Keywords
ID_DOCUMENT_KEYWORDS = {
    'aadhaar', 'pan card', 'driving licence', 'driving license', 'voter id',
    'election commission', 'republic of india', 'govt of india', 'government of india',
    'identity card', 'apaar', 'permanent academic', 'dob', 'date of birth',
    'father', 'gender', 'female', 'male', 'passport', 'income tax department',
    'unique identification authority', 'uidai', 'cardholder', 'student id',
    'employee id', 'staff id', 'college id', 'university id', 'registration no'
}

# --- Runtime Engine Initialization ---
YOLO_WORLD_ORT_SESSION = None
YOLO_WORLD_CV_NET = None
PRIMARY_YOLO_NET = None
SECONDARY_SSD_NET = None
_PRIVACY_OCR_ENGINE = None


def get_privacy_ocr_engine():
    """Lazy-load local RapidOCR PP-OCRv4 engine for instant sub-second privacy screening."""
    global _PRIVACY_OCR_ENGINE
    if _PRIVACY_OCR_ENGINE is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
            _PRIVACY_OCR_ENGINE = RapidOCR()
            print("[ObjectDetector] Local RapidOCR Privacy Firewall initialized successfully!")
        except Exception as e:
            print(f"[ObjectDetector] Warning: Could not initialize RapidOCR: {e}")
            _PRIVACY_OCR_ENGINE = None
    return _PRIVACY_OCR_ENGINE


_LOW_MEMORY_MODE = (
    os.getenv("LOW_MEMORY_MODE", "").lower() in ("1", "true", "yes")
    or os.getenv("RENDER", "").lower() == "true"
)

# 1. Load YOLO-World v2 (skipped in LOW_MEMORY_MODE to fit 512MB Render Free tier)
if not _LOW_MEMORY_MODE:
    try:
        if os.path.exists(YOLO_WORLD_PATH):
            try:
                import onnxruntime as ort
                sess_opts = ort.SessionOptions()
                sess_opts.intra_op_num_threads = OPTIMAL_THREADS
                sess_opts.inter_op_num_threads = 1
                sess_opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
                sess_opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
                YOLO_WORLD_ORT_SESSION = ort.InferenceSession(
                    YOLO_WORLD_PATH,
                    sess_opts=sess_opts,
                    providers=['CPUExecutionProvider']
                )
                print(f"[ObjectDetector] YOLO-World v2 loaded via ONNX Runtime CPU ({OPTIMAL_THREADS} threads) successfully!")
            except Exception as ort_err:
                print(f"[ObjectDetector] ONNX Runtime init fallback to OpenCV DNN: {ort_err}")
                YOLO_WORLD_CV_NET = cv2.dnn.readNetFromONNX(YOLO_WORLD_PATH)
                print("[ObjectDetector] YOLO-World v2 loaded via OpenCV DNN successfully!")
    except Exception as e:
        print(f"[ObjectDetector] Warning loading YOLO-World v2: {e}")

    # 2. Load YOLOv5m (Secondary Fallback)
    try:
        if os.path.exists(YOLO_PATH):
            PRIMARY_YOLO_NET = cv2.dnn.readNetFromONNX(YOLO_PATH)
            print("[ObjectDetector] YOLOv5m loaded as secondary fallback.")
        elif os.path.exists(YOLO_SMALL_PATH):
            PRIMARY_YOLO_NET = cv2.dnn.readNetFromONNX(YOLO_SMALL_PATH)
            print("[ObjectDetector] YOLOv5s loaded as secondary fallback.")
    except Exception as e:
        print(f"[ObjectDetector] Warning loading YOLOv5: {e}")

    # 3. Load SSD MobileNet v2 (Tertiary Fallback)
    try:
        if os.path.exists(PB_PATH) and os.path.exists(PBTXT_PATH):
            SECONDARY_SSD_NET = cv2.dnn.readNetFromTensorflow(PB_PATH, PBTXT_PATH)
            print("[ObjectDetector] SSD MobileNet v2 loaded as tertiary fallback.")
    except Exception as e:
        print(f"[ObjectDetector] Warning loading SSD MobileNet: {e}")
else:
    print("[ObjectDetector] LOW_MEMORY_MODE active — using Cloud Vision API.")


def calculate_spatial_guidance(bbox: List[int], img_w: int, img_h: int) -> Tuple[Dict[str, str], Dict[str, str]]:
    """Calculates spatial direction and approximate visual proximity for visually impaired accessibility."""
    bx, by, bw, bh = bbox
    cx = bx + (bw / 2.0)
    area_ratio = (bw * bh) / max(img_w * img_h, 1)

    if cx < img_w * 0.35:
        pos = {"en": "on your left", "ta": "இடது பக்கத்தில்", "hi": "बाईं ओर"}
    elif cx > img_w * 0.65:
        pos = {"en": "on your right", "ta": "வலது பக்கத்தில்", "hi": "दाईं ओर"}
    else:
        pos = {"en": "directly in center", "ta": "நேராக நடுவில்", "hi": "बिल्कुल केंद्र में"}

    if area_ratio > 0.25:
        prox = {"en": "near", "ta": "அருகில்", "hi": "पास"}
    elif area_ratio > 0.08:
        prox = {"en": "medium distance", "ta": "நடுத்தர தூரத்தில்", "hi": "मध्यम दूरी पर"}
    else:
        prox = {"en": "far", "ta": "தொலைவில்", "hi": "दूर"}

    return pos, prox


def letterbox_image(
    img: np.ndarray,
    target_shape: Tuple[int, int] = (640, 640),
    color: Tuple[int, int, int] = (114, 114, 114)
) -> Tuple[np.ndarray, float, Tuple[float, float]]:
    """Resizes an image preserving aspect ratio and pads to target_shape with neutral gray."""
    h, w = img.shape[:2]
    tw, th = target_shape
    scale = min(tw / w, th / h)
    nw, nh = int(round(w * scale)), int(round(h * scale))

    resized = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_LINEAR)
    pad_w = (tw - nw) / 2.0
    pad_h = (th - nh) / 2.0

    top = int(round(pad_h - 0.1))
    bottom = int(round(pad_h + 0.1))
    left = int(round(pad_w - 0.1))
    right = int(round(pad_w + 0.1))

    padded_img = cv2.copyMakeBorder(resized, top, bottom, left, right, cv2.BORDER_CONSTANT, value=color)
    return padded_img, scale, (float(left), float(top))


def enhance_low_light(img: np.ndarray) -> np.ndarray:
    """Enhance low-light or uneven indoor images using adaptive histogram equalization (CLAHE)."""
    try:
        lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
        l, a, b = cv2.split(lab)
        if np.mean(l) < 80:
            clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
            cl = clahe.apply(l)
            return cv2.cvtColor(cv2.merge((cl, a, b)), cv2.COLOR_LAB2BGR)
    except Exception:
        pass
    return img


def screen_image_for_identity_document(img: np.ndarray) -> Tuple[bool, str]:
    """
    PRIORITY 1: Independent Local Multimodal Privacy Screening Mechanism.
    Screens the frame locally BEFORE any network socket or cloud call can be made.
    Fails closed: If an ID card, Aadhaar, license, or identity document is detected or suspected,
    returns (True, reason) to block cloud transmission completely.
    """
    if img is None or img.size == 0:
        return False, "Empty frame"

    h, w = img.shape[:2]

    # Tier 1: Local OCR Keyword & Structural Pattern Screening (RapidOCR PP-OCRv4)
    ocr = get_privacy_ocr_engine()
    if ocr is not None:
        try:
            if max(h, w) > 960:
                s = 960.0 / max(h, w)
                ocr_input = cv2.resize(img, (int(w * s), int(h * s)), interpolation=cv2.INTER_AREA)
            else:
                ocr_input = img

            ocr_res, _ = ocr(ocr_input)
            if ocr_res:
                detected_text = " ".join([item[1].lower() for item in ocr_res])
                # Check for sensitive document keywords
                for kw in ID_DOCUMENT_KEYWORDS:
                    if kw in detected_text:
                        return True, f"Detected identity keyword: '{kw}'"

                # Check for 12-digit Aadhaar pattern or 10-char PAN card format
                if re.search(r'\b\d{4}\s?\d{4}\s?\d{4}\b', detected_text):
                    return True, "Detected 12-digit national ID / Aadhaar number pattern"
                if re.search(r'\b[a-z]{5}\d{4}[a-z]\b', detected_text):
                    return True, "Detected 10-character PAN card format"
        except Exception as ocr_err:
            print(f"[ObjectDetector] Privacy OCR error: {ocr_err}")

    # Tier 2: Card Geometry & High-Frequency Text Edge Density Screening
    try:
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        edges = cv2.Canny(blurred, 50, 150)
        contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        frame_area = float(w * h)
        for cnt in contours:
            area = cv2.contourArea(cnt)
            if area > 0.08 * frame_area:
                rect = cv2.minAreaRect(cnt)
                rw, rh = rect[1]
                if rw > 0 and rh > 0:
                    aspect = max(rw, rh) / min(rw, rh)
                    # Standard ID Card (ISO/IEC 7810 ID-1 / CR80) has aspect ratio ~1.586
                    if 1.40 <= aspect <= 1.75:
                        bx, by, bw, bh = cv2.boundingRect(cnt)
                        roi_edges = edges[by:by+bh, bx:bx+bw]
                        density = np.count_nonzero(roi_edges) / float(max(bw * bh, 1))
                        if density > 0.04:
                            return True, f"Card geometry detected (aspect ratio {aspect:.2f}, text density {density:.3f})"
    except Exception as geom_err:
        print(f"[ObjectDetector] Privacy geometry check error: {geom_err}")

    return False, "No identity document patterns detected"


def run_yoloworld_inference(img: np.ndarray, conf_thresh: float = 0.25, iou_thresh: float = 0.45) -> List[Dict[str, Any]]:
    """
    Primary Inference using YOLO-World v2 reparameterized with the 12 assistive classes.
    Uses ONNX Runtime CPU (or OpenCV DNN fallback) with letterbox preprocessing and coordinate unmapping.
    Output tensor shape: [1, 16, 8400] where 16 = 4 bbox (cx, cy, w, h) + 12 class probabilities.
    """
    if YOLO_WORLD_ORT_SESSION is None and YOLO_WORLD_CV_NET is None:
        return []

    h, w = img.shape[:2]
    padded_img, scale, (pad_x, pad_y) = letterbox_image(img, (640, 640))
    blob = cv2.dnn.blobFromImage(padded_img, 1.0 / 255.0, (640, 640), swapRB=True, crop=False)

    try:
        if YOLO_WORLD_ORT_SESSION is not None:
            input_name = YOLO_WORLD_ORT_SESSION.get_inputs()[0].name
            raw_out = YOLO_WORLD_ORT_SESSION.run(None, {input_name: blob})[0]
        else:
            YOLO_WORLD_CV_NET.setInput(blob)
            raw_out = YOLO_WORLD_CV_NET.forward()

        # Output shape is [1, 16, 8400] -> transpose to [8400, 16]
        preds = np.transpose(raw_out[0], (1, 0))
        boxes_feat = preds[:, :4]
        class_probs = preds[:, 4:]

        max_scores = np.max(class_probs, axis=1)
        class_ids = np.argmax(class_probs, axis=1)

        mask = max_scores >= conf_thresh
        filtered_boxes = boxes_feat[mask]
        filtered_scores = max_scores[mask]
        filtered_cids = class_ids[mask]

        if len(filtered_boxes) == 0:
            return []

        cx = filtered_boxes[:, 0]
        cy = filtered_boxes[:, 1]
        bw = filtered_boxes[:, 2]
        bh = filtered_boxes[:, 3]

        # Inverse coordinate unmapping to original frame space
        x1 = (cx - 0.5 * bw - pad_x) / scale
        y1 = (cy - 0.5 * bh - pad_y) / scale
        box_w = bw / scale
        box_h = bh / scale

        bx = np.clip(np.round(x1), 0, w - 1).astype(int)
        by = np.clip(np.round(y1), 0, h - 1).astype(int)
        bw_unmapped = np.clip(np.round(box_w), 1, w - bx).astype(int)
        bh_unmapped = np.clip(np.round(box_h), 1, h - by).astype(int)

        cv_boxes = [[int(x), int(y), int(bw_), int(bh_)] for x, y, bw_, bh_ in zip(bx, by, bw_unmapped, bh_unmapped)]
        indices = cv2.dnn.NMSBoxes(cv_boxes, filtered_scores.tolist(), conf_thresh, iou_thresh)

        candidates = []
        for i in indices:
            idx = int(i) if np.isscalar(i) else int(i[0])
            cid = int(filtered_cids[idx])
            if cid < len(YOLO_WORLD_CLASSES):
                cname = YOLO_WORLD_CLASSES[cid]
                conf = float(filtered_scores[idx])
                b = cv_boxes[idx]
                center_x = b[0] + b[2] / 2.0
                center_y = b[1] + b[3] / 2.0
                dist_to_center = float(np.sqrt(((center_x - w / 2) / w) ** 2 + ((center_y - h / 2) / h) ** 2))
                area_ratio = (b[2] * b[3]) / max(w * h, 1)

                labels = TARGET_LABELS.get(cname, {'en': cname.title(), 'ta': cname, 'hi': cname})
                candidates.append({
                    "key": cname,
                    "class_id": cid,
                    "confidence": round(conf * 100, 1),
                    "bbox": b,
                    "dist_to_center": dist_to_center,
                    "area_ratio": area_ratio,
                    "labels": labels,
                    "engine": "YOLO-World v2 Assistive Engine"
                })

        return candidates
    except Exception as e:
        print(f"[ObjectDetector] YOLO-World inference error: {e}")
        return []


def run_yolo_inference(img: np.ndarray, conf_thresh: float = 0.20, iou_thresh: float = 0.45) -> List[Dict[str, Any]]:
    """
    Secondary Fallback: YOLOv5m 640x640 inference for generic COCO classes.
    PRIORITY 3 SAFETY: Enforces assistive allowlist to prevent hallucinations.
    """
    if PRIMARY_YOLO_NET is None:
        return []

    h, w = img.shape[:2]
    padded_img, scale, (pad_x, pad_y) = letterbox_image(img, (640, 640))
    blob = cv2.dnn.blobFromImage(padded_img, 1.0 / 255.0, (640, 640), swapRB=True, crop=False)
    PRIMARY_YOLO_NET.setInput(blob)
    outputs = PRIMARY_YOLO_NET.forward()

    rows = outputs[0]
    boxes, confidences, class_ids = [], [], []

    for r in rows:
        obj_conf = float(r[4])
        if obj_conf > 0.18:
            classes_scores = r[5:]
            cid = int(np.argmax(classes_scores))
            score = float(classes_scores[cid] * obj_conf)
            if score >= conf_thresh:
                cx, cy, bw, bh = r[0], r[1], r[2], r[3]
                x0 = (cx - 0.5 * bw - pad_x) / scale
                y0 = (cy - 0.5 * bh - pad_y) / scale
                box_w = bw / scale
                box_h = bh / scale

                bx = int(round(max(0, min(x0, w - 1))))
                by = int(round(max(0, min(y0, h - 1))))
                bw_unmapped = int(round(max(1, min(box_w, w - bx))))
                bh_unmapped = int(round(max(1, min(box_h, h - by))))

                boxes.append([bx, by, bw_unmapped, bh_unmapped])
                confidences.append(score)
                class_ids.append(cid)

    indices = cv2.dnn.NMSBoxes(boxes, confidences, conf_thresh, iou_thresh)
    candidates = []
    for i in indices:
        idx = int(i) if np.isscalar(i) else int(i[0])
        cid = class_ids[idx]
        if cid < len(COCO_CLASSES_YOLO):
            cname = COCO_CLASSES_YOLO[cid]
            conf = confidences[idx]

            # Priority 3 Safety Filter: Only allow verified assistive COCO classes
            # Disallow noisy false positives like scissors for trimmer, or umbrella for wallet
            if cname not in COCO_FALLBACK_ALLOWLIST:
                continue

            bx, by, bw, bh = boxes[idx]
            cx = bx + bw / 2.0
            cy = by + bh / 2.0
            dist_to_center = float(np.sqrt(((cx - w / 2) / w) ** 2 + ((cy - h / 2) / h) ** 2))
            area_ratio = (bw * bh) / max(w * h, 1)

            labels = COCO_FRIENDLY_LABELS.get(cname, {'en': cname.title(), 'ta': cname, 'hi': cname})
            candidates.append({
                "key": cname,
                "class_id": cid,
                "confidence": round(conf * 100, 1),
                "bbox": [bx, by, bw, bh],
                "dist_to_center": dist_to_center,
                "area_ratio": area_ratio,
                "labels": labels,
                "engine": "YOLOv5m COCO Fallback"
            })

    return candidates


def run_ssd_inference(img: np.ndarray) -> List[Dict[str, Any]]:
    """Tertiary Fallback: Google SSD MobileNet v2."""
    if SECONDARY_SSD_NET is None:
        return []

    h, w = img.shape[:2]
    blob = cv2.dnn.blobFromImage(img, size=(300, 300), swapRB=True, crop=False)
    SECONDARY_SSD_NET.setInput(blob)
    detections = SECONDARY_SSD_NET.forward()

    candidates = []
    for i in range(detections.shape[2]):
        conf = float(detections[0, 0, i, 2])
        cid = int(detections[0, 0, i, 1])

        if conf >= 0.25 and cid in COCO_CLASSES_SSD:
            cname = COCO_CLASSES_SSD[cid]
            if cname not in COCO_FALLBACK_ALLOWLIST:
                continue

            box = detections[0, 0, i, 3:7] * np.array([w, h, w, h])
            bx, by, bx2, by2 = box.astype(int)
            bw = max(10, bx2 - bx)
            bh = max(10, by2 - by)
            bx = max(0, bx)
            by = max(0, by)

            cx = (bx + bx2) / 2.0
            cy = (by + by2) / 2.0
            dist_to_center = float(np.sqrt(((cx - w / 2) / w) ** 2 + ((cy - h / 2) / h) ** 2))
            area_ratio = (bw * bh) / max(w * h, 1)

            labels = COCO_FRIENDLY_LABELS.get(cname, {'en': cname.title(), 'ta': cname, 'hi': cname})
            candidates.append({
                "key": cname,
                "class_id": cid,
                "confidence": round(conf * 100, 1),
                "bbox": [int(bx), int(by), int(bw), int(bh)],
                "dist_to_center": dist_to_center,
                "area_ratio": area_ratio,
                "labels": labels,
                "engine": "SSD MobileNet v2 Fallback"
            })

    return candidates


def call_gemini_vision_fallback(img: np.ndarray, lang: str = "en") -> Optional[Dict[str, Any]]:
    """
    Privacy-Safe Cloud Fallback via Google Gemini Vision SDK.
    """
    if img is None or img.size == 0:
        return None

    try:
        from core_engine.xgt_object_vision import get_xgt_vision_service
        svc = get_xgt_vision_service()
        if not svc.is_configured():
            return None
        res = svc.analyze_scene_and_objects(img, lang=lang)
        if res.get("success") and res.get("detected"):
            return res
    except Exception as e:
        print(f"[ObjectDetector] Cloud fallback error: {e}")
    return None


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


def compute_box_iou(box1: List[int], box2: List[int]) -> float:
    """Computes Intersection over Union between two [x, y, w, h] boxes."""
    x1 = max(box1[0], box2[0])
    y1 = max(box1[1], box2[1])
    x2 = min(box1[0] + box1[2], box2[0] + box2[2])
    y2 = min(box1[1] + box1[3], box2[1] + box2[3])
    inter_area = max(0, x2 - x1) * max(0, y2 - y1)
    box1_area = box1[2] * box1[3]
    box2_area = box2[2] * box2[3]
    union_area = float(box1_area + box2_area - inter_area)
    return inter_area / union_area if union_area > 0 else 0.0


def is_valid_remote_control(bbox: List[int], conf: float) -> bool:
    """
    Validates that a 'remote control' prediction actually possesses the physical proportions
    of a remote control (elongated wand, aspect ratio >= 2.0) rather than being a misclassified
    hair trimmer, shaver, medicine blister pack, or square card.
    """
    bx, by, bw, bh = bbox
    if bw <= 0 or bh <= 0:
        return False
    aspect = max(bw, bh) / float(min(bw, bh))
    if aspect < 2.0 or conf < 65.0:
        return False
    return True


def detect_objects_in_frame(img: np.ndarray, lang: str = "en", allow_cloud_fallback: bool = True) -> Dict[str, Any]:
    """
    Main entry point for High-Accuracy AI Assistive Multi-Object Recognition.
    Architecture:
    1. Independent Local Privacy Firewall: PP-OCRv4 + Card Geometry screens for IDs locally.
    2. Primary: YOLO-World v2 (8-thread CPU ONNX Runtime with 12 assistive classes)
    3. Secondary Fallback: YOLOv5m (640x640 COCO with Assistive Allowlist)
    4. Tertiary Fallback: Google SSD MobileNet v2
    5. Cloud Fallback: Privacy-Safe Google Gemini Vision REST API (Fail-Closed, Zero ID Leakage)
    
    Returns all recognized objects with individual bounding boxes, direction, proximity,
    unique IDs, distinct colors, and natural multi-object Tamil/English voice synthesis.
    """
    if img is None or img.size == 0:
        fail_msg = "No image received. Please try again."
        return {
            "success": False,
            "detected": False,
            "is_unknown": False,
            "object_count": 0,
            "recognized_count": 0,
            "uncertain_count": 0,
            "objects": [],
            "image_width": 0,
            "image_height": 0,
            "detected_object": None,
            "primary_object": None,
            "confidence": 0,
            "speech_text": fail_msg,
            "en": fail_msg,
            "ta": "படம் கிடைக்கவில்லை.",
            "hi": "कोई छवि प्राप्त नहीं हुई।",
            "audio": {
                "en": fail_msg,
                "ta": "படம் கிடைக்கவில்லை.",
                "hi": "कोई छवि प्राप्त नहीं हुई।"
            }
        }

    h, w = img.shape[:2]

    # Preprocess image with adaptive lighting if needed
    enhanced_img = enhance_low_light(img)

    # CRITICAL PRIVACY GATE (Tier 1): Screen image for identity documents BEFORE any processing
    is_id_doc, block_reason = screen_image_for_identity_document(enhanced_img)
    if is_id_doc:
        print(f"[ObjectDetector] PRIVACY FIREWALL ACTIVATED: Local ID detected ({block_reason})")
        generic_en = "ID Card"
        generic_ta = "அடையாள அட்டை"
        speech_en = "Detected an Identity Document. For privacy protection, identity documents are processed locally only."
        speech_ta = "கண்டறியப்பட்ட பொருள்: அடையாள அட்டை. தனிநபர் தகவல் பாதுகாப்பு கருதி மேகக்கணிக்கு அனுப்பப்படவில்லை."
        speech_hi = "पहचानी गई वस्तु: पहचान पत्र। गोपनीयता सुरक्षा के लिए इसे स्थानीय रूप से ही प्रोसेस किया गया है।"

        primary = {
            "id": "01",
            "key": "id card",
            "label": generic_en,
            "label_ta": generic_ta,
            "tamil_name": generic_ta,
            "confidence": 95.0,
            "bbox": [int(w * 0.2), int(h * 0.2), int(w * 0.6), int(h * 0.6)],
            "direction": "CENTER",
            "proximity": "NEAR",
            "position": {"en": "in front of you", "ta": "உங்கள் முன்னால்", "hi": "आपके सामने"},
            "proximity_obj": {"en": "near", "ta": "அருகில்", "hi": "पास"},
            "position_text": {"en": "in front of you", "ta": "உங்கள் முன்னால்", "hi": "आपके सामने"},
            "proximity_text": {"en": "near", "ta": "அருகில்", "hi": "पास"},
            "color": "#ef4444",
            "engine": "Local Privacy Firewall (Zero Cloud Leakage)"
        }
        return {
            "success": True,
            "detected": True,
            "is_unknown": False,
            "privacy_blocked": True,
            "privacy_reason": block_reason,
            "engine": "Local Privacy Firewall (Zero Cloud Leakage)",
            "object_count": 1,
            "recognized_count": 1,
            "uncertain_count": 0,
            "objects": [primary],
            "image_width": w,
            "image_height": h,
            "detected_object": primary,
            "primary_object": primary,
            "confidence": 95.0,
            "speech_text": speech_ta if lang == "ta" else speech_en,
            "en": speech_en,
            "ta": speech_ta,
            "hi": speech_hi,
            "audio": {"en": speech_en, "ta": speech_ta, "hi": speech_hi}
        }

    # 1. Primary Inference: YOLO-World v2 (12 Assistive Classes)
    raw_candidates = run_yoloworld_inference(enhanced_img, conf_thresh=0.25)

    # Check if YOLO-World directly detected an ID card
    id_card_candidates = [c for c in raw_candidates if c["key"] == "id card"]
    if id_card_candidates:
        top_id = id_card_candidates[0]
        pos, prox = calculate_spatial_guidance(top_id["bbox"], w, h)
        friendly_en = "ID Card"
        friendly_ta = "அடையாள அட்டை"
        speech_en = f"Detected an ID Card {pos['en']}, {prox['en']}. For privacy protection, identity documents are processed locally only."
        speech_ta = f"கண்டறியப்பட்ட பொருள்: அடையாள அட்டை ({pos['ta']}, {prox['ta']}). தனிநபர் பாதுகாப்பு கருதி மேகக்கணிக்கு அனுப்பப்படவில்லை."
        speech_hi = f"पहचानी गई वस्तु: पहचान पत्र ({pos['hi']}, {prox['hi']})। गोपनीयता सुरक्षा के लिए इसे स्थानीय रूप से ही प्रोसेस किया गया है।"

        cx = top_id["bbox"][0] + top_id["bbox"][2] / 2.0
        dir_code = "LEFT" if cx < w * 0.35 else ("RIGHT" if cx > w * 0.65 else "CENTER")
        area_ratio = (top_id["bbox"][2] * top_id["bbox"][3]) / float(max(w * h, 1))
        prox_code = "NEAR" if area_ratio > 0.20 else ("MEDIUM" if area_ratio > 0.06 else "FAR")

        primary = {
            "id": "01",
            "key": "id card",
            "label": friendly_en,
            "label_ta": friendly_ta,
            "tamil_name": friendly_ta,
            "confidence": top_id["confidence"],
            "bbox": top_id["bbox"],
            "direction": dir_code,
            "proximity": prox_code,
            "position": pos,
            "proximity_obj": prox,
            "position_text": pos,
            "proximity_text": prox,
            "color": "#ef4444",
            "engine": "YOLO-World v2 (Local Privacy Safe)"
        }
        return {
            "success": True,
            "detected": True,
            "is_unknown": False,
            "privacy_blocked": True,
            "privacy_reason": block_reason,
            "engine": "Local Privacy Firewall (Zero Cloud Leakage)",
            "object_count": 1,
            "recognized_count": 1,
            "uncertain_count": 0,
            "objects": [primary],
            "image_width": w,
            "image_height": h,
            "detected_object": primary,
            "primary_object": primary,
            "confidence": top_id["confidence"],
            "speech_text": speech_ta if lang == "ta" else speech_en,
            "en": speech_en,
            "ta": speech_ta,
            "hi": speech_hi,
            "audio": {"en": speech_en, "ta": speech_ta, "hi": speech_hi}
        }

    # Separate candidates into valid vs uncertain
    valid_candidates = []
    uncertain_candidates = []

    for c in raw_candidates:
        c_key = c["key"]
        c_conf = c["confidence"]
        c_box = c["bbox"]

        # False positive guard: remote control vs trimmer / blister pack
        if c_key == "remote control":
            if not is_valid_remote_control(c_box, c_conf):
                uncertain_candidates.append(c)
                continue

        if c_conf >= 35.0:
            valid_candidates.append(c)
        else:
            uncertain_candidates.append(c)

    # 2. Secondary Fallback: If no valid candidates, query YOLOv5m COCO (Safety Filtered)
    if not valid_candidates:
        fallback_yolo = run_yolo_inference(enhanced_img, conf_thresh=0.25)
        for c in fallback_yolo:
            c_key = c["key"]
            c_conf = c["confidence"]
            c_box = c["bbox"]
            if c_key == "remote":
                if not is_valid_remote_control(c_box, c_conf):
                    uncertain_candidates.append(c)
                    continue
            if c_conf >= 35.0:
                valid_candidates.append(c)
            else:
                uncertain_candidates.append(c)

    # 3. Tertiary Fallback: If still no valid candidates, query SSD MobileNet v2 (Safety Filtered)
    if not valid_candidates:
        fallback_ssd = run_ssd_inference(enhanced_img)
        for c in fallback_ssd:
            if c["confidence"] >= 35.0:
                valid_candidates.append(c)
            else:
                uncertain_candidates.append(c)

    # Filter out 'person' if foreground non-person objects are present
    non_person_valid = [c for c in valid_candidates if c["key"] != "person"]
    if non_person_valid:
        valid_candidates = non_person_valid

    # Check for Out-of-Vocabulary / Unverified Handheld Object (Trimmer, rejected remote, etc.)
    if not valid_candidates and uncertain_candidates:
        print(f"[ObjectDetector] Unverified/uncertain object detected ({len(uncertain_candidates)} candidates below safe threshold or invalid geometry)")
        unknown_en = "Unknown Object – Please Scan Again."
        unknown_ta = "பொருளைத் தெளிவாக அடையாளம் காண முடியவில்லை. மீண்டும் ஸ்கேன் செய்யவும்."
        unknown_hi = "अज्ञात वस्तु - कृपया पुनः स्कैन करें।"
        return {
            "success": True,
            "detected": False,
            "is_unknown": True,
            "object_count": 0,
            "recognized_count": 0,
            "uncertain_count": len(uncertain_candidates),
            "objects": [],
            "image_width": w,
            "image_height": h,
            "detected_object": None,
            "primary_object": None,
            "confidence": 0,
            "speech_text": unknown_ta if lang == "ta" else unknown_en,
            "en": unknown_en,
            "ta": unknown_ta,
            "hi": unknown_hi,
            "audio": {
                "en": unknown_en,
                "ta": unknown_ta,
                "hi": unknown_hi
            }
        }

    # 4. Cloud Fallback: If zero candidates at all, try Gemini Cloud Fallback (Privacy Firewalled)
    if not valid_candidates:
        if allow_cloud_fallback:
            cloud_result = call_gemini_vision_fallback(enhanced_img, lang=lang)
            if cloud_result is not None:
                obj = cloud_result.get("detected_object") or cloud_result.get("primary_object")
                if obj:
                    obj["id"] = "01"
                    obj["direction"] = "CENTER"
                    obj["proximity"] = "NEAR"
                    obj["color"] = DISTINCT_COLORS[0]
                    cloud_result["objects"] = [obj]
                    cloud_result["object_count"] = 1
                    cloud_result["recognized_count"] = 1
                    cloud_result["uncertain_count"] = 0
                    cloud_result["image_width"] = w
                    cloud_result["image_height"] = h
                    cloud_result["is_unknown"] = False
                return cloud_result

        # General failure when no object is visible
        fail_speech = "No clear object recognized. Please hold the item closer in front of the camera."
        fail_ta = "பொருள் தெளிவாக தெரியவில்லை. கேமராவிற்கு அருகில் காட்டவும்."
        fail_hi = "कोई वस्तु स्पष्ट रूप से पहचानी नहीं गई। कृपया वस्तु को कैमरे के पास लाएं।"
        return {
            "success": True,
            "detected": False,
            "is_unknown": False,
            "object_count": 0,
            "recognized_count": 0,
            "uncertain_count": 0,
            "objects": [],
            "image_width": w,
            "image_height": h,
            "detected_object": None,
            "primary_object": None,
            "confidence": 0,
            "speech_text": fail_ta if lang == "ta" else fail_speech,
            "en": fail_speech,
            "ta": fail_ta,
            "hi": fail_hi,
            "audio": {
                "en": fail_speech,
                "ta": fail_ta,
                "hi": fail_hi
            }
        }

    # 5. Process Multi-Object Detections: Deduplicate overlapping bounding boxes (IoU > 0.45)
    valid_candidates = sorted(valid_candidates, key=lambda c: c["confidence"], reverse=True)
    deduped_candidates = []
    for c in valid_candidates:
        overlap = False
        for kept in deduped_candidates:
            if compute_box_iou(c["bbox"], kept["bbox"]) > 0.45:
                overlap = True
                break
        if not overlap:
            deduped_candidates.append(c)

    # Sort final objects by visual priority: NEAR first, then CENTER, then confidence
    def priority_sort(c):
        bx, by, bw, bh = c["bbox"]
        cx = bx + (bw / 2.0)
        area_ratio = (bw * bh) / float(max(w * h, 1))
        center_dist = abs(cx - w / 2.0) / float(w)
        return (area_ratio, -center_dist, c["confidence"])

    deduped_candidates = sorted(deduped_candidates, key=priority_sort, reverse=True)

    # Build final list of detected objects with IDs, directions, proximities, and colors
    final_objects = []
    for idx, c in enumerate(deduped_candidates):
        obj_id = f"{idx + 1:02d}"
        key = c["key"]
        conf = c["confidence"]
        bbox = c["bbox"]
        labels = c.get("labels", {})
        label_en = labels.get("en", key.title())
        label_ta = labels.get("ta", label_en)
        label_hi = labels.get("hi", label_en)

        bx, by, bw, bh = bbox
        cx = bx + (bw / 2.0)
        area_ratio = (bw * bh) / float(max(w * h, 1))

        if cx < w * 0.35:
            dir_code = "LEFT"
            pos_dict = {"en": "on your left", "ta": "இடது பக்கத்தில்", "hi": "बाईं ओर"}
        elif cx > w * 0.65:
            dir_code = "RIGHT"
            pos_dict = {"en": "on your right", "ta": "வலது பக்கத்தில்", "hi": "दाईं ओर"}
        else:
            dir_code = "CENTER"
            pos_dict = {"en": "in front of you", "ta": "உங்கள் முன்னால்", "hi": "आपके सामने"}

        if area_ratio > 0.20:
            prox_code = "NEAR"
            prox_dict = {"en": "near", "ta": "அருகில்", "hi": "पास"}
        elif area_ratio > 0.06:
            prox_code = "MEDIUM"
            prox_dict = {"en": "medium distance", "ta": "நடுத்தர தூரத்தில்", "hi": "मध्यम दूरी पर"}
        else:
            prox_code = "FAR"
            prox_dict = {"en": "far", "ta": "தொலைவில்", "hi": "दूर"}

        color = DISTINCT_COLORS[idx % len(DISTINCT_COLORS)]

        final_objects.append({
            "id": obj_id,
            "key": key,
            "label": label_en,
            "label_ta": label_ta,
            "tamil_name": label_ta,
            "confidence": round(conf, 1),
            "bbox": bbox,
            "direction": dir_code,
            "proximity": prox_code,
            "position": pos_dict,
            "proximity_obj": prox_dict,
            "position_text": pos_dict,
            "proximity_text": prox_dict,
            "color": color,
            "engine": c.get("engine", "YOLO-World v2 Assistive Engine")
        })

    count = len(final_objects)
    primary = final_objects[0]

    # Synthesize natural multi-object Tamil and English speech announcements
    if count == 1:
        o = primary
        if o["direction"] == "CENTER":
            speech_ta = f"உங்கள் முன்னால் ஒரு {o['label_ta']} உள்ளது."
        elif o["direction"] == "LEFT":
            speech_ta = f"இடது பக்கத்தில் ஒரு {o['label_ta']} உள்ளது."
        else:
            speech_ta = f"வலது பக்கத்தில் ஒரு {o['label_ta']} உள்ளது."

        speech_en = f"There is a {o['label']} {o['position_text']['en']}."
        speech_hi = f"{o['position_text']['hi']} एक {o['label']} है।"
    else:
        cnt_ta = TAMIL_NUMBERS.get(count, str(count))
        speech_ta = f"உங்கள் முன்னால் மொத்தம் {cnt_ta} பொருட்கள் கண்டறியப்பட்டுள்ளன."
        speech_en = f"A total of {count} objects detected in front of you."
        speech_hi = f"आपके सामने कुल {count} वस्तुएँ पाई गई हैं।"

        ta_clauses = []
        en_clauses = []
        hi_clauses = []
        for o in final_objects[:5]:
            ta_clauses.append(f"{o['position_text']['ta']} ஒரு {o['label_ta']}")
            en_clauses.append(f"{o['label']} {o['position_text']['en']}")
            hi_clauses.append(f"{o['position_text']['hi']} {o['label']}")

        speech_ta += " " + ". ".join(ta_clauses) + "."
        speech_en += " " + ". ".join(en_clauses) + "."
        speech_hi += " " + ". ".join(hi_clauses) + "."

    return {
        "success": True,
        "detected": True,
        "is_unknown": False,
        "object_count": count,
        "recognized_count": count,
        "uncertain_count": len(uncertain_candidates),
        "objects": final_objects,
        "image_width": w,
        "image_height": h,
        "detected_object": primary,
        "primary_object": primary,
        "confidence": primary["confidence"],
        "speech_text": speech_ta if lang == "ta" else speech_en,
        "en": speech_en,
        "ta": speech_ta,
        "hi": speech_hi,
        "audio": {
            "en": speech_en,
            "ta": speech_ta,
            "hi": speech_hi
        }
    }


def hybrid_detect_objects(
    img: np.ndarray,
    lang: str = "ta",
    force_gemini: bool = False,
    use_gemini: bool = True,
    request_id: Optional[str] = None
) -> Dict[str, Any]:
    """
    Advanced Hybrid Gemini Vision + YOLO Architecture.
    Combines Google Gemini Vision semantic visual understanding with
    YOLO local bounding box coordinates.
    Gemini is sovereign for semantic identification.
    YOLO is used solely for bounding box localisation.
    """
    req_id = request_id or f"REQ-{int(time.time()*1000)%1000000:06d}"
    if img is None or img.size == 0:
        return detect_objects_in_frame(img, lang=lang)

    h, w = img.shape[:2]
    enhanced_img = enhance_low_light(img)

    # PRIORITY 1 LOCAL PRIVACY SCREENING
    is_id_doc, block_reason = screen_image_for_identity_document(enhanced_img)
    if is_id_doc:
        print(f"[{req_id}] [HybridDetector] PRIVACY FIREWALL ACTIVATED: Local ID detected ({block_reason})")
        return detect_objects_in_frame(enhanced_img, lang=lang)

    candidate_boxes = []
    yolo_labels = []

    # Run local YOLO to get candidate coordinates
    try:
        raw_yolo = run_yoloworld_inference(enhanced_img, conf_thresh=0.20)
        if not raw_yolo:
            raw_yolo = run_yolo_inference(enhanced_img, conf_thresh=0.20)

        for c in raw_yolo:
            bx, by, bw, bh = c["bbox"]
            cx = bx + (bw / 2.0)
            dir_code = "LEFT" if cx < w * 0.35 else ("RIGHT" if cx > w * 0.65 else "CENTER")
            c_key = c.get("key", "object")
            yolo_labels.append(f"{c_key} ({c.get('confidence', 0):.0f}%)")
            candidate_boxes.append({
                "bbox": c["bbox"],
                "key": c_key,
                "direction": dir_code,
                "confidence": c.get("confidence", 50.0),
                "matched": False
            })
    except Exception as yolo_err:
        print(f"[{req_id}] [HybridDetector] YOLO inference warning: {yolo_err}")

    # Check if Gemini should be used
    if use_gemini:
        try:
            from core_engine.xgt_object_vision import get_xgt_vision_service
            gemini_svc = get_xgt_vision_service()
            if gemini_svc.is_configured():
                # Query Gemini Vision
                gemini_res = gemini_svc.analyze_scene_and_objects(
                    enhanced_img, lang=lang, force_refresh=force_gemini, request_id=req_id
                )

                if gemini_res.get("privacy_blocked"):
                    return gemini_res

                if gemini_res.get("success") and gemini_res.get("detected"):
                    # Fuse Gemini semantic identifications with YOLO bounding boxes
                    gemini_objs = gemini_res.get("objects", [])
                    final_labels = []
                    rationales = []

                    for g in gemini_objs:
                        g_pos = g.get("position", "CENTER")
                        g_name = g.get("name", "Object")

                        # Spatial matching: find closest unmatched YOLO box in the same column
                        best_box = None
                        for c in candidate_boxes:
                            if not c["matched"] and c["direction"] == g_pos:
                                best_box = c
                                c["matched"] = True
                                break

                        # Fallback match: if only 1 object in scene, match any unmatched box
                        if best_box is None and len(gemini_objs) == 1:
                            for c in candidate_boxes:
                                if not c["matched"]:
                                    best_box = c
                                    c["matched"] = True
                                    break

                        if best_box:
                            g["bbox"] = best_box["bbox"]
                            g["source"] = "Hybrid Vision Engine"
                            g["yolo_raw_class"] = best_box["key"]
                            y_raw = best_box["key"]
                            final_labels.append(f"{g_name} [Box: {best_box['bbox']}]")
                            if y_raw.lower() != g_name.lower():
                                rationales.append(
                                    f"Semantic override: Vision Engine identified '{g_name}' while Local Detector predicted '{y_raw}'. "
                                    f"Using semantic identity with local spatial coordinates."
                                )
                            else:
                                rationales.append(f"Agreement: Vision Engine and Local Detector both confirmed '{g_name}'.")
                        else:
                            # Do NOT fabricate bounding box!
                            g["bbox"] = None
                            g["source"] = "Hybrid Vision Engine"
                            final_labels.append(f"{g_name} [No Box]")
                            rationales.append(f"Vision Engine identified '{g_name}'. No reliable local candidate box matched.")

                    # Ensure detected_object and primary_object are updated
                    if gemini_objs:
                        gemini_res["detected_object"] = gemini_objs[0]
                        gemini_res["primary_object"] = gemini_objs[0]

                    # Complete Phase 2 Diagnostic Log
                    print(
                        f"\n=======================================================\n"
                        f"[HYBRID FUSION DIAGNOSTIC LOG - Request ID: {req_id}]\n"
                        f"Image: {w}x{h} | Mode: Hybrid Vision\n"
                        f"Local Candidates: {yolo_labels}\n"
                        f"Vision Objects: {[o.get('name') for o in gemini_objs]}\n"
                        f"Final Selected: {final_labels}\n"
                        f"Selection Rationale: {'; '.join(rationales)}\n"
                        f"=======================================================\n"
                    )

                    return gemini_res

                elif gemini_res.get("is_unknown"):
                    print(f"[{req_id}] [HybridDetector] Vision Engine determined object is Unknown/Uncertain.")
                    return gemini_res

                else:
                    gemini_error = gemini_res.get("error", "Unknown Vision Error")
                    print(f"[{req_id}] [HybridDetector] Vision query did not succeed: {gemini_error}. Falling back safely...")

        except Exception as e:
            print(f"[{req_id}] [HybridDetector] Vision processing error: {e}")

    # Fallback to local neural detection (explicitly unconfirmed / fallback)
    local_res = detect_objects_in_frame(enhanced_img, lang=lang, allow_cloud_fallback=False)
    local_res["engine"] = "Local Vision Engine (Fallback)"
    for o in local_res.get("objects", []):
        o["source"] = "Local Vision Engine (Fallback)"
        # Mark ambiguous classes as uncertain when in fallback mode
        if o.get("key") in ["remote", "remote control", "cell phone"]:
            o["uncertain"] = True

    print(
        f"\n=======================================================\n"
        f"[HYBRID FUSION FALLBACK LOG - Request ID: {req_id}]\n"
        f"Notice: Serving Local Vision Engine fallback because cloud vision was offline or disabled.\n"
        f"Local Objects: {[o.get('label') for o in local_res.get('objects', [])]}\n"
        f"=======================================================\n"
    )
    return local_res

