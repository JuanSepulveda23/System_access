FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN pip install --upgrade pip

RUN apt-get update && apt-get install -y \
    libgl1 libglib2.0-0 \
    gcc \
    g++ \
    make \
    pkg-config \
    libjpeg-dev \
    zlib1g-dev \
    && rm -rf /var/lib/apt/lists/*

COPY kiosk/requirements.txt /app/requirements.txt

RUN pip install --no-cache-dir -r /app/requirements.txt

COPY kiosk /app

EXPOSE 5173

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "5173"]