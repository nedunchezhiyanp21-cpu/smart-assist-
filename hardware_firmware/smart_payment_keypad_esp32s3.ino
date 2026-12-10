/**
 * SMART ASSIST 2-BOX HARDWARE CONTROLLER (ESP32-S3)
 * -------------------------------------------------------------------------
 * Complete Dual-Box Firmware for Blind & Visually Impaired Users:
 *   - BOX 1 (7 Tactile Buttons) : Wi-Fi -> Firebase RTDB REST API (Long-Distance Page Move + Auto-Scan)
 *   - BOX 2 (4x4 Braille Pad)   : Bluetooth BLE HID -> Phone Official UPI PIN Screen (Zero-Knowledge PIN)
 *
 * LIBRARIES REQUIRED IN ARDUINO IDE:
 *   1. Board        : "ESP32S3 Dev Module" (esp32 by Espressif Systems v2.x / v3.x)
 *   2. BLE Keyboard : "ESP32 BLE Keyboard" by T-vK (BleKeyboard.h)
 *      (Built-in ESP32 libraries used: WiFi.h, WiFiClientSecure.h, HTTPClient.h)
 *
 * PINOUT (SAFE ESP32-S3-WROOM-1 GPIOs — avoids Flash/PSRAM 26-37, USB 19-20, Strapping 0/3/45/46):
 *
 *  [BOX 1 — 7 Navigation & Scan Buttons (Active-LOW, wire switch between GPIO and GND)]
 *   - GPIO 1  : Currency Page + Auto-Scan
 *   - GPIO 2  : Objects Page + Auto-Scan
 *   - GPIO 8  : Bill Reader Page + Auto-Scan
 *   - GPIO 9  : Smart Payment (/pay, or opens QR Scanner if already on /pay)
 *   - GPIO 10 : Emergency SOS (HOLD 1.5s Long Press Guard to prevent accidental SMS!)
 *   - GPIO 11 : Universal SCAN / Capture on current page
 *   - GPIO 12 : BACK / HOME (Short Press = Back to Home, Hold 1.2s = Force Home)
 *
 *  [BOX 2 — Braille Payment Password Keypad (4x4 Matrix, 8 GPIOs, Zero Website PIN Exposure)]
 *   - Row Pins (OUTPUT)      : GPIO 4, 5, 6, 7
 *   - Col Pins (INPUT_PULLUP): GPIO 15, 16, 17, 18
 *   - Matrix Keys (Place Braille Stickers on Top):
 *       ['1', '2', '3', 'C']   -> 'C' = CLEAR (BLE Backspace inside UPI PIN box)
 *       ['4', '5', '6', 'X']   -> 'X' = CANCEL (BLE Esc + Firebase PAY_CANCEL)
 *       ['7', '8', '9', 'E']   -> 'E' = ENTER (BLE Return + Firebase PAY_CONFIRM)
 *       ['*', '0', '#', 'M']   -> 'M' = Optional Haptic Mode Check
 *
 *  [TACTILE & AUDIO FEEDBACK OUTPUTS]
 *   - GPIO 21 : Coin Vibration Motor (via 2N2222/BC547 transistor + flyback diode)
 *   - GPIO 14 : Passive Piezo Buzzer
 *   - GPIO 47 : Status LED (Optional — HIGH when Wi-Fi connected)
 *
 * CRITICAL SECURITY RULE:
 *   - Digits '0'-'9' and Clear ('C') ONLY go directly over encrypted Bluetooth BLE HID
 *     to the user's phone OS / Official UPI PIN prompt.
 *   - PIN digits are NEVER sent to Firebase, NEVER sent to Flask/Website, NEVER printed
 *     to Serial logs, and NEVER spoken aloud.
 */

#include <Arduino.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <BleKeyboard.h>

// =========================================================================
// 1. USER CONFIGURATION (Update your Wi-Fi / Mobile Hotspot credentials)
// =========================================================================
const char* WIFI_SSID     = "YOUR_WIFI_OR_HOTSPOT_NAME";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";

// Firebase Realtime Database (sakthi-project-50e59)
const char* FIREBASE_BASE_URL = "https://sakthi-project-50e59-default-rtdb.firebaseio.com";
const char* DEVICE_ID         = "nav_box_01";
// If you later add Firebase Database Secret auth, put "?auth=YOUR_SECRET", else leave ""
const char* FIREBASE_AUTH     = "";

