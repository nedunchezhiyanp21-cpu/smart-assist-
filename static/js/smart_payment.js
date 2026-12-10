/**
 * Smart Payment Frontend Controller (Voice + Contacts + QR + Braille Hardware Architecture)
 * -----------------------------------------------------------------------------------------
 * Logically separated client module for `/pay`.
 *
 * CRITICAL SECURITY INVARIANTS:
 * - Zero custom UPI PIN input forms anywhere in DOM or JS state.
 * - NEVER captures, stores, logs, transmits, or speaks PIN digits.
 * - Voice command "Confirm Payment" ONLY opens/reads summary and prompts for
 *   separate manual/physical Confirm button action (never authorizes alone).
 */

(function () {
  const FALLBACK_CONTACTS = [
    { id: "c1", name: "Ramesh", name_ta: "ரமேஷ்", phone: "+91 98*** **101", payment_id: "ramesh@smartpay", initials: "RA", color: "#7c3aed" },
    { id: "c2", name: "Kanna", name_ta: "கண்ணா", phone: "+91 98*** **102", payment_id: "kanna@smartpay", initials: "KA", color: "#0891b2" },
    { id: "c3", name: "Arun", name_ta: "அருண்", phone: "+91 98*** **103", payment_id: "arun@smartpay", initials: "AR", color: "#059669" },
    { id: "c4", name: "Priya", name_ta: "பிரியா", phone: "+91 98*** **104", payment_id: "priya@smartpay", initials: "PR", color: "#db2777" },
    { id: "c5", name: "Kumar", name_ta: "குமார்", phone: "+91 98*** **105", payment_id: "kumar@smartpay", initials: "KU", color: "#d97706" },
    { id: "c6", name: "Divya", name_ta: "திவ்யா", phone: "+91 98*** **106", payment_id: "divya@smartpay", initials: "DI", color: "#4f46e5" },
    { id: "c7", name: "Suresh", name_ta: "சுரேஷ்", phone: "+91 98*** **107", payment_id: "suresh@smartpay", initials: "SU", color: "#0d9488" },
    { id: "c8", name: "Mani", name_ta: "மணி", phone: "+91 98*** **108", payment_id: "mani@smartpay", initials: "MA", color: "#9333ea" },
    { id: "c9", name: "Vijay", name_ta: "விஜய்", phone: "+91 98*** **109", payment_id: "vijay@smartpay", initials: "VI", color: "#2563eb" },
    { id: "c10", name: "Anitha", name_ta: "அனிதா", phone: "+91 98*** **110", payment_id: "anitha@smartpay", initials: "AN", color: "#be185d" }
  ];

  const BRAILLE_PATTERNS = [
    { d: "1", pattern: "⠁", dots: "Dot 1" },
    { d: "2", pattern: "⠃", dots: "Dots 1-2" },
    { d: "3", pattern: "⠉", dots: "Dots 1-4" },
    { d: "4", pattern: "⠙", dots: "Dots 1-4-5" },
    { d: "5", pattern: "⠑", dots: "Dots 1-5" },
    { d: "6", pattern: "⠋", dots: "Dots 1-2-4" },
    { d: "7", pattern: "⠛", dots: "Dots 1-2-4-5" },
    { d: "8", pattern: "⠓", dots: "Dots 1-2-5" },
    { d: "9", pattern: "⠊", dots: "Dots 2-4" },
    { d: "0", pattern: "⠚", dots: "Dots 2-4-5" }
  ];

  const state = {
    contacts: [...FALLBACK_CONTACTS],
    transactions: [],
    selectedContact: null,
    amount: "",
    method: "Official UPI Provider Handoff",
    officialProviderConfigured: false,
    providerMode: "SANDBOX_DEMO",
    statusCode: "READY",
    lastStatusMessageEn: "Ready for voice or touch payment.",
    lastStatusMessageTa: "குரல் அல்லது தொடு கட்டளைக்குத் தயார்.",
    pendingConfirmation: null,
    scannedQR: null,
    qrCameraMgr: null,
    isScanningQR: false,
    bleDeviceName: null,
    brailleListening: true,
    joyNavMode: "contacts",
    joyContactIndex: -1,
    joyAmountIndex: -1
  };

  function getLang() {
    return (window.voiceAssistant && window.voiceAssistant.currentLanguage) || localStorage.getItem("app_language") || "en";
  }

  function speakText(enMsg, taMsg) {
    const lang = getLang();
    const text = (lang === "ta") ? (taMsg || enMsg) : enMsg;
    if (window.voiceAssistant) {
      window.voiceAssistant.speak(text, lang);
    }
  }

  function setStatus(code, enMsg, taMsg, pillClass = "") {
    state.statusCode = code;
    state.lastStatusMessageEn = enMsg;
    state.lastStatusMessageTa = taMsg;

    const lang = getLang();
    const msg = (lang === "ta") ? taMsg : enMsg;
    const badge = document.getElementById("payStatusBadge");
    const detail = document.getElementById("payStatusDetail");
    if (badge) {
      badge.textContent = code.replace(/_/g, " ");
      badge.className = "pay-status-pill " + pillClass;
    }
    if (detail) {
      detail.textContent = msg;
    }
  }

  function initTheme() {
    const saved = localStorage.getItem("pay_theme") || "light";
    applyTheme(saved, false);
  }

  function applyTheme(theme, announce = true) {
    const shell = document.getElementById("payShell");
    const btn = document.getElementById("payThemeToggleBtn");
    const clean = (theme === "dark") ? "dark" : "light";
    if (shell) shell.setAttribute("data-pay-theme", clean);
    localStorage.setItem("pay_theme", clean);

    const lang = getLang();
    if (btn) {
      btn.textContent = (clean === "dark") ? "☀️" : "🌙";
      btn.title = (clean === "dark")
        ? ((lang === "ta") ? "ஒளி பயன்முறை" : "Light Mode")
        : ((lang === "ta") ? "இருண்ட பயன்முறை" : "Dark Mode");
    }
    if (announce) {
      speakText(
        `Switched to ${clean} high contrast theme.`,
        clean === "dark" ? "இருண்ட பயன்முறை இயக்கப்பட்டது." : "ஒளி பயன்முறை இயக்கப்பட்டது."
      );
    }
  }

  window.togglePayTheme = function () {
    const shell = document.getElementById("payShell");
    const cur = (shell && shell.getAttribute("data-pay-theme")) || "light";
    applyTheme(cur === "dark" ? "light" : "dark", true);
  };

  async function loadDashboardState() {
    try {
      const res = await fetch("/api/pay/state");
      const data = await res.json();
      if (data.success) {
        if (Array.isArray(data.contacts) && data.contacts.length > 0) {
          state.contacts = data.contacts;
        }
        state.transactions = data.recent_transactions || [];
        state.officialProviderConfigured = !!data.official_provider_configured;
        state.providerMode = data.provider_mode || "SANDBOX_DEMO";
      }
    } catch (e) {
      console.warn("[SmartPay] Using fallback contact state:", e);
    }
    renderContacts();
    renderTransactions();
    renderProviderBanner();
    renderBrailleGuide();
    applyQueryParams();
  }

  function applyQueryParams() {
    const params = new URLSearchParams(window.location.search);
    const contactQ = params.get("contact");
    const amountQ = params.get("amount");
    const qrQ = params.get("qr");

    if (contactQ) {
      window.smartPaySelectContactByName(contactQ, false);
    }
    if (amountQ) {
      window.smartPaySetAmount(amountQ, false);
    }
    if (qrQ === "1") {
      setTimeout(() => window.smartPayOpenQRScanner(true), 500);
    } else if (contactQ && amountQ) {
      const cName = state.selectedContact ? state.selectedContact.name : contactQ;
      speakText(
        `Recipient ${cName} selected, amount ${amountQ} rupees.`,
        `${cName} தேர்வு செய்யப்பட்டார், தொகை ${amountQ} ரூபாய்.`
      );
    } else if (contactQ) {
      const cName = state.selectedContact ? state.selectedContact.name : contactQ;
      speakText(
        `Recipient ${cName} selected. Please enter amount.`,
        `${cName} தேர்வு செய்யப்பட்டார். தொகையை உள்ளிடவும்.`
      );
    }
  }

  function renderProviderBanner() {
    // Minimal clean UI: no extra status chip in header
  }

  function renderContacts(filterText = "") {
    const grid = document.getElementById("contactsGrid");
    if (!grid) return;
    const lang = getLang();
    const q = (filterText || "").toLowerCase().trim();

    const filtered = state.contacts.filter((c) =>
      !q ||
      c.name.toLowerCase().includes(q) ||
      (c.name_ta && c.name_ta.includes(q)) ||
      c.phone.toLowerCase().includes(q) ||
      c.payment_id.toLowerCase().includes(q)
    );

    grid.innerHTML = "";
    filtered.forEach((c) => {
      const isSelected = state.selectedContact && state.selectedContact.id === c.id;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "contact-card" + (isSelected ? " selected" : "");
      btn.setAttribute("aria-pressed", isSelected ? "true" : "false");
      btn.setAttribute("aria-label", `Select ${c.name}, ${c.phone}`);
      btn.onclick = () => window.smartPaySelectContactById(c.id, true);

      const displayName = (lang === "ta" && c.name_ta) ? `${c.name} (${c.name_ta})` : c.name;
      const actionLabel = isSelected
        ? ((lang === "ta") ? "✓ தேர்வு" : "✓ Selected")
        : ((lang === "ta") ? "தேர்வு" : "Select");

      btn.innerHTML = `
        <div class="contact-avatar" style="background: ${c.color};">${c.initials}</div>
        <div class="contact-meta">
          <div class="contact-name">${displayName}</div>
          <div class="contact-phone">${c.phone}</div>
          <div class="contact-vpa">${c.payment_id}</div>
        </div>
        <span class="contact-select-pill">${actionLabel}</span>
      `;
      grid.appendChild(btn);
    });
  }

  window.filterContactsList = function (val) {
    renderContacts(val);
  };

  function updateSelectedRecipientSummary() {
    const box = document.getElementById("selectedRecipientDisplay");
    const lang = getLang();
    if (!box) return;
    if (!state.selectedContact) {
      box.innerHTML = (lang === "ta")
        ? `<span class="empty-rec">தொடர்பைத் தட்டவும் அல்லது QR ஸ்கேன் செய்க</span>`
        : `<span class="empty-rec">Tap a contact or scan QR</span>`;
      return;
    }
    const c = state.selectedContact;
    box.innerHTML = `
      <div class="sel-rec-row">
        <div class="contact-avatar sm" style="background:${c.color};">${c.initials}</div>
        <div>
          <div class="sel-rec-name">${c.name}</div>
          <div class="sel-rec-id">${c.payment_id} • ${c.phone}</div>
        </div>
      </div>
    `;
  }

  window.smartPaySelectContactById = function (contactId, announce = true) {
    const found = state.contacts.find((c) => c.id === contactId);
    if (!found) return false;
    state.selectedContact = { ...found };
    renderContacts(document.getElementById("contactSearchInput")?.value || "");
    updateSelectedRecipientSummary();
    setStatus("RECIPIENT_SELECTED", `Selected ${found.name} (${found.payment_id})`, `${found.name} தேர்வு செய்யப்பட்டார்`);
    if (announce) {
      speakText(
        `Recipient ${found.name} selected. Enter amount.`,
        `${found.name} தேர்வு செய்யப்பட்டார். தொகையை உள்ளிடவும்.`
      );
    }
    return true;
  };

  window.smartPaySelectContactByName = function (nameQuery, announce = true) {
    if (!nameQuery) return null;
    const q = nameQuery.toLowerCase().trim();
    const found = state.contacts.find((c) =>
      q.includes(c.name.toLowerCase()) ||
      (c.name_ta && nameQuery.includes(c.name_ta)) ||
      c.payment_id.toLowerCase() === q
    );
    if (found) {
      window.smartPaySelectContactById(found.id, announce);
      return found;
    }
    if (announce) {
      speakText(
        `Contact ${nameQuery} was not found in saved contacts.`,
        `${nameQuery} சேமித்த தொடர்புகளில் இல்லை.`
      );
    }
    return null;
  };

  window.smartPaySetAmount = function (val, announce = true) {
    const numeric = String(val || "").replace(/[^\d.]/g, "");
    const amtNum = parseFloat(numeric);
    if (!numeric || isNaN(amtNum) || amtNum <= 0) return false;
    const cleanVal = Number.isInteger(amtNum) ? String(amtNum) : amtNum.toFixed(2);
    state.amount = cleanVal;

    const inputEl = document.getElementById("payAmountInput");
    if (inputEl) inputEl.value = cleanVal;

    const presetEl = document.getElementById("payAmountPresetSelect");
    if (presetEl) {
      const hasOpt = Array.from(presetEl.options).some((o) => o.value === cleanVal);
      presetEl.value = hasOpt ? cleanVal : "";
    }

    document.querySelectorAll(".amt-chip").forEach((chip) => {
      chip.classList.toggle("active", chip.getAttribute("data-amt") === cleanVal);
    });

    const recName = state.selectedContact ? state.selectedContact.name : "selected recipient";
    setStatus("AMOUNT_SET", `Amount set to ₹${cleanVal} for ${recName}`, `${recName} - தொகை ₹${cleanVal}`);
    if (announce) {
      if (state.selectedContact) {
        speakText(
          `Amount set to ${cleanVal} rupees for ${state.selectedContact.name}. Ready to confirm.`,
          `${state.selectedContact.name} அவர்களுக்கு ${cleanVal} ரூபாய் அமைக்கப்பட்டது.`
        );
      } else {
        speakText(
          `Amount set to ${cleanVal} rupees. Please select a recipient.`,
          `தொகை ${cleanVal} ரூபாய் அமைக்கப்பட்டது. பெறுநரைத் தேர்வு செய்யவும்.`
        );
      }
    }
    return true;
  };

  window.onPayAmountInputChange = function (val) {
    const clean = String(val || "").replace(/[^\d.]/g, "");
    state.amount = clean;
    document.querySelectorAll(".amt-chip").forEach((chip) => {
      chip.classList.toggle("active", chip.getAttribute("data-amt") === clean);
    });
    const presetEl = document.getElementById("payAmountPresetSelect");
    if (presetEl) {
      const hasOpt = Array.from(presetEl.options).some((o) => o.value === clean);
      presetEl.value = hasOpt ? clean : "";
    }
  };

  window.smartPayPresetDropdownChange = function (val) {
    if (!val) return;
    state.joyNavMode = "amount";
    window.smartPaySetAmount(val, true);
  };

  window.setPaymentMethod = function (methodName) {
    state.method = methodName;
  };

  window.switchPayTab = function (tabName) {
    document.querySelectorAll(".pay-tab-btn").forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-tab") === tabName);
    });
    const sendSec = document.getElementById("tabSectionSend");
    const qrSec = document.getElementById("qrScannerSection");
    const txSec = document.getElementById("recentTxSection");
    const hwSec = document.getElementById("brailleKeypadSection");

    if (sendSec) sendSec.classList.toggle("active-tab", tabName === "send");
    if (qrSec) qrSec.classList.toggle("mobile-active", tabName === "qr");
    if (txSec) txSec.classList.toggle("mobile-active", tabName === "more");
    if (hwSec) hwSec.classList.toggle("mobile-active", tabName === "more");
  };

  window.switchRightTool = function (toolKey) {
    document.getElementById("dtoolQr")?.classList.toggle("active", toolKey === "qr");
    document.getElementById("dtoolTx")?.classList.toggle("active", toolKey === "tx");
    document.getElementById("dtoolHw")?.classList.toggle("active", toolKey === "hw");

    document.getElementById("qrScannerSection")?.classList.toggle("active", toolKey === "qr");
    document.getElementById("recentTxSection")?.classList.toggle("active", toolKey === "tx");
    document.getElementById("brailleKeypadSection")?.classList.toggle("active", toolKey === "hw");
  };

  // --- QR SCANNER (REUSING CameraManager) ---
  window.smartPayOpenQRScanner = async function (autoFocusSection = true) {
    window.switchPayTab("qr");
    window.switchRightTool("qr");
    const qrPanel = document.getElementById("qrScannerSection");
    if (qrPanel && autoFocusSection) {
      qrPanel.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
    if (!state.qrCameraMgr && typeof window.CameraManager === "function") {
      state.qrCameraMgr = new window.CameraManager("qrCameraFeed", "qrSnapshotCanvas");
    }
    if (state.qrCameraMgr) {
      const ok = await state.qrCameraMgr.startCamera();
      const captureBtn = document.getElementById("captureActionBtn");
      if (captureBtn) captureBtn.disabled = false;
      if (ok) {
        setStatus("QR_CAMERA_ACTIVE", "QR Camera Active. Align QR code and say Capture QR.", "QR கேமரா தயார். 'Capture QR' என்று சொல்லுங்க.");
        speakText(
          "QR camera opened. Hold QR code in front of the camera and say Capture.",
          "QR கேமரா திறக்கப்பட்டது. QR குறியீட்டை காட்டி 'Capture' என்று சொல்லுங்க."
        );
      } else {
        setStatus("QR_CAMERA_FALLBACK", "Camera unavailable. Use Upload QR Image or Sample QR test.", "கேமரா கிடைக்கவில்லை. படம் பதிவேற்றவும்.");
        speakText(
          "Live camera unavailable. You can upload a QR image or test with sample QR.",
          "கேமரா திறக்க முடியவில்லை. QR படத்தைப் பதிவேற்றலாம்."
        );
      }
    }
  };

  window.smartPayStopQRCamera = function () {
    if (state.qrCameraMgr) {
      state.qrCameraMgr.stopCamera();
      setStatus("READY", "QR camera stopped.", "QR கேமரா நிறுத்தப்பட்டது.");
    }
  };

  window.captureAndDecodeQR = async function () {
    if (state.isScanningQR) return;
    if (!state.qrCameraMgr || !state.qrCameraMgr.isStreaming) {
      const fileInput = document.getElementById("qrImageUploadInput");
      if (!state.qrCameraMgr) {
        await window.smartPayOpenQRScanner(false);
        return;
      }
      const started = await state.qrCameraMgr.startCamera();
      if (!started) {
        if (fileInput) fileInput.click();
        return;
      }
    }
    const base64 = state.qrCameraMgr.captureFrameBase64();
    if (!base64) {
      speakText("Unable to capture camera frame.", "கேமரா படம் எடுக்க முடியவில்லை.");
      return;
    }
    await submitQRImageForDecode(base64);
  };

  window.handleQRFileUpload = function (evt) {
    const file = evt.target.files && evt.target.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = async (e) => {
      if (state.qrCameraMgr) {
        state.qrCameraMgr.showCapturedImage(e.target.result);
      }
      await submitQRImageForDecode(e.target.result);
    };
    reader.readAsDataURL(file);
  };

  window.testSampleQRCode = async function () {
    const sampleQR = {
      detected: true,
      qr_type: "UPI_PAYMENT",
      recipient_name: "Kanna Supermart",
      payment_id: "kanna@smartpay",
      amount: 350,
      note: "Merchant QR Payment"
    };
    handleDecodedQRResult({
      ...sampleQR,
      en: "QR detected. Recipient: Kanna Supermart, amount 350 rupees.",
      ta: "QR கண்டறியப்பட்டது. பெறுநர்: Kanna Supermart, தொகை: 350 ரூபாய்."
    });
  };

  async function submitQRImageForDecode(base64Data) {
    state.isScanningQR = true;
    const statusText = document.getElementById("qrScanResultText");
    if (statusText) statusText.textContent = (getLang() === "ta") ? "QR குறியீடு படிக்கப்படுகிறது..." : "Decoding QR code...";

    try {
      const res = await fetch("/api/pay/decode-qr", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ image: base64Data, lang: getLang() })
      });
      const data = await res.json();
      handleDecodedQRResult(data);
    } catch (err) {
      console.error("[SmartPay QR Decode Error]:", err);
      speakText("Failed to decode QR image.", "QR குறியீட்டைப் படிக்க முடியவில்லை.");
    } finally {
      state.isScanningQR = false;
    }
  }

  function handleDecodedQRResult(data) {
    const card = document.getElementById("qrDecodedCard");
    const nameEl = document.getElementById("qrRecName");
    const idEl = document.getElementById("qrRecId");
    const amtEl = document.getElementById("qrRecAmt");
    const resultText = document.getElementById("qrScanResultText");

    if (data && data.detected) {
      state.scannedQR = data;
      if (card) card.style.display = "block";
      if (nameEl) nameEl.textContent = data.recipient_name || "Merchant";
      if (idEl) idEl.textContent = data.payment_id || "merchant@smartpay";
      if (amtEl) amtEl.textContent = data.amount ? `₹${data.amount}` : ((getLang() === "ta") ? "பயனர் உள்ளீடு" : "Enter Amount");
      if (resultText) resultText.textContent = (getLang() === "ta") ? "✅ QR விவரம் கண்டறியப்பட்டது" : "✅ QR Recipient Identified";

      setStatus("QR_IDENTIFIED", `QR Recipient: ${data.recipient_name}`, `QR பெறுநர்: ${data.recipient_name}`);
      speakText(data.en || data.speech_text, data.ta || data.speech_text);
    } else {
      state.scannedQR = null;
      if (card) card.style.display = "none";
      if (resultText) resultText.textContent = (getLang() === "ta") ? "⚠️ QR காணப்படவில்லை" : "⚠️ No QR detected in frame";
      setStatus("QR_NOT_FOUND", "No QR code detected.", "QR குறியீடு கண்டறியப்படவில்லை.");
      speakText(
        data?.en || "No clear QR code detected. Please try again.",
        data?.ta || "QR குறியீடு தெளிவாக இல்லை. மீண்டும் முயற்சிக்கவும்."
      );
    }
  }

  window.confirmScannedQRRecipient = function () {
    if (!state.scannedQR) return;
    const qr = state.scannedQR;
    state.selectedContact = {
      id: "qr-" + Date.now(),
      name: qr.recipient_name || "QR Recipient",
      name_ta: qr.recipient_name || "QR பெறுநர்",
      phone: "QR Verified",
      payment_id: qr.payment_id || "merchant@smartpay",
      initials: (qr.recipient_name || "QR").slice(0, 2).toUpperCase(),
      color: "#2563eb"
    };
    updateSelectedRecipientSummary();
    if (qr.amount) {
      window.smartPaySetAmount(qr.amount, false);
    }
    setStatus("RECIPIENT_CONFIRMED", `QR recipient confirmed: ${state.selectedContact.name}`, `QR பெறுநர் உறுதி: ${state.selectedContact.name}`);
    speakText(
      `Recipient ${state.selectedContact.name} confirmed. ${qr.amount ? "Amount set to " + qr.amount + " rupees." : "Say amount to continue."}`,
      `பெறுநர் ${state.selectedContact.name} உறுதிப்படுத்தப்பட்டார்.`
    );
  };

  window.readLastQRDetailsSpeech = function () {
    if (state.scannedQR) {
      speakText(
        `Scanned recipient ${state.scannedQR.recipient_name}, payment ID ${state.scannedQR.payment_id}.`,
        `ஸ்கேன் செய்த பெறுநர் ${state.scannedQR.recipient_name}, ஐடி ${state.scannedQR.payment_id}.`
      );
    } else {
      speakText("No QR details scanned yet. Say Scan QR to start.", "இன்னும் QR ஸ்கேன் செய்யப்படவில்லை.");
    }
  };

  // --- CONFIRMATION SCREEN & SECURITY WORKFLOW ---
  window.openPaymentConfirmation = async function (triggeredByVoice = false) {
    if (!state.selectedContact) {
      speakText(
        "Please select a contact or scan a QR code before confirming payment.",
        "பணம் செலுத்தும் முன் தொடர்பைத் தேர்வு செய்யவும் அல்லது QR ஸ்கேன் செய்யவும்."
      );
      return false;
    }
    const amt = document.getElementById("payAmountInput")?.value || state.amount;
    if (!amt || parseFloat(amt) <= 0) {
      speakText(
        "Please enter a payment amount first.",
        "முதலில் தொகையை உள்ளிடவும்."
      );
      return false;
    }

    try {
      const res = await fetch("/api/pay/prepare", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          recipient_name: state.selectedContact.name,
          payment_id: state.selectedContact.payment_id,
          amount: amt,
          method: state.method,
          lang: getLang()
        })
      });
      const data = await res.json();
      if (!data.success || !data.confirmation) {
        speakText(data.error || "Unable to prepare payment.", data.speech_text || "தவறு.");
        return false;
      }

      const conf = data.confirmation;
      state.pendingConfirmation = conf;

      document.getElementById("confRecipientName").textContent = conf.recipient_name;
      document.getElementById("confRecipientId").textContent = conf.payment_id;
      document.getElementById("confAmount").textContent = `₹${conf.amount}`;
      document.getElementById("confMethod").textContent = conf.method;
      document.getElementById("confSummaryText").textContent = conf.summary_text;

      const upiLink = document.getElementById("officialUpiLaunchLink");
      if (upiLink) {
        upiLink.href = conf.official_upi_uri;
      }

      const modal = document.getElementById("paymentConfirmModal");
      if (modal) {
        modal.style.display = "flex";
        document.getElementById("btnConfirmAuthorize")?.focus();
      }

      setStatus("AWAITING_PHYSICAL_CONFIRM", `Awaiting physical Confirm for ₹${conf.amount} to ${conf.recipient_name}`, `${conf.recipient_name} - உறுதிப்படுத்துதல் தேவை`);

      if (triggeredByVoice) {
        speakText(
          `${data.en} Voice commands never authorize money transfer automatically.`,
          `${data.ta} குரல் கட்டளையால் மட்டும் பணம் அனுப்பப்படாது.`
        );
      } else {
        speakText(data.en, data.ta);
      }
      return true;
    } catch (err) {
      console.error("[SmartPay Prepare Error]:", err);
      return false;
    }
  };

  window.authorizeConfirmedPayment = async function (sourceLabel = "UI_CONFIRM_BUTTON") {
    if (!state.pendingConfirmation) return;
    const conf = state.pendingConfirmation;

    try {
      const res = await fetch("/api/pay/confirm", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          recipient_name: conf.recipient_name,
          payment_id: conf.payment_id,
          amount: conf.amount,
          method: `${conf.method} (${sourceLabel})`,
          physical_confirmed: true,
          action: "confirm",
          lang: getLang()
        })
      });
      const data = await res.json();
      closeConfirmationModal();

      if (data.success && data.transaction) {
        state.transactions.unshift(data.transaction);
        renderTransactions();
        setStatus(
          data.status || "DEMO_SIMULATED",
          data.en || "Payment status updated.",
          data.ta || "பணம் செலுத்தும் நிலை புதுப்பிக்கப்பட்டது.",
          "success"
        );
        speakText(data.en, data.ta);
      } else {
        setStatus("FAILED", data.error || "Authorization failed.", "அனுமதி தோல்வி.", "error");
        speakText(data.error || "Payment authorization failed.", data.speech_text || "தோல்வி.");
      }
    } catch (err) {
      console.error("[SmartPay Confirm Error]:", err);
    }
  };

  window.cancelPendingPayment = async function () {
    const conf = state.pendingConfirmation || {
      recipient_name: state.selectedContact?.name || "Recipient",
      payment_id: state.selectedContact?.payment_id || "recipient@smartpay",
      amount: document.getElementById("payAmountInput")?.value || 0,
      method: state.method
    };

    try {
      const res = await fetch("/api/pay/confirm", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          recipient_name: conf.recipient_name,
          payment_id: conf.payment_id,
          amount: conf.amount,
          method: conf.method,
          physical_confirmed: true,
          action: "cancel",
          lang: getLang()
        })
      });
      const data = await res.json();
      if (data.transaction) {
        state.transactions.unshift(data.transaction);
        renderTransactions();
      }
      closeConfirmationModal();
      setStatus("CANCELLED", data.en || "Payment cancelled.", data.ta || "ரத்து செய்யப்பட்டது.", "cancelled");
      speakText(data.en || "Payment cancelled.", data.ta || "பணம் செலுத்தல் ரத்து செய்யப்பட்டது.");
    } catch (e) {
      closeConfirmationModal();
      setStatus("CANCELLED", "Payment cancelled.", "ரத்து செய்யப்பட்டது.", "cancelled");
      speakText("Payment cancelled.", "பணம் செலுத்தல் ரத்து செய்யப்பட்டது.");
    }
  };

  function closeConfirmationModal() {
    state.pendingConfirmation = null;
    const modal = document.getElementById("paymentConfirmModal");
    if (modal) modal.style.display = "none";
  }

  function renderTransactions() {
    const list = document.getElementById("recentTxList");
    if (!list) return;
    const lang = getLang();
    list.innerHTML = "";
    state.transactions.slice(0, 8).forEach((tx) => {
      const row = document.createElement("div");
      row.className = "tx-item";
      const badgeCls = tx.status === "CANCELLED" ? "cancelled" : "demo";
      const name = (lang === "ta" && tx.recipient_name_ta) ? tx.recipient_name_ta : tx.recipient_name;
      row.innerHTML = `
        <div>
          <div class="tx-title">${name} <span class="tx-id-sub">(${tx.payment_id})</span></div>
          <div class="tx-sub">${tx.method} • ${tx.timestamp}</div>
        </div>
        <div class="tx-right">
          <div class="tx-amt">₹${tx.amount}</div>
          <span class="tx-badge ${badgeCls}">${tx.status.replace(/_/g, " ")}</span>
        </div>
      `;
      list.appendChild(row);
    });
  }

  // --- BRAILLE ESP32-S3 KEYPAD ARCHITECTURE & CONTROLS ---
  function renderBrailleGuide() {
    const grid = document.getElementById("brailleDotsGrid");
    if (!grid) return;
    grid.innerHTML = "";
    BRAILLE_PATTERNS.forEach((b) => {
      const cell = document.createElement("div");
      cell.className = "braille-cell-card";
      cell.setAttribute("aria-label", `Braille Digit ${b.d}: ${b.dots}`);
      cell.innerHTML = `
        <span class="braille-glyph" aria-hidden="true">${b.pattern}</span>
        <span class="braille-num">${b.d}</span>
        <span class="braille-dots-lbl">${b.dots}</span>
      `;
      grid.appendChild(cell);
    });
  }

  window.connectBrailleKeypadBLE = async function () {
    const statusEl = document.getElementById("brailleConnStatus");
    if (!navigator.bluetooth) {
      if (statusEl) statusEl.textContent = "HID Keyboard Mode (Pair ESP32-S3 via OS Bluetooth)";
      speakText(
        "Web Bluetooth not available here. Pair ESP32-S3 as an OS Bluetooth HID keypad for direct provider PIN entry.",
        "சிஸ்டம் புளூடூத் வழியாக ESP32-S3 பிரெய்லி கீபேடை இணைக்கவும்."
      );
      return;
    }
    try {
      const device = await navigator.bluetooth.requestDevice({
        acceptAllDevices: true,
        optionalServices: ["human_interface_device", "battery_service"]
      });
      state.bleDeviceName = device.name || "ESP32-S3 Braille Keypad";
      if (statusEl) statusEl.textContent = `Connected: ${state.bleDeviceName}`;
      speakText(`Braille keypad ${state.bleDeviceName} connected.`, `பிரெய்லி கீபேட் இணைக்கப்பட்டது.`);
    } catch (err) {
      if (statusEl) statusEl.textContent = "OS HID Ready (Awaiting BLE Pairing)";
    }
  };

  window.triggerBrailleHardwareAction = function (action) {
    const feedback = document.getElementById("brailleFeedbackPill");
    if (action === "clear") {
      if (feedback) feedback.textContent = "Hardware Key: CLEAR (No PIN stored)";
      speakText("Clear key pressed.", "அழி பொத்தான் அழுத்தப்பட்டது.");
    } else if (action === "cancel") {
      if (feedback) feedback.textContent = "Hardware Key: CANCEL";
      window.cancelPendingPayment();
    } else if (action === "confirm") {
      if (feedback) feedback.textContent = "Hardware Key: PHYSICAL CONFIRM";
      if (state.pendingConfirmation) {
        window.authorizeConfirmedPayment("ESP32_S3_PHYSICAL_CONFIRM");
      } else {
        window.openPaymentConfirmation(false);
      }
    }
  };

  window.checkPaymentStatusSpeech = function () {
    const latest = state.transactions[0];
    const latestStrEn = latest
      ? ` Latest transaction: ${latest.amount} rupees to ${latest.recipient_name}, status ${latest.status.replace(/_/g, " ")}.`
      : "";
    const latestStrTa = latest
      ? ` சமீபத்திய பரிவர்த்தனை: ${latest.recipient_name} - ${latest.amount} ரூபாய், நிலை ${latest.status}.`
      : "";

    speakText(
      `Current payment status: ${state.lastStatusMessageEn}${latestStrEn}`,
      `தற்போதைய நிலை: ${state.lastStatusMessageTa}${latestStrTa}`
    );
  };

  // Expose Voice Bridge for speech.js
  window.smartPaymentVoiceAction = function (action, payload = {}) {
    if (action === "select_contact") {
      if (typeof window.switchPayTab === "function") window.switchPayTab("send");
      return window.smartPaySelectContactByName(payload.name || "", true);
    }
    if (action === "set_amount") {
      if (typeof window.switchPayTab === "function") window.switchPayTab("send");
      return window.smartPaySetAmount(payload.amount, true);
    }
    if (action === "select_and_amount") {
      if (typeof window.switchPayTab === "function") window.switchPayTab("send");
      const ok = window.smartPaySelectContactByName(payload.name || "", false);
      window.smartPaySetAmount(payload.amount, false);
      const who = ok ? ok.name : (payload.name || "recipient");
      speakText(
        `Selected ${who} and set amount to ${payload.amount} rupees. Say Confirm Payment or click Review and Pay.`,
        `${who} தேர்வு செய்யப்பட்டு ${payload.amount} ரூபாய் அமைக்கப்பட்டது. உறுதிப்படுத்த தயார்.`
      );
      return true;
    }
    if (action === "scan_qr") {
      return window.smartPayOpenQRScanner(true);
    }
    if (action === "capture_qr") {
      return window.captureAndDecodeQR();
    }
    if (action === "read_qr") {
      return window.readLastQRDetailsSpeech();
    }
    if (action === "confirm_payment") {
      if (state.pendingConfirmation) {
        speakText(
          `Confirmation open for ${state.pendingConfirmation.amount} rupees to ${state.pendingConfirmation.recipient_name}. Press your physical Confirm button or click Authorize Payment to continue.`,
          `${state.pendingConfirmation.recipient_name} அவர்களுக்கு ${state.pendingConfirmation.amount} ரூபாய் உறுதிப்படுத்தல் திரை திறந்துள்ளது. உறுதிப்படுத்து பொத்தானை அழுத்தவும்.`
        );
        return true;
      }
      return window.openPaymentConfirmation(true);
    }
    if (action === "cancel_payment") {
      return window.cancelPendingPayment();
    }
    if (action === "check_status") {
      return window.checkPaymentStatusSpeech();
    }
  };

  // Expose Joystick 2 & 4x3 Amount Keypad Bridge for Firebase RTDB (base.html)
  window.smartPaymentJoystickAction = function (action, payload = {}) {
    const presetEl = document.getElementById("payAmountPresetSelect");
    const modal = document.getElementById("paymentConfirmModal");
    const isModalOpen = modal && modal.style.display === "flex";

    if (action === "scan_qr") {
      if (state.isScanningQR) {
        return window.captureAndDecodeQR();
      }
      return window.smartPayOpenQRScanner(true);
    }

    if (action === "list_up" || action === "list_down") {
      const step = (action === "list_up") ? -1 : 1;

      if (state.joyNavMode === "amount" && presetEl) {
        const opts = Array.from(presetEl.options).filter((o) => o.value !== "");
        if (!opts.length) return false;
        if (state.joyAmountIndex < 0) {
          state.joyAmountIndex = step > 0 ? 0 : opts.length - 1;
        } else {
          state.joyAmountIndex = (state.joyAmountIndex + step + opts.length) % opts.length;
        }
        const chosen = opts[state.joyAmountIndex].value;
        presetEl.classList.add("joy-focus");
        presetEl.focus();
        window.smartPaySetAmount(chosen, false);
        speakText(`${chosen} rupees`, `${chosen} ரூபாய்`);
        return true;
      }

      // Contacts list navigation
      if (!state.contacts.length) return false;
      if (presetEl) presetEl.classList.remove("joy-focus");
      if (state.joyContactIndex < 0) {
        state.joyContactIndex = step > 0 ? 0 : state.contacts.length - 1;
      } else {
        state.joyContactIndex = (state.joyContactIndex + step + state.contacts.length) % state.contacts.length;
      }
      const contact = state.contacts[state.joyContactIndex];
      window.smartPaySelectContactById(contact.id, false);
      const selectedCard = document.querySelector(".contact-card.selected");
      if (selectedCard && selectedCard.scrollIntoView) {
        selectedCard.scrollIntoView({ block: "nearest", behavior: "smooth" });
      }
      speakText(`${contact.name}`, `${contact.name_ta || contact.name}`);
      return true;
    }

    if (action === "ok" || action === "enter") {
      if (isModalOpen) {
        return window.authorizeConfirmedPayment("PHYSICAL_ESP32_KEYPAD");
      }
      if (state.joyNavMode === "contacts") {
        if (!state.selectedContact && state.contacts.length) {
          state.joyContactIndex = 0;
          window.smartPaySelectContactById(state.contacts[0].id, false);
        }
        state.joyNavMode = "amount";
        if (presetEl) {
          presetEl.classList.add("joy-focus");
          presetEl.focus();
        }
        const who = state.selectedContact ? state.selectedContact.name : "Recipient";
        speakText(
          `${who} selected. Use list up or down to select Rupees amount.`,
          `${who} தேர்வு செய்யப்பட்டது. தொகையைத் தேர்ந்தெடுக்கவும்.`
        );
        return true;
      }
      if (presetEl) presetEl.classList.remove("joy-focus");
      return window.openPaymentConfirmation(true);
    }

    if (action === "amount_digit") {
      const d = String(payload.value || "").replace(/[^\d]/g, "").slice(0, 1);
      if (!d) return false;
      const cur = String(state.amount || "").replace(/[^\d]/g, "");
      const next = (cur + d).slice(0, 6);
      state.joyNavMode = "amount";
      return window.smartPaySetAmount(next, false);
    }

    if (action === "amount_clear") {
      const cur = String(state.amount || "");
      const next = cur.slice(0, -1);
      state.amount = next;
      const inputEl = document.getElementById("payAmountInput");
      if (inputEl) inputEl.value = next;
      if (presetEl) presetEl.value = "";
      document.querySelectorAll(".amt-chip").forEach((c) => c.classList.remove("active"));
      return true;
    }
  };

  // Hardware Physical Keys Listener (NEVER logs or touches PIN numeric keys!)
  document.addEventListener("keydown", (e) => {
    const modal = document.getElementById("paymentConfirmModal");
    if (!modal || modal.style.display !== "flex") return;

    if (e.key === "Escape") {
      e.preventDefault();
      window.cancelPendingPayment();
    } else if (e.key === "Enter" && document.activeElement && document.activeElement.id === "btnConfirmAuthorize") {
      e.preventDefault();
      window.authorizeConfirmedPayment("PHYSICAL_HID_ENTER");
    }
  });

  window.addEventListener("languagechange", () => {
    renderContacts(document.getElementById("contactSearchInput")?.value || "");
    renderTransactions();
    renderProviderBanner();
    updateSelectedRecipientSummary();
    const curTheme = document.getElementById("payShell")?.getAttribute("data-pay-theme") || "light";
    applyTheme(curTheme, false);
  });

  document.addEventListener("DOMContentLoaded", () => {
    initTheme();
    loadDashboardState();
    setTimeout(() => {
      if (window.voiceAssistant && !new URLSearchParams(window.location.search).get("contact") && !new URLSearchParams(window.location.search).get("amount")) {
        speakText(
          "Payment page ready.",
          "பேமெண்ட் பக்கம் தயார்."
        );
      }
    }, 550);
  });
})();
