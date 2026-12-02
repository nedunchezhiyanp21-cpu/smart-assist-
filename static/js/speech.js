/**
 * Accessible Multilingual Neural Voice Assistant
 * Primary Voice: High-fidelity Natural English Neural Voice (en-IN / en-US)
 * Supports: Speech synthesis playback, voice navigation commands, instant audio cache.
 */

class VoiceAssistant {
  constructor() {
    this.audioContext = null;
    this.currentAudio = null;
    this.currentRequestId = 0;
    this.currentFetchController = null;
    this.audioCache = new Map();
    this.recognition = null;
    this.isListening = false;
    this.autoRestartListening = true;
    this.isSpeaking = false;
    this.speakingSafetyTimer = null;
    this.wakeWordArmed = false;
    this.wakeWordTimer = null;
    this.lastWakeTriggerTime = 0;
    this.pillTimer = null;
    this.lastSpokenPrompt = "";
    this.unmuteTimer = null;
    // Default initial language is strictly English ('en') on start; switches to Tamil only when requested!
    this.currentLanguage = localStorage.getItem('app_language') || 'en';
    window.currentAppLang = this.currentLanguage;

    // Continuous Silent Mic Stream (Eliminates Android 2s drop & OS beeps)
    this.micStream = null;
    this.micAudioContext = null;
    this.micSource = null;
    this.micProcessor = null;
    this.micStreamActive = false;
    this.micStreamStarting = false;
    this.isAndroid = /Android/i.test(navigator.userAgent);

    this.initAudioContext();

    // Initialize Web Speech Recognition across all platforms (Android, iOS, Desktop)
    this.initSpeechRecognition();
    this.initKeepAliveWatchdog();
  }

  // Mutes speech state cleanly during audio playback without destroying mic connection
  muteListeningForSpeech() {
    this.isSpeaking = true;
    if (this.speakingSafetyTimer) clearTimeout(this.speakingSafetyTimer);
    this.speakingSafetyTimer = setTimeout(() => {
      this.onSpeechPlaybackEnded();
    }, 8000);
    const indicator = document.getElementById('voiceIndicator');
    if (indicator) indicator.classList.add('voice-speaking-indicator');
  }

  // Gracefully wraps up speech playback with 200ms buffer
  onSpeechPlaybackEnded() {
    this.currentAudio = null;
    this.lastSpeechEndTime = Date.now();
    if (this.speakingSafetyTimer) clearTimeout(this.speakingSafetyTimer);
    const indicator = document.getElementById('voiceIndicator');
    if (indicator) indicator.classList.remove('voice-speaking-indicator');

    if (this.unmuteTimer) clearTimeout(this.unmuteTimer);
    this.unmuteTimer = setTimeout(() => {
      this.isSpeaking = false;
      this.lastSpokenPrompt = "";
    }, 200);
  }

  // Self-Echo Cancellation Filter: detects and drops assistant's own spoken words
  isSelfEcho(heardText) {
    if (!heardText) return false;
    const cleanHeard = heardText.toLowerCase().replace(/[.,/#!$%^&*;:{}=\-_`~()?]/g, "").trim();
    if (!cleanHeard) return false;

    // NEVER drop action commands as echo!
    if (
      cleanHeard.includes('sos') || 
      cleanHeard.includes('emergency') || 
      cleanHeard.includes('help') ||
      cleanHeard.includes('currency') || 
      cleanHeard.includes('bill') || 
      cleanHeard.includes('object') || 
      cleanHeard.includes('location') || 
      cleanHeard.includes('open') ||
      cleanHeard.includes('scan') ||
      cleanHeard.includes('home') ||
      cleanHeard.includes('screen') ||
      cleanHeard.includes('எஸ்ஓஎஸ்') ||
      cleanHeard.includes('அவசர') ||
      cleanHeard.includes('பணம்') ||
      cleanHeard.includes('ரூபாய்') ||
      cleanHeard.includes('பில்') ||
      cleanHeard.includes('பொருள்') ||
      cleanHeard.includes('முகப்பு')
    ) {
      return false;
    }

    // Echo can ONLY occur if assistant speaker is currently playing or stopped < 600ms ago
    const now = Date.now();
    const isActivelySpeaking = this.isSpeaking || (this.currentAudio && !this.currentAudio.paused) || (window.speechSynthesis && window.speechSynthesis.speaking);
    if (!isActivelySpeaking && (now - (this.lastSpeechEndTime || 0) > 600)) {
      return false; // Silent speaker: cannot physically be an acoustic echo!
    }

    // If speaker was talking, check if heard speech matches the current prompt verbatim
    if (this.lastSpokenPrompt) {
      const cleanPrompt = this.lastSpokenPrompt.toLowerCase().replace(/[.,/#!$%^&*;:{}=\-_`~()?]/g, "").trim();
      if (cleanPrompt === cleanHeard || (cleanHeard.length > 8 && cleanPrompt.includes(cleanHeard))) {
        return true;
      }
    }

    return false;
  }

  setSpeakingState(speaking) {
    if (speaking) this.muteListeningForSpeech();
    else this.onSpeechPlaybackEnded();
  }

  initKeepAliveWatchdog() {
    // Keep-Alive Watchdog: Gentle 5-second check, never loops or spams Android speech
    setInterval(() => {
      if (this.autoRestartListening && !this.isListening && !this.isSpeaking) {
        this.safeStartRecognition();
      }
    }, 5000);
  }

  safeStartRecognition() {
    if (!this.autoRestartListening || this.isListening || this.isSpeaking) return;
    try {
      if (this.recognition) {
        this.recognition.start();
      }
    } catch (e) {
      this.rebootRecognition();
    }
  }

  rebootRecognition() {
    if (!this.autoRestartListening || this.isSpeaking) return;
    try {
      if (this.recognition) {
        this.recognition.onstart = null;
        this.recognition.onresult = null;
        this.recognition.onerror = null;
        this.recognition.onend = null;
        try { this.recognition.abort(); } catch (e) {}
      }
    } catch (e) {}
    this.initSpeechRecognition();
    try {
      this.recognition.start();
    } catch (e) {}
  }

  unlockAudio() {
    try {
      if (!this.audioContext) this.initAudioContext();
      if (this.audioContext && this.audioContext.state === 'suspended') {
        this.audioContext.resume().catch(() => {});
      }
      if (this.micAudioContext && this.micAudioContext.state === 'suspended') {
        this.micAudioContext.resume().catch(() => {});
      }
    } catch (e) {}
  }

  // =========================================================================
  // CONTINUOUS SILENT MIC STREAM (Zero OS Beeps, Zero 2-Second Timeouts)
  // =========================================================================
  async initContinuousMicStream() {
    if (this.micStreamActive || this.micStreamStarting) return;
    this.micStreamStarting = true;

    try {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        this.micStreamStarting = false;
        return;
      }

      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true
        }
      });

      this.micStream = stream;
      this.micStreamActive = true;
      this.micStreamStarting = false;
      this.isListening = true;
      this.updateStatusBadge("🎙️ <b>Su Zai Zai Always Active</b>");
      console.log("🎙️ [Continuous Silent Mic]: Started permanently.");

      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      this.micAudioContext = new AudioCtx();
      if (this.micAudioContext.state === 'suspended') {
        this.micAudioContext.resume().catch(() => {});
      }

      this.micSource = this.micAudioContext.createMediaStreamSource(stream);
      // ScriptProcessor buffer of 2048 (~46ms chunks)
      this.micProcessor = this.micAudioContext.createScriptProcessor(2048, 1, 1);

      let isRecording = false;
      let recordedChunks = [];
      let silenceFrames = 0;
      let speechFrames = 0;
      const SILENCE_THRESHOLD = 0.009; // Sensitive to mobile and desktop speech
      const REQUIRED_SPEECH_FRAMES = 2; // ~90ms confirmation of speech
      const REQUIRED_SILENCE_FRAMES = 12; // ~500ms pause to seal sentence

      this.micProcessor.onaudioprocess = (e) => {
        if (!this.autoRestartListening) return;

        // Skip recording while assistant is speaking (Acoustic Echo Cancellation)
        if (this.isSpeaking) {
          if (isRecording) {
            isRecording = false;
            recordedChunks = [];
            silenceFrames = 0;
            speechFrames = 0;
          }
          return;
        }

        const input = e.inputBuffer.getChannelData(0);
        let sum = 0;
        for (let i = 0; i < input.length; i++) {
          sum += input[i] * input[i];
        }
        const rms = Math.sqrt(sum / input.length);

        if (rms > SILENCE_THRESHOLD) {
          speechFrames++;
          silenceFrames = 0;

          if (speechFrames >= REQUIRED_SPEECH_FRAMES && !isRecording) {
            isRecording = true;
            this.updateStatusBadge("⚡ <b>Listening...</b>", true);
            this.showLiveVoiceFeedback("⚡ Listening...");
          }

          if (isRecording) {
            recordedChunks.push(new Float32Array(input));
          }
        } else if (isRecording) {
          recordedChunks.push(new Float32Array(input));
          silenceFrames++;

          if (silenceFrames >= REQUIRED_SILENCE_FRAMES) {
            isRecording = false;
            speechFrames = 0;
            silenceFrames = 0;
            this.updateStatusBadge();

            const chunksToSend = recordedChunks;
            recordedChunks = [];

            const totalLen = chunksToSend.reduce((acc, c) => acc + c.length, 0);
            const durationSec = totalLen / this.micAudioContext.sampleRate;

            if (durationSec >= 0.4 && durationSec <= 10.0) {
              this.sendRecordedAudioToSTT(chunksToSend, this.micAudioContext.sampleRate);
            }
          }
        } else {
          speechFrames = 0;
        }
      };

      this.micSource.connect(this.micProcessor);

      // Silent gain node to keep processor ticking continuously without audio feedback loop
      const silentGain = this.micAudioContext.createGain();
      silentGain.gain.value = 0;
      this.micProcessor.connect(silentGain);
      silentGain.connect(this.micAudioContext.destination);

    } catch (err) {
      this.micStreamStarting = false;
      console.warn("Could not start continuous silent mic:", err);
      if (!this.recognition && !this.isAndroid) this.initSpeechRecognition();
    }
  }

