# HIS Upgrade Sandbox Simulator
# Base: Python 3.11 slim
FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Install system dependencies (for networkx, sqlalchemy, etc.)
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first for better caching
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Create data directory
RUN mkdir -p /app/data

# Expose port
EXPOSE 8000

# Environment defaults
ENV PORT=8000 \
    HOST=0.0.0.0 \
    LOG_LEVEL=INFO \
    DB_PATH=/app/data/sandbox_history.db \
    DEFAULT_IMPACT_THRESHOLD=3

# Start uvicorn
CMD ["uvicorn", "src.api.routes:app", "--host", "0.0.0.0", "--port", "8000"]