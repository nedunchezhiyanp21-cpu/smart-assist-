---
title: XGroupOfTech Smart Assist
emoji: 💎
colorFrom: purple
colorTo: pink
sdk: docker
app_port: 7860
pinned: false
---

# XGroupOfTech Smart Currency & Multimodal Assistive Web System
### Manually Engineered by **XGroupOfTech** for Visually Impaired Individuals

An accessible, in-house engineered assistive Web Application and Progressive Web App (PWA) developed manually by **XGroupOfTech**, featuring **Indian Banknote Recognition**, **Multi-Note Cash Calculator**, **Everyday Object & Scene Recognition**, **Banknote Security Feature Verification**, **Smart Bill & Receipt Verification**, **Live GPS Emergency SOS SMS**, and a **100% Bilingual Voice & UI System (English & Tamil)**.

---

## Project File & Folder Organization

```text
smart_currency_web/
│
├── core_engine/                       # [XGroupOfTech Backend Processing Modules]
│   ├── __init__.py                  # Clean interface exports for XGroupOfTech engine modules
│   ├── camera_processor.py          # Frame Engine: Base64 decoding, blur scoring, CLAHE contrast
│   ├── currency_detector.py         # Currency Detector: Multi-angle ONNX banknote detection & cash counter
│   ├── ensemble_currency.py         # XGroupOfTech Currency Ensemble: High-accuracy note & stack fusion
│   ├── xgt_currency_vision.py       # XGroupOfTech Cloud Currency Vision Engine (EN + TA speech)
│   ├── xgt_object_vision.py         # XGroupOfTech Cloud Vision Engine (Objects, color & spatial cues)
│   ├── object_detector.py           # XGroupOfTech Hybrid Object & Spatial Localization Engine
│   ├── suspicious_screener.py       # Authenticity Engine: Banknote security thread & ratio inspection
│   └── bill_verifier.py             # Smart Bill Engine: Printed receipt line-item & tax/total verification
│
├── models/                          # [XGroupOfTech Local Neural ONNX Weights]
│   ├── yolov8n_currency_best.onnx   # Custom Indian Banknote Model (₹10, ₹20, ₹50, ₹100, ₹200, ₹500)
│   ├── yolov5m.onnx                 # Local Object Detection Weights (Medium)
│   ├── yolov5s.onnx                 # Local Object Detection Weights (Small)
│   └── yolov8s-worldv2.onnx         # Open-Vocabulary Local Spatial Localization Weights
│
├── static/                          # [XGroupOfTech Frontend Assets]
│   ├── css/
│   │   └── style.css                # Responsive Desktop/Mobile Glassmorphic & High-Contrast UI
│   ├── js/
│   │   ├── camera.js                # WebRTC live camera stream, snapshot & mobile fallback controller
│   │   ├── speech.js                # 100% EN/TA UI dictionary, Edge-TTS playback & voice command engine
│   │   └── lucide.min.js            # Accessible vector icon runtime
│   └── audio_cache/                 # Cached neural speech MP3 files for rapid offline replay
│
├── templates/                       # [XGroupOfTech Jinja2 Web Views]
│   ├── base.html                    # Master navigation shell, desktop topbar, mobile dock & voice bar
│   ├── index.html                   # XGroupOfTech Assist Hub (Module cards + swipeable deck)
│   ├── currency.html                # Currency Recognition & Multi-Note Cash Counter Viewport
│   ├── objects.html                 # Object & Scene Recognition Viewport (Hybrid / Local switcher)
│   ├── bills.html                   # Smart Bill & Receipt Calculation Verifier Viewport
│   ├── emergency.html               # Emergency SOS Contacts, Live GPS & Direct SMS Alert Viewport
│   ├── docs.html                    # In-App XGroupOfTech Engineering Reference
│   └── settings.html                # Language, Voice Speed & High-Contrast Accessibility Settings
│
├── scratch/                         # Verification scripts & PDF documentation builder
├── app.py                           # Main XGroupOfTech Flask & Waitress Production Server
├── config.py                        # Environment & Application Configuration
├── requirements.txt                 # Python Runtime Dependencies
├── run_local.bat                    # One-Click Windows Dependency Check & Local Launcher
├── run_online.bat                   # One-Click Windows Public HTTPS Tunnel Launcher
├── Dockerfile                       # Container Deployment Specification (Port 7860)
└── README.md                        # XGroupOfTech System Overview & Deployment Guide
```

---

## XGroupOfTech Architecture & Core Modules

