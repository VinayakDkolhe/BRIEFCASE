FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    APP_ENV=production \
    APP_HOST=0.0.0.0 \
    PORT=8080

WORKDIR /app

# Tesseract is only used by the scanned-PDF OCR fallback. Gemini Vision handles
# photos directly, so this can be dropped if image size or build time matters.
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Cloud Run injects $PORT. The app reads APP_HOST, so pin it to 0.0.0.0 here
# instead of relying on the local .env default of 127.0.0.1.
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8080}"]
