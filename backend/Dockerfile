FROM python:3.12-slim

# System deps for pdfplumber, camelot, psycopg2
RUN apt-get update && apt-get install -y --no-install-recommends \
    ghostscript \
    libpoppler-cpp-dev \
    poppler-utils \
    libopencv-dev \
    python3-opencv \
    gcc \
    g++ \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Create document store directory
RUN mkdir -p /app/documents

ENV PYTHONPATH=/app
ENV PYTHONUNBUFFERED=1

EXPOSE 8000
