FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    g++ \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements and install Python dependencies
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend source code
COPY backend/ ./backend/
COPY . .

# Create logs directory
RUN mkdir -p logs

# Create non-root user
RUN groupadd --gid 1002 userfastapi && \
    useradd --uid 1002 --gid userfastapi --shell /bin/bash --create-home userfastapi

# Set ownership
RUN chown -R userfastapi:userfastapi /app

USER userfastapi

EXPOSE 8001

# Health check
HEALTHCHECK --interval=30s --timeout=30s --start-period=5s --retries=3 \
  CMD curl -f http://localhost:8001/health || exit 1

# Start FastAPI with uvicorn - Using the correct entry point from PM2
CMD ["sh", "-c", "cd backend && uvicorn user_management_api:app --host ${USER_API_HOST:-0.0.0.0} --port ${USER_API_PORT:-8001} --workers ${USER_API_WORKERS:-2}"]
