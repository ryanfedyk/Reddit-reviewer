# Cloud Run container for Reddit Reviewer.
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    # Cloud Run defaults: serverless storage/auth, no in-process scan loop.
    HOST=0.0.0.0 \
    STORAGE_BACKEND=firestore \
    AUTH_ENABLED=true \
    BACKGROUND_SCAN=false

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Cloud Run injects PORT (default 8080); bind to it.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