  downsampleBuffer(buffer, inputSampleRate, outputSampleRate = 16000) {
    if (inputSampleRate === outputSampleRate) return buffer;
    const sampleRateRatio = inputSampleRate / outputSampleRate;
    const newLength = Math.round(buffer.length / sampleRateRatio);
    const result = new Float32Array(newLength);
    let offsetResult = 0;
    let offsetBuffer = 0;
    while (offsetResult < result.length) {
      const nextOffsetBuffer = Math.round((offsetResult + 1) * sampleRateRatio);
      let accum = 0, count = 0;
      for (let i = offsetBuffer; i < nextOffsetBuffer && i < buffer.length; i++) {
        accum += buffer[i];
        count++;
      }
      result[offsetResult] = count > 0 ? accum / count : 0;
      offsetResult++;
      offsetBuffer = nextOffsetBuffer;
    }
    return result;
  }

  encodeWAV(samples, sampleRate = 16000) {
    const buffer = new ArrayBuffer(44 + samples.length * 2);
    const view = new DataView(buffer);

    function writeStr(offset, str) {
      for (let i = 0; i < str.length; i++) {
        view.setUint8(offset + i, str.charCodeAt(i));
      }
    }

    writeStr(0, 'RIFF');
    view.setUint32(4, 36 + samples.length * 2, true);
    writeStr(8, 'WAVE');
    writeStr(12, 'fmt ');
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true); // PCM format
    view.setUint16(22, 1, true); // Mono channel
    view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * 2, true); // Byte rate
    view.setUint16(32, 2, true); // Block align
    view.setUint16(34, 16, true); // 16 bits per sample
    writeStr(36, 'data');
    view.setUint32(40, samples.length * 2, true);

    let offset = 44;
    for (let i = 0; i < samples.length; i++, offset += 2) {
      let s = Math.max(-1, Math.min(1, samples[i]));
      view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7FFF, true);
    }

    return new Blob([buffer], { type: 'audio/wav' });
  }

  async sendRecordedAudioToSTT(chunks, sampleRate) {
    try {
      this.showLiveVoiceFeedback("⏳ Recognizing...");
      const totalLen = chunks.reduce((acc, c) => acc + c.length, 0);
      const merged = new Float32Array(totalLen);
      let offset = 0;
      for (const c of chunks) {
        merged.set(c, offset);
        offset += c.length;
      }

      const downsampled = this.downsampleBuffer(merged, sampleRate, 16000);
      const wavBlob = this.encodeWAV(downsampled, 16000);

      const curLang = this.currentLanguage || 'en';
      const response = await fetch('/api/stt?lang=' + curLang, {
        method: 'POST',
        headers: { 'Content-Type': 'audio/wav' },
        body: wavBlob
      });

      const data = await response.json();
      if (data.success && data.text && data.text.trim().length > 0) {
        console.log("🎙️ [Continuous Mic Recognized]:", data.text, "Lang:", data.lang, "Normalized:", data.normalized);
        const combined = (data.normalized && data.normalized.length > 0)
          ? (data.text + " " + data.normalized)
          : data.text;
        this.handleLiveVoiceStream(combined, true, data.text);
      } else {
        const pill = document.getElementById('voiceLiveFeedbackPill');
        if (pill) pill.classList.remove('visible');
      }
    } catch (err) {
      console.warn("STT fetch failed:", err);
    }
  }

  initAudioContext() {
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (AudioCtx) {
        this.audioContext = new AudioCtx();
      }
    } catch (e) {
      console.warn("Web Audio API not supported:", e);
    }
  }

  // Silent - eliminates unwanted oscillator beeps and click sounds
  playBeep() {}

  // Instantly halts any currently playing voice or pending network stream without unmuting
  stopAudioOnly() {
    if (this.currentFetchController) {
      try {
        this.currentFetchController.abort();
      } catch (e) {}
      this.currentFetchController = null;
    }

    if (this.currentAudio) {
      try {
        this.currentAudio.pause();
        this.currentAudio.currentTime = 0;
      } catch (e) {}
      this.currentAudio = null;
    }

    if (window.speechSynthesis) {
      try {
        window.speechSynthesis.cancel();
      } catch (e) {}
    }

    const indicator = document.getElementById('voiceIndicator');
    if (indicator) indicator.classList.remove('voice-speaking-indicator');
  }

  // Full stop: kills active audio and resets speaking state
  stopAudio() {
    this.currentRequestId++;
    this.stopAudioOnly();
    this.isSpeaking = false;
    this.lastSpokenPrompt = "";
    if (this.speakingSafetyTimer) clearTimeout(this.speakingSafetyTimer);
  }

  // Live voice feedback: updates header status cleanly with zero screen clutter
  showLiveVoiceFeedback(text, isArmed = false) {
    this.updateStatusBadge(text, isArmed);
    const oldPill = document.getElementById('voiceLiveFeedbackPill');
    if (oldPill) oldPill.remove();
  }

  // Silent - eliminates unwanted wake-word chime oscillator sounds
  playWakeChime() {}

  // Update header badge and dot indicator with current status
  updateStatusBadge(customText = null, isArmed = false) {
    const badge = document.getElementById('wakeWordStatus');
    const indicator = document.getElementById('voiceIndicator');
    if (!badge && !indicator) return;

    if (customText) {
      if (badge) {
        badge.innerHTML = customText;
        if (isArmed) badge.classList.add('wake-active');
        else badge.classList.remove('wake-active');
      }
      return;
    }

    const curLang = this.currentLanguage || 'en';
    const langLabel = (curLang === 'ta') ? "தமிழ்" : "English";

    if (this.wakeWordArmed) {
      if (badge) {
        badge.innerHTML = `⚡ <b>Listening (${langLabel})</b>`;
        badge.classList.add('wake-active');
      }
      if (indicator) indicator.classList.add('speaking');
    } else if (this.isListening) {
      if (badge) {
        badge.innerHTML = `🎙️ <b>${langLabel}</b>`;
        badge.classList.remove('wake-active');
      }
      if (indicator) {
        indicator.classList.remove('speaking');
        indicator.style.background = "#10b981";
      }
    } else {
      if (badge) {
        badge.innerHTML = `🎙️ <b>${langLabel}</b>`;
        badge.classList.remove('wake-active');
      }
      if (indicator) {
        indicator.classList.remove('speaking');
        indicator.style.background = "#f59e0b";
      }
    }
  }

  // Arms wake word for active listening window (e.g. 8 seconds)
  armWakeWord(durationMs = 8000) {
    this.wakeWordArmed = true;
    this.playWakeChime();
    this.updateStatusBadge();
    if (this.wakeWordTimer) clearTimeout(this.wakeWordTimer);
    this.wakeWordTimer = setTimeout(() => {
      this.wakeWordArmed = false;
      this.updateStatusBadge();
    }, durationMs);
  }

  disarmWakeWord() {
    this.wakeWordArmed = false;
    if (this.wakeWordTimer) clearTimeout(this.wakeWordTimer);
    this.updateStatusBadge();
  }

  // Preloads an array of voice prompts into browser cache for zero-latency instant response
  async preloadPrompts(promptList) {
    if (!Array.isArray(promptList)) return;
    for (const text of promptList) {
      if (!text || this.audioCache.has(text)) continue;
      try {
        const response = await fetch('/api/tts', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text: text, lang: 'en' })
        });
        if (response.ok) {
          const blob = await response.blob();
          const blobUrl = URL.createObjectURL(blob);
          this.audioCache.set(text, blobUrl);
        }
      } catch (e) {
        // Background prefetch error - ignore safely
      }
    }
  }

  // Speaks using high-fidelity natural Neural Voice (Supports English, Tamil, Hindi)
  async speak(text, forcedLang = null) {
    if (!text || text.trim() === '') return;

    // Suppress redundant page ready voice if user navigated via voice command
    if (sessionStorage.getItem('voice_navigated') === '1') {
      const lower = text.toLowerCase();
      if (lower.includes('தயார்') || lower.includes('ready')) {
        sessionStorage.removeItem('voice_navigated');
        console.log("[Su Zai Zai] Redundant page ready announcement suppressed.");
        return;
      }
    }

    // 1. Immediately halt any currently playing audio or pending request
    this.stopAudioOnly();

    const requestId = ++this.currentRequestId;
    this.lastSpokenPrompt = text.toLowerCase().trim();
    this.isSpeaking = true;

    if (this.speakingSafetyTimer) clearTimeout(this.speakingSafetyTimer);
    this.speakingSafetyTimer = setTimeout(() => {
      this.onSpeechPlaybackEnded();
    }, 8000);

    let lang = forcedLang;
    if (!lang) {
      lang = /[\u0B80-\u0BFF]/.test(text) ? 'ta' : (window.currentAppLang || 'en');
    }

    const indicator = document.getElementById('voiceIndicator');
    if (indicator) indicator.classList.add('voice-speaking-indicator');

    // 2. Fast-Path: If already cached in browser memory, play immediately
    if (this.audioCache.has(text)) {
      const blobUrl = this.audioCache.get(text);
      if (this.currentRequestId === requestId) {
        this.playAudioBlob(blobUrl, indicator, requestId, text, lang);
      }
      return;
    }

    // 3. Slow-Path: Fetch from server cache (backed by disk cache)
    const controller = new AbortController();
    this.currentFetchController = controller;

    try {
      const response = await fetch('/api/tts', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: text, lang: lang }),
        signal: controller.signal
      });

      if (this.currentRequestId !== requestId) {
        return;
      }

      if (!response.ok) throw new Error("TTS generation failed");

      const blob = await response.blob();
      const blobUrl = URL.createObjectURL(blob);
      this.audioCache.set(text, blobUrl);

      if (this.currentRequestId === requestId) {
        this.playAudioBlob(blobUrl, indicator, requestId, text, lang);
      }
    } catch (err) {
      if (err.name === 'AbortError') return;
      if (this.currentRequestId !== requestId) return;
      console.warn("Server TTS fallback to browser synthesis:", err);
      this.fallbackSpeechSynthesis(text, lang);
    }
  }

  playAudioBlob(blobUrl, indicator, requestId, text = "", lang = "en") {
    if (this.currentRequestId !== requestId) return;
    this.stopAudioOnly();

    const audio = new Audio(blobUrl);
    this.currentAudio = audio;

    audio.onended = () => {
      if (this.currentAudio === audio) {
        this.onSpeechPlaybackEnded();
      }
    };
    audio.onerror = () => {
      if (this.currentAudio === audio) {
        this.fallbackSpeechSynthesis(text, lang);
      }
    };

    const playPromise = audio.play();
    if (playPromise !== undefined) {
      playPromise.catch(e => {
        console.warn("HTML5 Audio play prevented, falling back to SpeechSynthesis:", e);
        if (this.currentAudio === audio) {
          this.fallbackSpeechSynthesis(text, lang);
        }
      });
    }
  }

  fallbackSpeechSynthesis(text, lang) {
    if (!window.speechSynthesis || !text) {
      this.onSpeechPlaybackEnded();
      return;
    }
    try {
      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.lang = (lang === 'ta') ? 'ta-IN' : 'en-US';
      utterance.rate = 1.0;
      utterance.onend = () => this.onSpeechPlaybackEnded();
      utterance.onerror = () => this.onSpeechPlaybackEnded();
      window.speechSynthesis.speak(utterance);
    } catch (err) {
      this.onSpeechPlaybackEnded();
    }
  }

  initSpeechRecognition() {
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) {
      console.warn("[Su Zai Zai] SpeechRecognition not supported in this browser.");
      const badge = document.getElementById('wakeWordStatus');
      if (badge) badge.innerHTML = "🎙️ <b>Voice Unsupported</b>";
      return;
    }

    this.recognition = new SpeechRec();
    this.recognition.continuous = true;
    this.recognition.interimResults = true; // INSTANT ZERO-LATENCY RESULTS
    this.recognition.lang = 'en-IN';

    this.recognition.onstart = () => {
      this.isListening = true;
      this.updateStatusBadge();
      console.log("[Su Zai Zai] Continuous listening stream ACTIVE.");
    };

    this.recognition.onresult = (event) => {
      for (let i = event.resultIndex; i < event.results.length; ++i) {
        const transcript = event.results[i][0].transcript.toLowerCase().trim();
        const isFinal = event.results[i].isFinal;
        this.handleLiveVoiceStream(transcript, isFinal);
      }
    };

    this.recognition.onerror = (event) => {
      // Normal silent Web Speech conditions - never loop or crash
      if (event.error === 'no-speech' || event.error === 'aborted') {
        return;
      }
      console.warn("[Su Zai Zai Speech Error]:", event.error);
      if (event.error === 'not-allowed') {
        this.autoRestartListening = false;
        this.updateStatusBadge("🎙️ <b>Click Mic to Allow</b>");
      }
    };

    this.recognition.onend = () => {
      this.isListening = false;
      this.updateStatusBadge();
      // Graceful restart: settle browser audio pipeline before restarting without clicks
      if (this.autoRestartListening) {
        if (this.restartTimer) clearTimeout(this.restartTimer);
        this.restartTimer = setTimeout(() => {
          if (this.autoRestartListening && !this.isListening) {
            this.safeStartRecognition();
          }
        }, 500);
      }
    };
  }

  startListening() {
    this.autoRestartListening = true;
    this.unlockAudio();
    if (!this.micStreamActive) {
      this.initContinuousMicStream();
    }
    if (this.recognition) {
      if (this.isListening) return;
      try {
        this.recognition.start();
        this.isListening = true;
      } catch (e) {}
    }
  }

  stopListening() {
    this.autoRestartListening = false;
    if (this.recognition) {
      try {
        this.recognition.stop();
      } catch (e) {}
    }
    this.isListening = false;
    this.updateStatusBadge();
  }

  toggleListening() {
    this.unlockAudio();
    this.startListening();
    this.armWakeWord(10000);
    this.showLiveVoiceFeedback("⚡ Listening for command...", true);
  }

  // Broadest phonetic matcher for "Hey Zaizai" / "Zaizai" / "Su Zai Zai" (English + Tamil)
  parseWakeWord(rawText) {
    const text = rawText.toLowerCase().trim();

    // Check Tamil script wake words
    const tamilWakeWords = ["ஜை ஜை", "ஜைஜை", "சாய் சாய்", "சாய்சாய்", "சை சை", "சைசை", "ஸை ஸை", "ஸைஸை", "ஜியா ஜை", "சியா சாய்", "சு ஜை ஜை"];
    for (const tw of tamilWakeWords) {
      if (text.includes(tw)) {
        return {
          matched: true,
          command: text.replace(new RegExp(tw, 'g'), '').trim()
        };
      }
    }

    const wakeRegex = /(?:hey|hai|hi|ay|oye|ha)?\s*(?:su|so|soo)?\s*(?:zai\s*zai|zaizai|sai\s*sai|saisai|zay\s*zay|say\s*say|sci\s*sci|scifi|sci-fi|jaise|jaisi|jai\s*jai|jaijai|ji\s*ji|size|side|shy\s*shy|chai\s*chai|tai\s*tai|zaza|zy\s*zy|zae\s*zae|bye\s*bye|zia\s*zai|zia\s*zia)\b/i;

    const match = text.match(wakeRegex);
    if (match) {
      const remainingCommand = text.slice(match.index + match[0].length).trim();
      return {
        matched: true,
        command: remainingCommand
      };
    }

    if (text.includes('zaizai') || text.includes('zai zai') || text.includes('sai sai') || text.includes('saisai') || text.includes('jaizai') || text.includes('zia zai')) {
      return {
        matched: true,
        command: text.replace(/zaizai|zai\s*zai|sai\s*sai|saisai|jaizai|zia\s*zai/gi, '').trim()
      };
    }

    return {
      matched: false,
      command: text
    };
  }

  isDirectActionCommand(text) {
    if (!text) return false;
    const t = text.toLowerCase().trim();

    // 1. SOS / Emergency
    if (
      t.includes('sos') || 
      t.includes('emergency') || 
      t.includes('help') ||
      t.includes('எஸ்ஓஎஸ்') || 
      t.includes('எஸ் ஓ எஸ்') || 
      t.includes('சோஸ்') ||
      t.includes('அவசர') || 
      t.includes('எமர்ஜென்சி') ||
      t.includes('காப்பாத்து') ||
      t.includes('kapaathu')
    ) return true;

    // 2. Currency
    if (
      t.includes('currency') || 
      t.includes('money') || 
      t.includes('panam') || 
      t.includes('rooba') ||
      t.includes('cash') ||
      t.includes('ரூபாய்') || 
      t.includes('நோட்டு') || 
      t.includes('பணம்') || 
      t.includes('கரன்சி')
    ) return true;

    // 3. Scan / Photo / Read / Capture Object
    if (
      t.includes('scan') ||
      t.includes('capture') ||
      t.includes('capture object') ||
      t.includes('photo edu') ||
      t.includes('take photo') ||
      t.includes('read note') ||
      t.includes('read bill') ||
      t.includes('bill padi') ||
      t.includes('padi') ||
      t.includes('படி') ||
      t.includes('ஸ்கேன்') ||
      t.includes('படம்')
    ) return true;

    // 4. Screening / Fake note
    if (
      t.includes('screening') ||
      t.includes('fake note') ||
      t.includes('fake') ||
      t.includes('suspicious') ||
      t.includes('poi note') ||
      t.includes('போலி') ||
      t.includes('ஸ்கிரீனிங்') ||
      t.includes('சோதனை')
    ) return true;

    // 5. Objects
    if (
      t.includes('object') ||
      t.includes('porul') ||
      t.includes('item') ||
      t.includes('பொருள்') ||
      t.includes('ஆப்ஜெக்ட்')
    ) return true;

    // 6. Bills
    if (
      t.includes('bill') ||
      t.includes('receipt') ||
      t.includes('invoice') ||
      t.includes('பில்') ||
      t.includes('ரசீது')
    ) return true;

    // 7. Location
    if (
      t.includes('location') ||
      t.includes('where am i') ||
      t.includes('enga irukken') ||
      t.includes('address') ||
      t.includes('இருப்பிடம்') ||
      t.includes('லொகேஷன்') ||
      t.includes('முகவரி') ||
      t.includes('எங்கே')
    ) return true;

    // 8. Home
    if (
      t.includes('home') ||
      t.includes('main page') ||
      t.includes('veedu') ||
      t.includes('முகப்பு') ||
      t.includes('ஹோம்') ||
      t.includes('வீடு')
    ) return true;

    // 9. Language Switch Commands ("speak english", "speak tamil", "english", "tamil")
    if (
      t.includes('speak english') ||
      t.includes('speak tamil') ||
      t.includes('change to english') ||
      t.includes('change to tamil') ||
      t.includes('switch to english') ||
      t.includes('switch to tamil') ||
      t.includes('english ku') ||
      t.includes('tamil ku') ||
      t.includes('english') ||
      t.includes('tamil') ||
      t.includes('தமிழ்') ||
      t.includes('ஆங்கிலம்')
    ) return true;

    return false;
  }

  handleLiveVoiceStream(rawText, isFinal, displayText = null) {
    if (!rawText || rawText.trim().length === 0) return;
    const text = rawText.toLowerCase().trim();
    const displayStr = (displayText && displayText.trim().length > 0) ? displayText.trim() : rawText.trim();

    // 0. ACOUSTIC ECHO SUPPRESSION: Discard assistant's own voice playback immediately
    if (this.isSelfEcho(text)) {
      console.log("🛡️ [Su Zai Zai Self-Echo Suppressed]:", text);
      return;
    }

    // 1. INSTANT BARGE-IN: If page ready voice or assistant voice was currently speaking and user speaks,
    // INSTANTLY CUT OFF THE SPEAKER AUDIO! Do not let it merge with user command!
    if (this.isSpeaking || this.currentAudio || (window.speechSynthesis && window.speechSynthesis.speaking)) {
      this.stopAudio();
    }

    // Show live transcript to user on screen in their EXACT spoken language!
    this.showLiveVoiceFeedback("🎙️ " + displayStr);

    const now = Date.now();
    const parsed = this.parseWakeWord(text);

    // 1. WAKE-WORD DETECTED IN REAL-TIME STREAM
    if (parsed.matched) {
      if (now - this.lastWakeTriggerTime < 800) return;
      this.lastWakeTriggerTime = now;
      this.stopAudio(); // Barge-in

      console.log("⚡ [Su Zai Zai Wake-Word Fired!]:", text);

      if (parsed.command && parsed.command.length > 2) {
        // User spoke full command in single breath: "Hey Zaizai open sos"
        this.showLiveVoiceFeedback("🚀 " + displayStr, true);
        this.executeCommand(parsed.command);
      } else {
        // User called wake-word: "Hey Zaizai"
        this.armWakeWord(10000);
        this.showLiveVoiceFeedback("⚡ Su Zai Zai: Listening...", true);
        const reply = (this.currentLanguage === 'ta')
          ? "சொல்லுங்க, கேட்கிறேன்."
          : "Yes, I am listening.";
        this.speak(reply);
      }
      return;
    }

    // 2. WAKE-WORD WAS ARMED
    if (this.wakeWordArmed) {
      if (isFinal || text.length > 2) {
        this.stopAudio();
        console.log("[Su Zai Zai Armed Command Received]:", text);
        this.showLiveVoiceFeedback("🚀 " + displayStr, true);
        this.executeCommand(text);
        this.disarmWakeWord();
      }
      return;
    }

    // 3. DIRECT ACTION COMMANDS (Executes even WITHOUT saying "Hey Zaizai"!)
    if (this.isDirectActionCommand(text)) {
      if (now - this.lastWakeTriggerTime < 800) return;
      this.lastWakeTriggerTime = now;
      this.stopAudio();
      this.showLiveVoiceFeedback("🚀 " + displayStr, true);
      this.executeCommand(text);
      return;
    }

    // 4. DIRECT EMERGENCY SHOUT OVERRIDE
    const lower = text.trim();
    if (
      lower === 'help' ||
      lower === 'help me' ||
      lower === 'i need help' ||
      lower === 'emergency' ||
      lower === 'emergency alert' ||
      lower === 'sos' ||
      lower === 'send sos' ||
      lower.includes('emergency alert') ||
      lower.includes('send sos') ||
      lower.includes('need help') ||
      lower.includes('help me') ||
      lower.includes('kaapaathu') ||
      lower.includes('kapaathu') ||
      lower.includes('காப்பாத்து') ||
      lower.includes('அவசரம்')
    ) {
      if (now - this.lastWakeTriggerTime < 1500) return;
      this.lastWakeTriggerTime = now;
      this.stopAudio();
      this.showLiveVoiceFeedback("🚨 EMERGENCY SOS TRIGGERED!", true);
      if (window.triggerGlobalSOS) {
        window.triggerGlobalSOS();
      }
      return;
    }
  }

  executeCommand(cmd) {
    const text = cmd.toLowerCase().trim();
    console.log("⚡ [Su Zai Zai Executing Command]:", text);
    const curLang = this.currentLanguage || 'en';

    // --- 0. EXPLICIT LANGUAGE SWITCH COMMANDS ("speak english", "speak tamil", etc.) ---
    const isEnglishCmd = (
      text.includes('speak english') ||
      text.includes('change to english') ||
      text.includes('switch to english') ||
      text.includes('english ku') ||
      text === 'english' ||
      text === 'ஆங்கிலம்'
    );
    if (isEnglishCmd) {
      this.setLanguage('en');
      return;
    }

    const isTamilCmd = (
      text.includes('speak tamil') ||
      text.includes('change to tamil') ||
      text.includes('switch to tamil') ||
      text.includes('tamil ku') ||
      text === 'tamil' ||
      text === 'தமிழ்'
    );
    if (isTamilCmd) {
      this.setLanguage('ta');
      return;
    }

    // --- 1. DIRECT AUTOMATIC EMERGENCY SOS SMS DISPATCH (PRIMARY TRIGGER) ---
    // Supported triggers: "SOS", "Send SOS", "Emergency", "Help me", "Emergency alert", "I Need Help", Tamil: "காப்பாத்து", "அவசரம்"
    // Dispatches automatic emergency SMS via TextBee Android Gateway on Flask backend without screen taps!
    const isSosSend = (
      text === 'sos' ||
      text === 'send sos' ||
      text === 'emergency' ||
      text === 'emergency alert' ||
      text === 'help' ||
      text === 'help me' ||
      text === 'i need help' ||
      text.includes('emergency alert') ||
      text.includes('send sos') ||
      text.includes('need help') ||
      text.includes('help me') ||
      text.includes('காப்பாத்து') ||
      text.includes('kapaathu') ||
      text.includes('அவசர உதவி') ||
      ((text.includes('send') || text.includes('anupu') || text.includes('trigger') || text.includes('அனுப்பு') || text.includes('சென்ட்')) &&
       (text.includes('sos') || text.includes('emergency') || text.includes('help') || text.includes('எஸ்ஓஎஸ்') || text.includes('அவசர')))
    );
    if (isSosSend) {
      this.updateStatusBadge("🚨 <b>Sending Emergency SOS...</b>", true);
      this.showLiveVoiceFeedback("🚨 Emergency SOS Triggered!", true);
      if (window.triggerGlobalSOS) {
        window.triggerGlobalSOS();
      }
      return;
    }

    // --- 2. GO TO EMERGENCY SOS PAGE (Only when user explicitly asks to view/open the page) ---
    // Example: "open sos page", "open emergency page", "sos page ku po"
    const isSosPageOpen = (
      (text.includes('open') || text.includes('go to') || text.includes('page') || text.includes('பக்கம்')) &&
      (text.includes('sos') || text.includes('emergency') || text.includes('எஸ்ஓஎஸ்') || text.includes('அவசர'))
    );
    if (isSosPageOpen) {
      sessionStorage.setItem('voice_navigated', '1');
      const msg = (curLang === 'ta') ? "அவசர உதவி பக்கம் திறக்கப்படுகிறது." : "Opening SOS page.";
      this.speak(msg, curLang);
      if (typeof window.openAppWithTransition === 'function') {
        window.openAppWithTransition("/emergency", "🚨", "Opening Emergency SOS...", "அவசர உதவி திறக்கப்படுகிறது...");
      } else {
        setTimeout(() => { window.location.href = "/emergency"; }, 350);
      }
      return;
    }

    // Catch-all emergency shout if any emergency word was recognized:
    if (
      text.includes('sos') ||
      text.includes('emergency') ||
      text.includes('help') ||
      text.includes('எஸ்ஓஎஸ்') ||
      text.includes('அவசர')
    ) {
      this.updateStatusBadge("🚨 <b>Sending Emergency SOS...</b>", true);
      this.showLiveVoiceFeedback("🚨 Emergency SOS Triggered!", true);
      if (window.triggerGlobalSOS) {
        window.triggerGlobalSOS();
      }
      return;
    }

    // --- 3. CURRENCY RECOGNITION PAGE ---
    // Example: "currency page ku po", "open currency", "currency open", "panam paaru", "கரன்சி பக்கம் போ", "ரூபாய்"
    const isCurrency = (
      text.includes('currency') || 
      text.includes('money') || 
      text.includes('cash') || 
      text.includes('note') || 
      text.includes('panam') || 
      text.includes('rooba') ||
      text.includes('கரன்சி') || 
      text.includes('பணம்') || 
      text.includes('ரூபாய்') || 
      text.includes('நோட்டு')
    );
    if (isCurrency && !text.includes('capture') && !text.includes('scan')) {
      sessionStorage.setItem('voice_navigated', '1');
      const msg = (curLang === 'ta') ? "ரூபாய் நோட்டு பக்கம் திறக்கப்படுகிறது." : "Opening Currency page.";
      this.speak(msg, curLang);
      if (typeof window.openAppWithTransition === 'function') {
        window.openAppWithTransition("/currency", "💵", "Opening Currency...", "ரூபாய் நோட்டு திறக்கப்படுகிறது...");
      } else {
        setTimeout(() => { window.location.href = "/currency"; }, 350);
      }
      return;
    }

    // --- 4. CAMERA SCAN / CAPTURE / READ (Currency, Objects, and Bills) ---
    // Example: "capture object", "capture", "scan", "scan object", "scan currency", "scan bill", "take photo", "photo edu", "ஸ்கேன்", "படம் எடு"
    const isScan = (
      text.includes('capture') ||
      text.includes('capture object') ||
      text.includes('scan') ||
      text.includes('lens') ||
      text.includes('லென்ஸ்') ||
      text.includes('google lens') ||
      text.includes('கூகுள் லென்ஸ்') ||
      text.includes('photo edu') ||
      text.includes('take photo') ||
      text.includes('picture') ||
      text.includes('read note') ||
      text.includes('detect note') ||
      text.includes('read bill') ||
      text.includes('bill padi') ||
      text.includes('bill scan') ||
      text.includes('bill read') ||
      text.includes('padi') ||
      text.includes('படி') ||
      text.includes('ஸ்கேன்') ||
      text.includes('படம் எடு') ||
      text.includes('பொருளை பார்') ||
      text.includes('பொருளை பாரு') ||
      text.includes('பொருளை ஸ்கேன்') ||
      text.includes('பொருள் என்ன') ||
      text.includes('என்ன பொருள்') ||
      text.includes('what object') ||
      text.includes('identify object') ||
      text.includes('check object') ||
      text.includes('what is in front') ||
      text.includes('முன்னாடி என்ன இருக்கு') ||
      text.includes('முன்னால என்ன இருக்கு') ||
      text === 'read' ||
      text === 'scan' ||
      text === 'capture'
    );
    if (isScan) {
      const captureBtn = document.getElementById('captureActionBtn') || document.querySelector('.btn-primary-capture') || document.querySelector('.btn-capture');
      if (captureBtn) {
        const scanPrompt = (curLang === 'ta') ? "படம் பிடிக்கிறேன்." : "Capturing now.";
        this.speak(scanPrompt, curLang);
        captureBtn.click();
      } else {
        // If not on camera page, check target requested
        sessionStorage.setItem('voice_navigated', '1');
        if (text.includes('currency') || text.includes('panam') || text.includes('ரூபாய்')) {
          const msg = (curLang === 'ta') ? "ரூபாய் நோட்டு பக்கம் திறக்கப்படுகிறது." : "Opening Currency and capturing.";
          this.speak(msg, curLang);
          window.openAppWithTransition("/currency?autoscan=1", "💵", "Opening Currency...", "ரூபாய் நோட்டு திறக்கப்படுகிறது...");
        } else if (text.includes('bill') || text.includes('பில்')) {
          const msg = (curLang === 'ta') ? "பில் ரீடர் திறக்கப்படுகிறது." : "Opening Bill Reader and capturing.";
          this.speak(msg, curLang);
          window.openAppWithTransition("/bills?autoscan=1", "🧾", "Opening Bills...", "பில் ரீடர் திறக்கப்படுகிறது...");
        } else {
          const msg = (curLang === 'ta') ? "பொருள் அறிதல் திறக்கப்படுகிறது, உடனே ஸ்கேன் செய்யப்படும்." : "Opening Object Recognition and capturing now.";
          this.speak(msg, curLang);
          window.openAppWithTransition("/objects?autoscan=1", "🔍", "Opening Objects...", "பொருள் அறிதல் திறக்கப்படுகிறது...");
        }
      }
      return;
    }

    // --- 5. SMART BILL READER ---
    // Example: "bill page ku po", "open bill", "smart bill", "receipt page", "பில் பக்கம் போ", "ரசீது"
    const isBill = (
      text.includes('bill') || 
      text.includes('receipt') || 
      text.includes('invoice') ||
      text.includes('பில்') || 
      text.includes('ரசீது')
    );
    if (isBill) {
      sessionStorage.setItem('voice_navigated', '1');
      const msg = (curLang === 'ta') ? "பில் ரீடர் பக்கம் திறக்கப்படுகிறது." : "Opening Bills page.";
      this.speak(msg, curLang);
      if (typeof window.openAppWithTransition === 'function') {
        window.openAppWithTransition("/bills", "🧾", "Opening Bills...", "பில் ரீடர் திறக்கப்படுகிறது...");
      } else {
        setTimeout(() => { window.location.href = "/bills"; }, 350);
      }
      return;
    }

    // --- 6. OBJECT RECOGNITION ---
    // Example: "object page ku po", "objects check pannu", "porul paaru", "பொருள் பக்கம் போ"
    const isObject = (
      text.includes('object') || 
      text.includes('porul') || 
      text.includes('holding') || 
      text.includes('item') ||
      text.includes('what is in front') ||
      text.includes('பொருள்') || 
      text.includes('ஆப்ஜெக்ட்')
    );
    if (isObject) {
      sessionStorage.setItem('voice_navigated', '1');
      const msg = (curLang === 'ta') ? "பொருள் அறிதல் பக்கம் திறக்கப்படுகிறது." : "Opening Objects page.";
      this.speak(msg, curLang);
      if (typeof window.openAppWithTransition === 'function') {
        window.openAppWithTransition("/objects", "🔍", "Opening Objects...", "பொருள் அறிதல் திறக்கப்படுகிறது...");
      } else {
        setTimeout(() => { window.location.href = "/objects"; }, 350);
      }
      return;
    }

    // --- 7. LOCATION ASSISTANT ---
    // Example: "location page ku po", "where am i", "location enna", "enga irukken", "இருப்பிடம்"
    const isLocation = (
      text.includes('location') || 
      text.includes('where am i') || 
      text.includes('address') || 
      text.includes('enga irukken') || 
      text.includes('irupidum') ||
      text.includes('இருப்பிடம்') || 
      text.includes('லொகேஷன்') || 
      text.includes('முகவரி') || 
      text.includes('எங்கே')
    );
    if (isLocation) {
      const msg = (curLang === 'ta') ? "இருப்பிட வழிகாட்டி பக்கம் நீக்கப்பட்டுவிட்டது." : "Location page has been removed.";
      this.speak(msg, curLang);
      return;
    }

    // --- 8. SUSPICIOUS / FAKE NOTE SCREENING (REMOVED) ---
    const isScreening = (
      text.includes('screening') || 
      text.includes('fake note') || 
      text.includes('suspicious') || 
      text.includes('poi note') || 
      text.includes('போலி நோட்டு') || 
      text.includes('ஸ்கிரீனிங்')
    );
    if (isScreening) {
      const msg = (curLang === 'ta') ? "போலி நோட்டு சோதனை பக்கம் நீக்கப்பட்டுவிட்டது." : "Screening page has been removed.";
      this.speak(msg, curLang);
      return;
    }

    // --- 9. HOME PAGE ---
    // Example: "home page ku po", "main page", "veedu", "முகப்பு பக்கம் போ", "முகப்பு", "ஹோம்"
    const isHome = (
      text.includes('home') || 
      text.includes('main page') || 
      text.includes('veedu') ||
      text.includes('mudhal') ||
      text.includes('முகப்பு') || 
      text.includes('ஹோம்') || 
      text.includes('வீடு')
    );
    if (isHome) {
      sessionStorage.setItem('voice_navigated', '1');
      const msg = (curLang === 'ta') ? "முகப்பு பக்கம் திறக்கப்படுகிறது." : "Opening Home page.";
      this.speak(msg, curLang);
      if (typeof window.openAppWithTransition === 'function') {
        window.openAppWithTransition("/", "🏠", "Opening Home...", "முகப்பு பக்கம் திறக்கப்படுகிறது...");
      } else {
        setTimeout(() => { window.location.href = "/"; }, 350);
      }
      return;
    }

    // --- 10. REPEAT ANNOUNCEMENT ---
    // Example: "repeat", "thirumba sollu", "marubadiyum sollu", "again"
    if (text.includes('repeat') || text.includes('again') || text.includes('thirumba') || text.includes('marubadiyum')) {
      if (typeof window.speakCurrentResult === 'function') {
        window.speakCurrentResult();
        return;
      }
      if (typeof window.speakCurrentBill === 'function') {
        window.speakCurrentBill();
        return;
      }
      this.speak("No recent announcement to repeat.");
      return;
    }

    // --- 11. LANGUAGE TOGGLE ---
    // Example: "tamil ku maathu", "english ku maathu", "change language", "moliya maathu"
    if (text.includes('language') || text.includes('tamil') || text.includes('english') || text.includes('moli')) {
      this.toggleLanguage();
      return;
    }

    // --- 12. STOP AUDIO ---
    // Example: "stop", "cancel", "podhum", "silent", "shut up"
    if (text.includes('stop') || text.includes('podhum') || text.includes('cancel') || text.includes('silent') || text.includes('shut up')) {
      this.stopAudio();
      return;
    }

    // Default Fallback
    this.speak("Command recognized. You can say 'SOS page ku po' or 'Emergency SOS send pannu'.");
  }

  setLanguage(targetLang) {
    if (targetLang !== 'ta' && targetLang !== 'en') return;
    this.currentLanguage = targetLang;
    localStorage.setItem('app_language', targetLang);
    window.currentAppLang = targetLang;
    this.updateStatusBadge();

    const isTamil = (targetLang === 'ta');
    const toastMsg = isTamil ? '🗣️ தமிழ் வாய்ஸ் (Tamil)' : '🗣️ English Voice';

    if (window.showLanguageToast) {
      window.showLanguageToast(toastMsg);
    }

    if (navigator.vibrate) {
      try { navigator.vibrate([40, 60, 40]); } catch (e) {}
    }

    // Immediately announce the switch in the chosen voice!
    const prompt = isTamil 
      ? "குரல் மொழி தமிழாக மாற்றப்பட்டது." 
      : "Voice language switched to English.";

    this.speak(prompt, targetLang);

    // Notify all active pages
    window.dispatchEvent(new CustomEvent('languagechange', { detail: { lang: targetLang } }));
  }

  toggleLanguage() {
    const prev = this.currentLanguage;
    const next = (prev === 'ta') ? 'en' : 'ta';
    this.setLanguage(next);
  }
}