// =========================================================================
// 2. GPIO DEFINITIONS (ESP32-S3 Safe Pins)
// =========================================================================
// Box 1: 7 Navigation & Scan Push Buttons
const int PIN_BTN_CURRENCY = 1;
const int PIN_BTN_OBJECTS  = 2;
const int PIN_BTN_BILLS    = 8;
const int PIN_BTN_PAY      = 9;
const int PIN_BTN_SOS      = 10; // Requires 1500ms hold
const int PIN_BTN_SCAN     = 11;
const int PIN_BTN_BACK     = 12;

// Box 2: 4x4 Braille Matrix Keypad
const int MATRIX_ROWS[4] = {4, 5, 6, 7};
const int MATRIX_COLS[4] = {15, 16, 17, 18};
const char KEY_MAP[4][4] = {
  {'1', '2', '3', 'C'},
  {'4', '5', '6', 'X'},
  {'7', '8', '9', 'E'},
  {'*', '0', '#', 'M'}
};

// Haptic, Audio & Status Outputs
const int PIN_HAPTIC_MOTOR = 21;
const int PIN_BUZZER       = 14;
const int PIN_STATUS_LED   = 47;

// =========================================================================
// 3. RUNTIME STATE
// =========================================================================
BleKeyboard bleKeyboard("SmartAssist Braille Keypad", "Smart Assist Hardware", 100);

unsigned long cmdSeq            = 100;
unsigned long lastNavPressMs    = 0;
unsigned long lastMatrixPressMs = 0;
unsigned long lastHeartbeatMs   = 0;
bool wifiWasConnected           = false;

const unsigned long NAV_DEBOUNCE_MS    = 350;
const unsigned long MATRIX_DEBOUNCE_MS = 230;
const unsigned long SOS_HOLD_MS        = 1500;
const unsigned long HEARTBEAT_MS       = 30000;

// =========================================================================
// 4. TACTILE + BUZZER FEEDBACK HELPERS
// =========================================================================
void pulseFeedback(int durationMs, int freqHz) {
  digitalWrite(PIN_HAPTIC_MOTOR, HIGH);
  if (freqHz > 0) {
    tone(PIN_BUZZER, freqHz, durationMs);
  }
  delay(durationMs);
  digitalWrite(PIN_HAPTIC_MOTOR, LOW);
}

void doublePulseFeedback(int durationMs, int freqHz) {
  pulseFeedback(durationMs, freqHz);
  delay(60);
  pulseFeedback(durationMs, freqHz + 200);
}

// =========================================================================
// 5. WI-FI + FIREBASE REST API HELPERS (Long Distance Cloud Sync)
// =========================================================================
void ensureWiFiConnected() {
  if (WiFi.status() == WL_CONNECTED) {
    if (!wifiWasConnected) {
      wifiWasConnected = true;
      digitalWrite(PIN_STATUS_LED, HIGH);
      Serial.println("[WiFi] Connected! IP: " + WiFi.localIP().toString());
    }
    return;
  }

  wifiWasConnected = false;
  digitalWrite(PIN_STATUS_LED, LOW);
  static unsigned long lastRetry = 0;
  if (millis() - lastRetry > 15000) {
    lastRetry = millis();
    Serial.println("[WiFi] Waiting for hotspot & reconnecting...");
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  }
}

bool firebasePatch(const String& path, const String& jsonPayload) {
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[Firebase] Skipped - Wi-Fi offline");
    return false;
  }

  WiFiClientSecure client;
  client.setInsecure(); // Works with Firebase SSL without manual root cert maintenance
  client.setTimeout(5000);

  HTTPClient http;
  String url = String(FIREBASE_BASE_URL) + "/devices/" + String(DEVICE_ID) + path + ".json" + String(FIREBASE_AUTH);

  if (!http.begin(client, url)) {
    return false;
  }
  http.addHeader("Content-Type", "application/json");
  int code = http.PATCH(jsonPayload);
  http.end();

  Serial.printf("[Firebase] PATCH %s -> HTTP %d\n", path.c_str(), code);
  return (code >= 200 && code < 300);
}

