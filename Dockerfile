FROM python:3.13-slim

# Install system deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy dependency files first for better caching
COPY requirements.txt ./

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy the rest of the application
COPY . .

# Environment
ENV PYTHONUNBUFFERED=1 \
    PORT=8080 \
    GUNICORN_CMD_ARGS="--workers 2 --threads 4 --timeout 120"

# Expose port (for clarity; Cloud Run sets PORT env var)
EXPOSE 8080

# Start with Gunicorn (Cloud Run will set $PORT)
CMD exec gunicorn -b 0.0.0.0:$PORT app:app