window.voiceAssistant = new VoiceAssistant();

// Floating Toast Notification Helper
window.showLanguageToast = function(msg) {
  const toast = document.getElementById('languageToast');
  if (!toast) return;
  toast.textContent = msg;
  toast.classList.add('show');
  if (window._langToastTimer) clearTimeout(window._langToastTimer);
  window._langToastTimer = setTimeout(() => {
    toast.classList.remove('show');
  }, 2200);
};

// Global Emergency Siren Audio Generator (Disabled as requested)
function playSirenAlarm() {}

// =========================================================================
// AUTOMATIC VOICE-ACTIVATED EMERGENCY SOS SMS SYSTEM (TextBee Gateway)
// =========================================================================
let _globalSosInProgress = false;
let _globalSosLastTriggerTime = 0;
const SOS_CLIENT_COOLDOWN_MS = 15000;

window.triggerGlobalSOS = async function() {
  const now = Date.now();
  const curLang = (window.voiceAssistant && window.voiceAssistant.currentLanguage) || 'en';

  // 1. Debounce and 15-Second Cooldown Protection
  if (_globalSosInProgress) {
    console.warn("[SOS] Emergency dispatch already in progress, ignoring duplicate trigger.");
    return;
  }
  const elapsed = now - _globalSosLastTriggerTime;
  if (elapsed < SOS_CLIENT_COOLDOWN_MS) {
    const remainSec = Math.ceil((SOS_CLIENT_COOLDOWN_MS - elapsed) / 1000);
    const cdMsg = (curLang === 'ta')
      ? `அவசர உதவி காத்திருப்பு நேரம். தயவுசெய்து ${remainSec} வினாடிகள் காத்திருக்கவும்.`
      : `Emergency alert cooldown active. Please wait ${remainSec} seconds.`;
    if (window.voiceAssistant) {
      window.voiceAssistant.speak(cdMsg, curLang);
    }
    return;
  }

  _globalSosInProgress = true;
  _globalSosLastTriggerTime = now;

  // Immediate audio & visual acknowledgment
  if (window.voiceAssistant) {
    window.voiceAssistant.stopAudio();
    const ackMsg = (curLang === 'ta')
      ? "அவசர உதவி பெறப்பட்டது. எஸ்எம்எஸ் அனுப்பப்படுகிறது..."
      : "Emergency SOS command recognized. Dispatching alert...";
    window.voiceAssistant.speak(ackMsg, curLang);
  }

  // Display accessible emergency status overlay (Zero external app redirects)
  const overlay = document.getElementById('globalSosOverlay');
  if (overlay) overlay.style.display = 'flex';
  const statusEl = document.getElementById('globalSosStatusText');
  const recipientEl = document.getElementById('globalSosRecipientDisplay');
  if (recipientEl) recipientEl.textContent = "Configured Emergency Contact";
  if (statusEl) {
    statusEl.innerHTML = `<span style="color: #dc2626; font-size: 1.15rem; font-weight: 900;">🚨 DISPATCHING EMERGENCY SOS SMS...</span>`;
  }

  // 2. Fetch Current GPS Location (Non-blocking, 2.5s strict timeout)
  let lat = null;
  let lng = null;
  let hasGps = false;

  if (navigator.geolocation) {
    try {
      const pos = await new Promise((resolve, reject) => {
        const timer = setTimeout(() => reject(new Error("GPS_TIMEOUT")), 2500);
        navigator.geolocation.getCurrentPosition(
          (p) => { clearTimeout(timer); resolve(p); },
          (err) => { clearTimeout(timer); reject(err); },
          { enableHighAccuracy: true, timeout: 2500, maximumAge: 30000 }
        );
      });
      if (pos && pos.coords) {
        lat = pos.coords.latitude;
        lng = pos.coords.longitude;
        hasGps = true;
      }
    } catch (gpsErr) {
      console.warn("[SOS] GPS unavailable or timed out:", gpsErr);
      hasGps = false;
    }
  }

  // Section 9 GPS Unavailable Voice Announcement (without delaying backend SMS send)
  let noGpsSpokenAt = 0;
  if (!hasGps && window.voiceAssistant) {
    noGpsSpokenAt = Date.now();
    const noGpsMsg = (curLang === 'ta')
      ? "இருப்பிடம் கிடைக்கவில்லை. இருப்பிடம் இல்லாமல் அவசர எச்சரிக்கை அனுப்பப்படுகிறது."
      : "Location is unavailable. Sending emergency alert without location.";
    window.voiceAssistant.speak(noGpsMsg, curLang);
  }

  // 3. Fully Automatic Backend Dispatch (TextBee Android SMS Gateway)
  try {
    const response = await fetch('/api/sos/send', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        latitude: lat,
        longitude: lng
      })
    });

    const data = await response.json();
    console.log("[SOS TextBee Result]:", data);

    const deliveryState = data.delivery_state || (data.success ? "API_ACCEPTED" : "FAILED");
    const overallSuccess = Boolean(data.success);
    if (recipientEl && data.recipient_masked) {
      recipientEl.textContent = data.recipient_masked;
    }

    // Update UI immediately with honest gateway state
    if (statusEl) {
      const mapsLink = data.google_maps_link
        ? `<br><a href="${data.google_maps_link}" target="_blank" style="color: #2563eb; font-weight: 800;">📍 View Live Location Map</a>`
        : `<br><span style="font-size: 0.85rem; color: #6b7280;">Location unavailable.</span>`;
      const batchNote = data.sms_batch_id
        ? `<br><span style="font-size: 0.80rem; color: #4b5563;">Batch ID: ${data.sms_batch_id}</span>`
        : "";
      const mockNote = data.is_mock ? " (Test/Mock Mode)" : "";

      if (deliveryState === "SMS_DELIVERED") {
        statusEl.innerHTML = `<span style="color: #15803d; font-size: 1.15rem; font-weight: 900;">✅ SMS DELIVERED${mockNote}</span><br><span style="font-size: 0.92rem; color: #374151;">Confirmed delivered via TextBee Android Gateway.</span>${batchNote}${mapsLink}`;
      } else if (deliveryState === "SMS_SENT") {
        statusEl.innerHTML = `<span style="color: #15803d; font-size: 1.15rem; font-weight: 900;">✅ SMS SENT${mockNote}</span><br><span style="font-size: 0.92rem; color: #374151;">Dispatched by Android phone SIM via TextBee.</span>${batchNote}${mapsLink}`;
      } else if (deliveryState === "API_ACCEPTED" && overallSuccess) {
        statusEl.innerHTML = `<span style="color: #15803d; font-size: 1.15rem; font-weight: 900;">✅ ALERT ACCEPTED BY GATEWAY${mockNote}</span><br><span style="font-size: 0.92rem; color: #374151;">Queued in TextBee for Android SIM dispatch.</span>${batchNote}${mapsLink}`;
      } else if (deliveryState === "GATEWAY_OFFLINE") {
        statusEl.innerHTML = `<span style="color: #d97706; font-size: 1.15rem; font-weight: 900;">⚠️ ANDROID GATEWAY OFFLINE</span><br><span style="font-size: 0.92rem; color: #92400e;">${data.error || 'Android SMS gateway is offline. Delivery cannot be confirmed.'}</span>${batchNote}`;
      } else if (response.status === 429 || deliveryState === "COOLDOWN_ACTIVE") {
        statusEl.innerHTML = `<span style="color: #d97706; font-size: 1.15rem; font-weight: 900;">⏳ COOLDOWN ACTIVE</span><br><span style="font-size: 0.92rem; color: #374151;">${data.error || 'Please wait before triggering SOS again.'}</span>`;
      } else {
        statusEl.innerHTML = `<span style="color: #dc2626; font-size: 1.15rem; font-weight: 900;">⚠️ DISPATCH FAILED</span><br><span style="font-size: 0.92rem; color: #dc2626;">${data.error || 'Your emergency alert could not be sent.'}</span>`;
      }
    }

    // Wait briefly only if GPS-unavailable prompt is currently mid-speech
    if (noGpsSpokenAt > 0) {
      const spokenElapsed = Date.now() - noGpsSpokenAt;
      if (spokenElapsed < 2500) {
        await new Promise(res => setTimeout(res, 2500 - spokenElapsed));
      }
    }

    // 4. Exact Section 9 Voice Confirmation
    let voiceResult = "";
    if (deliveryState === "GATEWAY_OFFLINE") {
      voiceResult = (curLang === 'ta')
        ? (data.speech_text_ta || "அவசர எஸ்எம்எஸ் சாதனம் ஆஃப்லைனில் உள்ளது. உங்கள் எச்சரிக்கையை உறுதிப்படுத்த முடியவில்லை.")
        : (data.speech_text || "Emergency SMS gateway is offline. Your alert could not be confirmed.");
    } else if (overallSuccess) {
      voiceResult = (curLang === 'ta')
        ? (data.speech_text_ta || "உங்கள் அவசர எச்சரிக்கை வெற்றிகரமாக அனுப்பப்பட்டது.")
        : (data.speech_text || "Your emergency alert has been sent successfully.");
    } else if (response.status === 429 || deliveryState === "COOLDOWN_ACTIVE") {
      voiceResult = (curLang === 'ta')
        ? (data.speech_text_ta || "அவசர உதவி காத்திருப்பு நேரம். தயவுசெய்து காத்திருக்கவும்.")
        : (data.speech_text || "Emergency alert cooldown active.");
    } else {
      voiceResult = (curLang === 'ta')
        ? (data.speech_text_ta || "உங்கள் அவசர எச்சரிக்கையை அனுப்ப முடியவில்லை. தயவுசெய்து மீண்டும் முயற்சிக்கவும்.")
        : (data.speech_text || "Your emergency alert could not be sent. Please try again.");
    }

    if (window.voiceAssistant) {
      window.voiceAssistant.speak(voiceResult, curLang);
    }

  } catch (err) {
    console.error("[SOS Dispatch Error]:", err);
    if (statusEl) {
      statusEl.innerHTML = `<span style="color: #dc2626; font-size: 1.15rem; font-weight: 900;">⚠️ CONNECTION ERROR</span><br><span style="font-size: 0.92rem; color: #dc2626;">Your emergency alert could not be sent. Please try again.</span>`;
    }
    if (noGpsSpokenAt > 0) {
      const spokenElapsed = Date.now() - noGpsSpokenAt;
      if (spokenElapsed < 2500) {
        await new Promise(res => setTimeout(res, 2500 - spokenElapsed));
      }
    }
    const failVoice = (curLang === 'ta')
      ? "உங்கள் அவசர எச்சரிக்கையை அனுப்ப முடியவில்லை. தயவுசெய்து மீண்டும் முயற்சிக்கவும்."
      : "Your emergency alert could not be sent. Please try again.";
    if (window.voiceAssistant) {
      window.voiceAssistant.speak(failVoice, curLang);
    }
  } finally {
    _globalSosInProgress = false;
  }
};

