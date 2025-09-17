FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install minimal OS deps (opencv needs libGL)
RUN apt-get update && apt-get install -y \
    libgl1 \
    libglib2.0-0 \
    g++ \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# Copy source
COPY src /app/src
# Optionally copy .env if you want defaults; compose will override env at runtime
COPY .env /app/.env

EXPOSE 8000

# Default command to run backend
CMD ["uvicorn", "src.app:app", "--host", "0.0.0.0", "--port", "8000"]