### 1. Frontend Engineering (`templates/` & `static/`)
- **HTML5 & Jinja2 Templates:** Modular multi-page responsive views built on a unified `base.html` shell (`index.html`, `currency.html`, `objects.html`, `bills.html`, `emergency.html`).
- **Custom CSS3 Responsive Layout (`static/css/style.css`):** Full desktop widescreen grid (topbar navigation, spacious viewport + side results layout) paired with touch-friendly mobile dock navigation and high-contrast visual modes.
- **Vanilla JavaScript ES6+ (`static/js/camera.js`, `static/js/speech.js`):**
  - **100% Bilingual UI Dictionary (`window.UI_I18N`):** Switching between English (`en`) and Tamil (`ta`) dynamically translates every heading, label, status pill, button, navigation item, toast, and spoken announcement across all pages.
  - **WebRTC Camera Engine (`camera.js`):** Connects to rear device camera via `navigator.mediaDevices.getUserMedia` with automatic mobile camera fallback and JPEG frame compression.
  - **Voice Command & Acoustic Control (`speech.js`):** Continuous browser `SpeechRecognition`, wake-word & direct command parsing, barge-in cancellation, and zero-latency cached Edge-TTS audio playback.

### 2. Backend Modules (`app.py` & `core_engine/`)
- **`app.py` (XGroupOfTech Core Server):** Flask REST backend hosted on Waitress WSGI (`threads=6`), exposing endpoints for currency scanning (`/api/detect-currency`), object recognition (`/api/detect-objects`, `/api/vision-stats`, `/api/vision-toggle`), authenticity screening (`/api/screen-suspicious`), bill verification (`/api/verify-bill`), neural TTS/STT (`/api/tts`, `/api/stt`), Emergency SOS SMS (`/api/sos/send`), and live system diagnostics (`/api/system/status`).
- **`core_engine/camera_processor.py` (XGroupOfTech Frame Processor):** Decodes Base64 images into OpenCV BGR arrays, verifies sharpness with Laplacian variance, caps frame resolution to `1280px`, and enhances low-light contrast using CLAHE.
- **`core_engine/currency_detector.py` & `core_engine/ensemble_currency.py` (XGroupOfTech Currency Engine):** Runs multi-angle ONNX banknote detection (`0°`, `90°`, `270°`) fused with deep visual note analysis across ₹10, ₹20, ₹50, ₹100, ₹200, and ₹500 denominations, returning exact stack totals and spoken breakdowns.
- **`core_engine/object_detector.py` & `core_engine/xgt_object_vision.py` (XGroupOfTech Vision Engine):** Combines semantic scene analysis with local ONNX spatial bounding boxes to identify everyday items, color cues, and relative left/center/right position.
- **`core_engine/suspicious_screener.py` (XGroupOfTech Security Screening Engine):** Evaluates banknote geometric aspect ratio, color saturation, security thread continuity, and watermark contrast to flag authentic or suspicious notes.
- **`core_engine/bill_verifier.py` (XGroupOfTech Bill Verification Engine):** Reads merchant names, item prices, tax, and printed grand totals using smart vision + offline RapidOCR fallback to detect billing overcharges or math mismatches.
- **XGroupOfTech Emergency SOS SMS (`app.py` TextBee Dispatch):** Formats live GPS coordinates (`lat`, `lng`) with direct Google Maps links and dispatches real SMS alerts to saved emergency contacts via TextBee SMS Gateway (or safe mock simulation when unconfigured).

---

## How to Run Locally (Windows One-Click or Terminal)

### Option A: One-Click Launcher (`run_local.bat`)
Double-click **`run_local.bat`**. It automatically checks Python, verifies and installs any missing packages from `requirements.txt`, validates all 4 ONNX models in `models/`, creates `.env` if absent, starts Waitress on port `5000`, and opens `http://127.0.0.1:5000` in your browser.

### Option B: Manual Terminal Execution
```bash
pip install -r requirements.txt
python app.py
```

Access URLs:
- **Desktop Browser:** `http://127.0.0.1:5000`
- **Mobile on Same Wi-Fi:** `http://<YOUR_LAN_IP>:5000`

---

## Key Highlights Built by XGroupOfTech

1. **Multi-Note Cash Calculator:** Detects multiple Indian currency notes together, totals every denomination, and speaks the result clearly in English or Tamil.
2. **100% Language Parity (English & Tamil):** Every button, card, status indicator, alert, and voice prompt adapts cleanly between English and Tamil.
3. **PC Widescreen & Mobile Responsive:** Designed with dedicated desktop navigation and wide dual-column scanning layouts alongside mobile touch controls.
4. **Offline-Resilient Local Fallback:** Ships pre-packaged ONNX vision weights and RapidOCR so currency detection, local object scanning, and receipt checks continue operating locally even without cloud connectivity.
