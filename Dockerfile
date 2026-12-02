FROM python:3.11-slim

WORKDIR /app

# Install system libraries needed by OpenCV, ONNX Runtime, and SpeechRecognition FLAC
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    libgomp1 \
    flac \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Create writable audio cache directory for Hugging Face Spaces container user
RUN mkdir -p /app/static/audio_cache && chmod -R 777 /app/static/audio_cache

ENV PORT=7860
EXPOSE 7860

CMD ["python", "app.py"]
