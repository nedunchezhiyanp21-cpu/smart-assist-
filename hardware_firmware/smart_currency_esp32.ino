/*
 * =====================================================================================
 * PROJECT: AI-POWERED SMART CURRENCY DETECTION SYSTEM FOR VISUALLY IMPAIRED PEOPLE
 * MODULE: ESP32 Smart IoT Accessibility Controller Firmware
 * =====================================================================================
 * Description:
 *  Provides physical button inputs and haptic/audio feedback for visually impaired users.
 *  Communicates wirelessly with the Web Application via Bluetooth Low Energy (BLE).
 *
 * Pin Connections:
 *  - Button 1 (Currency Detection) : GPIO 18 (Internal Pull-Up)
 *  - Button 2 (Object Recognition)  : GPIO 19 (Internal Pull-Up)
 *  - Button 3 (Emergency SOS)       : GPIO 21 (Internal Pull-Up)
 *  - Vibration Motor Driver (NPN)  : GPIO 22
 *  - Active Buzzer                 : GPIO 23
 * =====================================================================================
 */

#include <BLEDevice.h>
#include <BLEServer.h>
#include <BLEUtils.h>
#include <BLE2902.h>

// BLE UUID Definitions
#define SERVICE_UUID        "4fafc201-1fb5-459e-8fcc-c5c9c331914b"
#define CHAR_BUTTON_UUID    "beb5483e-36e1-4688-b7f5-ea07361b26a8"
#define CHAR_FEEDBACK_UUID  "6e400002-b5a3-f393-e0a9-e50e24dcca9e"

// Pin Assignments
const int PIN_BTN_CURRENCY  = 18;
const int PIN_BTN_OBJECT    = 19;
const int PIN_BTN_EMERGENCY = 21;
const int PIN_VIBRATION     = 22;
const int PIN_BUZZER        = 23;

// BLE Server & Characteristics
BLEServer* pServer = NULL;
BLECharacteristic* pBtnCharacteristic = NULL;
BLECharacteristic* pFeedbackCharacteristic = NULL;
bool deviceConnected = false;
bool oldDeviceConnected = false;

// Debounce state tracking
unsigned long lastDebounceTime1 = 0;
unsigned long lastDebounceTime2 = 0;
unsigned long lastDebounceTime3 = 0;
const unsigned long DEBOUNCE_DELAY = 250; // ms

// Feedback Callback from Web App
class FeedbackCallbacks: public BLECharacteristicCallbacks {
    void onWrite(BLECharacteristic *pCharacteristic) {
        String value = pCharacteristic->getValue().c_str();
        if (value.length() > 0) {
            Serial.print("[BLE FEEDBACK RECEIVED]: ");
            Serial.println(value);

            if (value == "VIBRATE_SHORT") {
                triggerHaptic(180);
            } else if (value == "BEEP_SUCCESS") {
                triggerBeepSuccess();
            } else if (value == "BEEP_SUSPICIOUS") {
                triggerBeepSuspicious();
            } else if (value == "ALERT_SOS") {
                triggerEmergencyAlert();
            }
        }
    }
};

class ServerCallbacks: public BLEServerCallbacks {
    void onConnect(BLEServer* pServer) {
        deviceConnected = true;
        Serial.println("[BLE]: Client Connected (Web App)!");
        triggerHaptic(200);
        tone(PIN_BUZZER, 2000, 150);
    }

    void onDisconnect(BLEServer* pServer) {
        deviceConnected = false;
        Serial.println("[BLE]: Client Disconnected.");
    }
};

// Haptic & Sound Helper Functions
void triggerHaptic(int durationMs) {
    digitalWrite(PIN_VIBRATION, HIGH);
    delay(durationMs);
    digitalWrite(PIN_VIBRATION, LOW);
}

void triggerBeepSuccess() {
    digitalWrite(PIN_VIBRATION, HIGH);
    tone(PIN_BUZZER, 1800, 100);
    delay(100);
    digitalWrite(PIN_VIBRATION, LOW);
}

void triggerBeepSuspicious() {
    for (int i = 0; i < 2; i++) {
        digitalWrite(PIN_VIBRATION, HIGH);
        tone(PIN_BUZZER, 900, 150);
        delay(150);
        digitalWrite(PIN_VIBRATION, LOW);
        delay(100);
    }
}

