---
title: AI Smart Assist
emoji: 💎
colorFrom: purple
colorTo: pink
sdk: docker
app_port: 7860
pinned: false
---

# 🌟 AI-Powered Smart Currency & Multimodal Assistive Web System
### Designed for Blind and Visually Impaired Individuals

An accessible, AI-powered assistive Web Application and Progressive Web App (PWA) with **Deep Neural Network Indian Banknote Detection**, **Multi-Note Cash Calculator**, **Everyday Object Recognition**, **Security Feature Verification**, and **Universal Double-Tap Bilingual Voice Assistant (Tamil & English)**.

---

## 📁 Project File & Folder Organization (ப்ராப்பர் ஃபைல் ஆர்கனைசேஷன்)

```text
smart_currency_web/
│
├── 📂 ai_engine/                    # [Backend AI Processing Core]
│   ├── __init__.py                  # Exposes clean module interfaces
│   ├── camera_processor.py          # 📷 CAMERA MODULE: Base64 decoding, blur check & enhancement
│   ├── currency_detector.py         # 💵 Banknote Recognition & Multi-Note Cash Calculator (YOLOv8)
│   ├── object_detector.py           # 🔍 Real-Time Object Recognition Engine (YOLOv5)
│   ├── suspicious_screener.py       # 🛡️ Banknote Security Thread & Authenticity Verification
│   └── bill_verifier.py             # 🧾 Printed Receipt & Store Bill OCR Math Verifier
│
├── 📂 models/                       # [Pre-Trained Deep Learning Neural Models]
│   ├── yolov8n_currency_best.onnx   # Trained Indian Banknote Model (₹10, ₹20, ₹50, ₹100, ₹200, ₹500)
│   ├── yolov5m.onnx                 # Real-time MS COCO Object Detection Model (Medium)
│   └── yolov5s.onnx                 # Lightweight Object Detection Model (Small)
│
├── 📂 static/                       # [Frontend Client Assets & Styles]
│   ├── 📂 css/
│   │   └── style.css                # Accessible UI themes & high-contrast styling
│   ├── 📂 js/
│   │   ├── camera.js                # 📷 CLIENT CAMERA: WebRTC video stream & snapshot controller
│   │   ├── speech.js                # 🗣️ VOICE ASSISTANT: Double-tap language toggle & Edge-TTS cache
│   │   └── lucide.min.js            # Accessibility icons
│   └── 📂 audio_cache/              # Cached neural speech MP3 files for instant offline replay
│
├── 📂 templates/                    # [Jinja2 HTML Web UI Views]
│   ├── base.html                    # Master layout with floating 3D gradient bubbles & toast alert
│   ├── index.html                   # Accessible Single-Card Deck Home Menu (Swipe left/right)
│   ├── currency.html                # Currency Recognition & Multi-Note Cash Counter Viewport
│   ├── objects.html                 # Object Recognition ("What am I holding?") Viewport
│   ├── screening.html               # Suspicious / Fake Note Security Screening Viewport
│   ├── bills.html                   # Smart Bill & Receipt Math Verification Viewport
│   ├── location.html                # GPS Location & Address Reader
│   ├── emergency.html               # Emergency SOS Alert with live GPS WhatsApp dispatch
│   └── settings.html                # Voice & theme customization options
│
├── 📂 hardware_firmware/            # [Optional Physical IoT Controller]
│   └── smart_currency_esp32.ino     # ESP32 Bluetooth BLE 3-Button & Haptic Vibration Firmware
│
├── app.py                           # 🚀 Main Flask & Production Waitress Server
├── config.py                        # App Configuration Settings
├── requirements.txt                 # Python Dependencies
└── README.md                        # Complete Documentation & Presentation Guide
```

---

## 📷 Camera Module Architecture (கேமரா மாடியூல் விளக்கம்)

The camera architecture is cleanly divided into two dedicated components:

1. **Frontend Camera Stream Controller (`static/js/camera.js`):**
   - Connects to the device camera using the HTML5 `navigator.mediaDevices.getUserMedia` API.
   - Automatically prioritizes the **rear/environment camera** (`facingMode: { ideal: "environment" }`) for easy banknote pointing.
   - Provides seamless fallback to native mobile camera file capture on mobile Chrome/Safari.
   - Captures high-resolution canvas snapshots and encodes frames into base64 JPEG strings for AI transmission.

