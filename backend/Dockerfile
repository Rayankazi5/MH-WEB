FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
# CPU-only torch first, so pip doesn't pull the multi-GB CUDA build
RUN pip install --no-cache-dir "torch>=2.2,<2.9" --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements.txt

# Classifier weights are downloaded on first use into this (volume-mounted) cache
ENV HF_HOME=/models

COPY . .

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
