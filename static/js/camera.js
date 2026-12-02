/**
 * Accessible Camera Stream and Snapshot Controller
 * Supports: Live camera capture (rear/environment preferred), snapshot base64 encoding,
 * and high-contrast frame previews.
 */

class CameraManager {
  constructor(videoElementId, canvasElementId) {
    this.videoEl = document.getElementById(videoElementId);
    this.canvasEl = document.getElementById(canvasElementId);
    this.stream = null;
    this.isStreaming = false;
  }

  showCapturedImage(base64Data) {
    if (!this.videoEl) return;
    const parent = this.videoEl.parentElement;
    let img = parent.querySelector('.camera-preview-img');
    if (!img) {
      img = document.createElement('img');
      img.className = 'camera-preview-img';
      img.style.cssText = 'position: absolute; top: 0; left: 0; width: 100%; height: 100%; object-fit: contain; background: #0f081e; z-index: 5;';
      parent.appendChild(img);
    }
    img.src = base64Data;
    img.style.display = 'block';
    if (this.videoEl) this.videoEl.style.display = 'none';

    // Hide any overlay
    const overlay = document.getElementById('cameraStartOverlay');
    if (overlay) overlay.style.display = 'none';
  }

  async startCamera() {
    const previewImg = this.videoEl && this.videoEl.parentElement ? this.videoEl.parentElement.querySelector('.camera-preview-img') : null;
    if (previewImg) previewImg.style.display = 'none';
    if (this.videoEl) this.videoEl.style.display = 'block';

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      console.warn("Camera API not supported or blocked due to HTTP origin.");
      this.isStreaming = false;
      const overlay = document.getElementById('cameraStartOverlay');
      if (overlay) overlay.style.display = 'flex';
      return false;
    }

    try {
      const constraints = {
        video: {
          facingMode: { ideal: "environment" },
          width: { ideal: 1280 },
          height: { ideal: 720 }
        },
        audio: false
      };

      this.stream = await navigator.mediaDevices.getUserMedia(constraints);
      if (this.videoEl) {
        this.videoEl.srcObject = this.stream;
        await this.videoEl.play();
        this.isStreaming = true;
      }

      const overlay = document.getElementById('cameraStartOverlay');
      if (overlay) overlay.style.display = 'none';
      return true;
    } catch (err) {
      console.warn("Direct rear camera access failed, trying default camera:", err);
      try {
        this.stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
        if (this.videoEl) {
          this.videoEl.srcObject = this.stream;
          await this.videoEl.play();
          this.isStreaming = true;
        }
        const overlay = document.getElementById('cameraStartOverlay');
        if (overlay) overlay.style.display = 'none';
        return true;
      } catch (err2) {
        console.warn("Camera access denied or unavailable:", err2);
        this.isStreaming = false;
        const overlay = document.getElementById('cameraStartOverlay');
        if (overlay) overlay.style.display = 'flex';
        return false;
      }
    }
  }

  stopCamera() {
    if (this.stream) {
      this.stream.getTracks().forEach(track => track.stop());
      this.stream = null;
      this.isStreaming = false;
    }
  }

  captureFrameBase64() {
    if (!this.videoEl || !this.canvasEl || !this.isStreaming) return null;
    const ctx = this.canvasEl.getContext('2d');
    const width = this.videoEl.videoWidth || 640;
    const height = this.videoEl.videoHeight || 480;

    this.canvasEl.width = width;
    this.canvasEl.height = height;
    ctx.drawImage(this.videoEl, 0, 0, width, height);

    return this.canvasEl.toDataURL('image/jpeg', 0.88);
  }
}

window.CameraManager = CameraManager;