void sendFirebaseCommand(const String& action, const String& moduleName, const String& pressType = "short") {
  cmdSeq++;
  // Uses Firebase server timestamp {".sv":"timestamp"} so no RTC needed on ESP32
  String json = "{\"seq\":" + String(cmdSeq) +
                ",\"action\":\"" + action + "\"" +
                ",\"module\":\"" + moduleName + "\"" +
                ",\"press_type\":\"" + pressType + "\"" +
                ",\"consumed\":false" +
                ",\"created_at\":{\".sv\":\"timestamp\"}}";

  bool ok = firebasePatch("/live_command", json);
  if (ok) {
    doublePulseFeedback(45, 1300);
  } else {
    pulseFeedback(180, 350); // Low buzz error alert if offline
  }
}

void sendHeartbeat(const String& modeStr) {
  String json = "{\"online\":true,\"mode\":\"" + modeStr + "\",\"ble_connected\":" +
                String(bleKeyboard.isConnected() ? "true" : "false") +
                ",\"rssi\":" + String(WiFi.RSSI()) + "}";
  firebasePatch("/status", json);
}

// =========================================================================
// 6. BOX 1: 7 NAVIGATION & SCAN BUTTON HANDLER
// =========================================================================
void handleBox1Buttons() {
  unsigned long now = millis();
  if (now - lastNavPressMs < NAV_DEBOUNCE_MS) return;

  if (digitalRead(PIN_BTN_CURRENCY) == LOW) {
    lastNavPressMs = now;
    pulseFeedback(40, 1000);
    sendFirebaseCommand("OPEN_AND_SCAN", "currency");
    return;
  }

  if (digitalRead(PIN_BTN_OBJECTS) == LOW) {
    lastNavPressMs = now;
    pulseFeedback(40, 1050);
    sendFirebaseCommand("OPEN_AND_SCAN", "objects");
    return;
  }

  if (digitalRead(PIN_BTN_BILLS) == LOW) {
    lastNavPressMs = now;
    pulseFeedback(40, 1100);
    sendFirebaseCommand("OPEN_AND_SCAN", "bills");
    return;
  }

  if (digitalRead(PIN_BTN_PAY) == LOW) {
    lastNavPressMs = now;
    pulseFeedback(40, 1200);
    sendFirebaseCommand("OPEN_PAY", "pay");
    return;
  }

  // Emergency SOS: Long Press (1.5s) safety guard prevents pocket false-triggers
  if (digitalRead(PIN_BTN_SOS) == LOW) {
    unsigned long holdStart = millis();
    while (digitalRead(PIN_BTN_SOS) == LOW) {
      if (millis() - holdStart >= SOS_HOLD_MS) {
        lastNavPressMs = millis();
        pulseFeedback(220, 1800);
        sendFirebaseCommand("TRIGGER_SOS", "emergency", "long");
        while (digitalRead(PIN_BTN_SOS) == LOW) delay(20); // wait release
        return;
      }
      delay(15);
    }
    lastNavPressMs = millis();
    pulseFeedback(30, 500); // Short buzz indicates "Hold longer for SOS"
    return;
  }

  if (digitalRead(PIN_BTN_SCAN) == LOW) {
    lastNavPressMs = now;
    pulseFeedback(45, 1400);
    sendFirebaseCommand("TRIGGER_SCAN", "current");
    return;
  }

  if (digitalRead(PIN_BTN_BACK) == LOW) {
    unsigned long holdStart = millis();
    while (digitalRead(PIN_BTN_BACK) == LOW && (millis() - holdStart) < 1200) {
      delay(15);
    }
    lastNavPressMs = millis();
    bool isLong = (millis() - holdStart) >= 1200;
    pulseFeedback(40, isLong ? 800 : 900);
    sendFirebaseCommand(isLong ? "GO_HOME" : "GO_BACK", "home", isLong ? "long" : "short");
    while (digitalRead(PIN_BTN_BACK) == LOW) delay(15);
    return;
  }
}

// =========================================================================
// 7. BOX 2: BRAILLE PAYMENT PASSWORD KEYPAD (4x4 MATRIX -> BLE HID ONLY)
// =========================================================================
char scanMatrixKey() {
  for (int r = 0; r < 4; r++) {
    digitalWrite(MATRIX_ROWS[r], LOW);
    delayMicroseconds(60);
    for (int c = 0; c < 4; c++) {
      if (digitalRead(MATRIX_COLS[c]) == LOW) {
        digitalWrite(MATRIX_ROWS[r], HIGH);
        return KEY_MAP[r][c];
      }
    }
    digitalWrite(MATRIX_ROWS[r], HIGH);
  }
  return '\0';
}