window.dismissGlobalSOS = function() {
  const overlay = document.getElementById('globalSosOverlay');
  if (overlay) overlay.style.display = 'none';
  if (window.voiceAssistant) window.voiceAssistant.stopAudio();
};

// Gesture Engine:
// 2 Taps -> Voice Language Toggle (English <-> Tamil)
// 5 Clicks / 5 Taps -> Direct Emergency SOS
(function initMultiTapGestures() {
  let tapCount = 0;
  let lastTapTime = 0;
  let doubleTapTimer = null;
  let tapResetTimer = null;
  let suppressClickUntil = 0;

  // Capture-phase blocker: prevents underlying buttons from accidental firing during 5-click/multi-tap
  window.addEventListener('click', (e) => {
    if (Date.now() < suppressClickUntil) {
      e.preventDefault();
      e.stopPropagation();
      e.stopImmediatePropagation();
      return false;
    }
  }, true);

  window.addEventListener('pointerup', (e) => {
    if (Date.now() < suppressClickUntil) {
      e.preventDefault();
      e.stopPropagation();
      e.stopImmediatePropagation();
      return false;
    }
  }, true);

  function registerInteraction(event, isTouch = false) {
    const now = Date.now();
    const timeSinceLast = now - lastTapTime;

    // Generous 750ms window between consecutive clicks/taps
    if (timeSinceLast < 750) {
      tapCount++;
    } else {
      tapCount = 1;
    }
    lastTapTime = now;

    // Suppress clicks on underlying buttons whenever multiple taps/clicks are occurring
    if (tapCount >= 2) {
      suppressClickUntil = now + 500;
      event.preventDefault();
      event.stopPropagation();
      if (event.stopImmediatePropagation) event.stopImmediatePropagation();
    }

    clearTimeout(tapResetTimer);
    tapResetTimer = setTimeout(() => {
      tapCount = 0;
    }, 850);

    // Touch/click keeps voice assistant active
    if (window.voiceAssistant && !window.voiceAssistant.isListening) {
      window.voiceAssistant.rebootRecognition();
    }

    // Case 2: 2 TAPS (Touch screen) -> Voice Language Toggle
    if (isTouch && tapCount === 2) {
      clearTimeout(doubleTapTimer);
      doubleTapTimer = setTimeout(() => {
        if (tapCount === 2) {
          tapCount = 0;
          if (window.voiceAssistant) {
            window.voiceAssistant.toggleLanguage();
          }
        }
      }, 350);
    }
  }

  // Touch screen listener (5 taps on mobile)
  window.addEventListener('touchend', (e) => {
    registerInteraction(e, true);
  }, { passive: false, capture: true });

  // Mouse click listener (5 clicks on laptop/desktop)
  window.addEventListener('mousedown', (e) => {
    if (e.button !== 0) return; // left click only
    registerInteraction(e, false);
  }, true);

})();

// =========================================================================
// AUTO-START "SU ZAI ZAI" ALWAYS-ON LISTENING AS SOON AS SITE OPENS
// =========================================================================
(function initAutoVoiceListener() {
  function startSuZaiZai() {
    if (window.voiceAssistant) {
      window.voiceAssistant.unlockAudio();
      window.voiceAssistant.startListening();
    }
  }

  // Attempt 1: Start immediately when DOM is ready
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', startSuZaiZai);
  } else {
    startSuZaiZai();
  }

  // Attempt 2: Start immediately on window load
  window.addEventListener('load', startSuZaiZai);

  // Attempt 3: User gesture fallback (starts on any click/touch/keypress anywhere if browser blocked initial autoplay)
  const gestureStarter = () => {
    startSuZaiZai();
  };
  ['click', 'touchstart', 'keydown'].forEach(evt => {
    window.addEventListener(evt, gestureStarter, { capture: true, once: true });
  });
})();