void triggerEmergencyAlert() {
    for (int i = 0; i < 5; i++) {
        digitalWrite(PIN_VIBRATION, HIGH);
        tone(PIN_BUZZER, 2500, 200);
        delay(200);
        digitalWrite(PIN_VIBRATION, LOW);
        tone(PIN_BUZZER, 1500, 200);
        delay(200);
    }
}

void setup() {
    Serial.begin(115200);
    Serial.println("=================================================");
    Serial.println(" Smart Currency Detection - ESP32 Controller Init");
    Serial.println("=================================================");

    // Pin Modes
    pinMode(PIN_BTN_CURRENCY, INPUT_PULLUP);
    pinMode(PIN_BTN_OBJECT, INPUT_PULLUP);
    pinMode(PIN_BTN_EMERGENCY, INPUT_PULLUP);
    pinMode(PIN_VIBRATION, OUTPUT);
    pinMode(PIN_BUZZER, OUTPUT);

    digitalWrite(PIN_VIBRATION, LOW);
    digitalWrite(PIN_BUZZER, LOW);

    // Initial Test Beep
    tone(PIN_BUZZER, 1200, 80);

    // Initialize BLE
    BLEDevice::init("Smart-Access-ESP32");
    pServer = BLEDevice::createServer();
    pServer->setCallbacks(new ServerCallbacks());

    BLEService *pService = pServer->createService(SERVICE_UUID);

    // Button Notification Characteristic
    pBtnCharacteristic = pService->createCharacteristic(
        CHAR_BUTTON_UUID,
        BLECharacteristic::PROPERTY_READ |
        BLECharacteristic::PROPERTY_NOTIFY
    );
    pBtnCharacteristic->addDescriptor(new BLE2902());

    // Feedback Write Characteristic (Web App -> ESP32)
    pFeedbackCharacteristic = pService->createCharacteristic(
        CHAR_FEEDBACK_UUID,
        BLECharacteristic::PROPERTY_WRITE
    );
    pFeedbackCharacteristic->setCallbacks(new FeedbackCallbacks());

    pService->start();

    // Start BLE Advertising
    BLEAdvertising *pAdvertising = BLEDevice::getAdvertising();
    pAdvertising->addServiceUUID(SERVICE_UUID);
    pAdvertising->setScanResponse(true);
    pAdvertising->setMinPreferred(0x06);
    pAdvertising->setMinPreferred(0x12);
    BLEDevice::startAdvertising();

    Serial.println("[BLE]: Advertising as 'Smart-Access-ESP32'. Ready to pair with Web App!");
}

void loop() {
    unsigned long now = millis();

    // Button 1: Currency Recognition
    if (digitalRead(PIN_BTN_CURRENCY) == LOW && (now - lastDebounceTime1 > DEBOUNCE_DELAY)) {
        lastDebounceTime1 = now;
        Serial.println("[BUTTON 1 PRESSED]: Currency Detection");
        triggerHaptic(80);
        if (deviceConnected) {
            pBtnCharacteristic->setValue("BUTTON_1_CURRENCY");
            pBtnCharacteristic->notify();
        }
    }

    // Button 2: Object Recognition
    if (digitalRead(PIN_BTN_OBJECT) == LOW && (now - lastDebounceTime2 > DEBOUNCE_DELAY)) {
        lastDebounceTime2 = now;
        Serial.println("[BUTTON 2 PRESSED]: Object Recognition");
        triggerHaptic(80);
        if (deviceConnected) {
            pBtnCharacteristic->setValue("BUTTON_2_OBJECT");
            pBtnCharacteristic->notify();
        }
    }

    // Button 3: Emergency SOS
    if (digitalRead(PIN_BTN_EMERGENCY) == LOW && (now - lastDebounceTime3 > DEBOUNCE_DELAY)) {
        lastDebounceTime3 = now;
        Serial.println("[BUTTON 3 PRESSED]: Emergency Assistance SOS!");
        triggerEmergencyAlert();
        if (deviceConnected) {
            pBtnCharacteristic->setValue("BUTTON_3_EMERGENCY");
            pBtnCharacteristic->notify();
        }
    }

    // Reconnection handling
    if (!deviceConnected && oldDeviceConnected) {
        delay(500);
        pServer->startAdvertising();
        Serial.println("[BLE]: Restarting advertising...");
        oldDeviceConnected = deviceConnected;
    }
    if (deviceConnected && !oldDeviceConnected) {
        oldDeviceConnected = deviceConnected;
    }

    delay(20);
}