2. **Backend Camera Frame Processor (`ai_engine/camera_processor.py`):**
   - `decode_image_base64(base64_str)`: Decodes incoming base64 camera frames into standard OpenCV BGR numpy arrays.
   - `check_frame_blur(img_bgr)`: Computes Laplacian variance to prevent scanning blurry or low-light images.
   - `resize_frame_max(img_bgr)`: Automatically normalizes high-resolution smartphone photos (e.g. 4000x3000 down to 1280px) for fast neural inference in under 250 milliseconds.
   - `enhance_frame_contrast(img_bgr)`: Applies adaptive histogram equalization (CLAHE) for dark environments.

---

## 💡 How to Explain Each File (ப்ராஜெக்ட் எக்ஸ்பிளனேஷன் பாயிண்ட்ஸ்)

When explaining this project to professors, evaluators, or in an interview, use these clear points:

- **`app.py`:**
  - *"This is our main entry point and backend server. It hosts the REST APIs for currency recognition, object detection, bill reading, and Edge-TTS voice generation, served via a high-concurrency production server (Waitress)."*
- **`ai_engine/currency_detector.py`:**
  - *"This module performs Indian Banknote recognition and multi-note cash summation. It runs our dedicated YOLOv8 model (`yolov8n_currency_best.onnx`) across orientations (0°, 90° CW, 90° CCW). It detects whether a single note or multiple notes are presented, sums the total amount, and returns natural voice strings in Tamil and English."*
- **`ai_engine/camera_processor.py`:**
  - *"This module handles all server-side camera frame processing: decoding base64 payloads from the web client, checking frame blur, and normalizing dimensions."*
- **`ai_engine/object_detector.py`:**
  - *"Answers 'What am I holding?'. It uses YOLOv5 to detect everyday items (phones, bottles, keys, cups, books) and announces their spatial position relative to the user."*
- **`ai_engine/suspicious_screener.py`:**
  - *"Checks physical banknote authenticity markers: aspect ratio consistency, security thread continuity, and watermark contrast."*
- **`ai_engine/bill_verifier.py`:**
  - *"Extracts line-item prices from store receipts using OCR, computes the mathematical sum, and flags any calculation discrepancies or overcharges."*
- **`static/js/speech.js`:**
  - *"Our accessible voice assistant engine. It features our **Universal Double-Tap Language Switcher**: double-tapping anywhere on the screen toggles the language between Tamil and English without accidentally clicking any underlying buttons."*
- **`static/js/camera.js`:**
  - *"The client-side WebRTC camera module managing video streaming, canvas snapshot capturing, and mobile camera fallbacks."*

---

## 💻 How to Run in VS Code (விஎஸ் கோட்-ல எப்படி ரன் பண்றது)

### Step 1: Open the Project in VS Code
1. Open **Visual Studio Code**.
2. Click **File** $\rightarrow$ **Open Folder...**
3. Select this folder: `c:\Users\nithi\Downloads\smart_currency_web`.

### Step 2: Open Terminal in VS Code
- Press `Ctrl + ` ` (Backtick) or click **Terminal** $\rightarrow$ **New Terminal** at the top menu.

### Step 3: Install Required Packages (First time only)
In the VS Code terminal, run:
```bash
pip install -r requirements.txt
```

### Step 4: Run the Application
In the VS Code terminal, type:
```bash
python app.py
```
You will see:
```text
================================================================================
🚀 AI SMART CURRENCY & ASSISTIVE SYSTEM (PRODUCTION SERVER)
📡 Local Desktop:   http://127.0.0.1:5000
📱 Mobile / Wi-Fi:  http://<YOUR_IP>:5000
================================================================================
```

### Step 5: Open on Browser & Phone
- **On Laptop/Desktop:** Open Google Chrome and go to `http://127.0.0.1:5000/currency`.
- **On Mobile Phone (Same Wi-Fi):** Open Chrome on your phone and enter `http://192.168.1.138:5000/currency`.

---

## 🌟 Key Highlights for Presentation

1. **Multi-Currency Cash Calculator:**
   - Place multiple notes (e.g., ₹100 and ₹50) in front of the camera $\rightarrow$ It automatically detects both notes, adds them up, and announces: *"மொத்தம் 2 நோட்டுகள்: ஒரு 100 ரூபாய், ஒரு 50 ரூபாய். மொத்த தொகை 150 ரூபாய்."*
2. **Universal Double-Tap Voice Switcher:**
   - Double-tap anywhere on the screen $\rightarrow$ switches voice language between **English** and **Tamil** instantly.
   - Built-in event blocker prevents any underlying buttons or links from accidentally firing.
3. **100% Offline Capable:**
   - Runs locally on CPU using ONNX Runtime / OpenCV DNN with low latency (~200ms per frame).