void handleBox2Keypad() {
  unsigned long now = millis();
  if (now - lastMatrixPressMs < MATRIX_DEBOUNCE_MS) return;

  char key = scanMatrixKey();
  if (key == '\0') return;
  lastMatrixPressMs = now;

  // A. Braille Numeric Digits 0-9 (STRICT ZERO-KNOWLEDGE: BLE HID ONLY, NEVER FIREBASE/SERIAL!)
  if (key >= '0' && key <= '9') {
    if (bleKeyboard.isConnected()) {
      bleKeyboard.print(key);
    }
    // Uniform tactile click so audio timing/tone never leaks which digit was pressed
    pulseFeedback(40, 950);
    return;
  }

  // B. CLEAR Button ('C') -> OS HID Backspace (NEVER logged or sent to Firebase)
  if (key == 'C') {
    if (bleKeyboard.isConnected()) {
      bleKeyboard.write(KEY_BACKSPACE);
    }
    pulseFeedback(65, 700);
    return;
  }

  // C. CANCEL Button ('X') -> BLE Esc + Safe Cancel Sync
  if (key == 'X') {
    if (bleKeyboard.isConnected()) {
      bleKeyboard.write(KEY_ESC);
    }
    pulseFeedback(140, 440);
    sendFirebaseCommand("PAY_CANCEL", "pay");
    return;
  }

  // D. ENTER / CONFIRM Button ('E') -> BLE Return + Safe Physical Confirm Sync
  if (key == 'E') {
    if (bleKeyboard.isConnected()) {
      bleKeyboard.write(KEY_RETURN);
    }
    doublePulseFeedback(70, 1600);
    sendFirebaseCommand("PAY_CONFIRM", "pay");
    return;
  }

  // E. Mode Status Check ('M')
  if (key == 'M') {
    sendHeartbeat(bleKeyboard.isConnected() ? "PIN_HID_READY" : "WEB_NAV");
    pulseFeedback(50, 1150);
  }
}

// =========================================================================
// 8. SETUP & MAIN LOOP
// =========================================================================
void setup() {
  Serial.begin(115200);
  delay(200);
  Serial.println("\n=== Smart Assist 2-Box ESP32-S3 Booting ===");

  // Box 1 Pull-up Inputs
  pinMode(PIN_BTN_CURRENCY, INPUT_PULLUP);
  pinMode(PIN_BTN_OBJECTS,  INPUT_PULLUP);
  pinMode(PIN_BTN_BILLS,    INPUT_PULLUP);
  pinMode(PIN_BTN_PAY,      INPUT_PULLUP);
  pinMode(PIN_BTN_SOS,      INPUT_PULLUP);
  pinMode(PIN_BTN_SCAN,     INPUT_PULLUP);
  pinMode(PIN_BTN_BACK,     INPUT_PULLUP);

  // Box 2 Matrix Keypad Setup
  for (int r = 0; r < 4; r++) {
    pinMode(MATRIX_ROWS[r], OUTPUT);
    digitalWrite(MATRIX_ROWS[r], HIGH);
  }
  for (int c = 0; c < 4; c++) {
    pinMode(MATRIX_COLS[c], INPUT_PULLUP);
  }

  // Feedback Outputs
  pinMode(PIN_HAPTIC_MOTOR, OUTPUT);
  pinMode(PIN_BUZZER,       OUTPUT);
  pinMode(PIN_STATUS_LED,   OUTPUT);
  digitalWrite(PIN_HAPTIC_MOTOR, LOW);
  digitalWrite(PIN_STATUS_LED,   LOW);

  // Start Bluetooth BLE HID Keyboard (for Phone UPI PIN screen)
  bleKeyboard.begin();

  // Start Wi-Fi (for Long-Distance Firebase RTDB Control)
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  doublePulseFeedback(70, 1200);
}

void loop() {
  ensureWiFiConnected();
  handleBox1Buttons();
  handleBox2Keypad();

  if (WiFi.status() == WL_CONNECTED && (millis() - lastHeartbeatMs >= HEARTBEAT_MS)) {
    lastHeartbeatMs = millis();
    sendHeartbeat(bleKeyboard.isConnected() ? "WEB_NAV+BLE" : "WEB_NAV");
  }

  delay(10);
}
