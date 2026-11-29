# Multi-stage Dockerfile: Builds frontend static bundle, runs backend & serves frontend
FROM node:20-alpine AS frontend-builder
WORKDIR /app/web/ops-console

COPY web/ops-console/package*.json ./
RUN npm ci

COPY web/ops-console/ ./
RUN npm run build

# Production Python runner
FROM python:3.11-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend and shared modules
COPY shared/ ./shared/
COPY backend/ ./backend/
COPY agent/ ./agent/

# Copy built frontend assets
COPY --from=frontend-builder /app/web/ops-console/dist ./web/ops-console/dist

# Expose default port
EXPOSE 8000

ENV PYTHONUNBUFFERED=1
ENV P2P_PORT=8000
ENV P2P_HOST=0.0.0.0

CMD ["python", "-m", "backend.app"]
