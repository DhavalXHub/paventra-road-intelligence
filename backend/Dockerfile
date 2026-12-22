# Multi-stage Paventra build.
# INSTALL_YOLO=true  -> full local/private image (includes YOLOv8n + ultralytics + RDD2022 weights).
# INSTALL_YOLO=false -> public showcase deployment image (NO ultralytics, NO AGPL weights).
# LEAN=true          -> also leave out PyTorch and sentence-transformers, so the image fits a 512 MB free host
#                       (render.yaml). Only valid together with MODEL_ENABLED=false and AI_COPILOT_ENABLED=false.
ARG INSTALL_YOLO=true
ARG LEAN=false

# Stage 1: build the React app. VITE_API_URL is deliberately NOT set, so the browser calls the same origin that served
# the page (the API serves it, see FRONTEND_DIST_DIR below).
FROM node:22-slim AS frontend
WORKDIR /fe
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

# Stage 1b: select ML assets cleanly so no AGPL weights/wrappers enter the public image layers.
FROM python:3.12-slim AS ml-true
COPY ml /ml

FROM python:3.12-slim AS ml-false
COPY ml/dataset/synthetic_samples /ml/dataset/synthetic_samples

FROM ml-${INSTALL_YOLO} AS ml-assets

# Stage 2: the API image. Keep base steps 1-4 identical so CPU PyTorch/torchvision stays cached.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8000

# Install system dependencies for OpenCV headless
RUN apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install CPU PyTorch first to leverage Docker build cache (skipped for the lean free-host image)
ARG LEAN=false
RUN pip install --no-cache-dir --upgrade pip && \
    if [ "$LEAN" != "true" ]; then \
        pip install --no-cache-dir torch torchvision --extra-index-url https://download.pytorch.org/whl/cpu; \
    fi

# Conditional YOLO exclusion starts AFTER PyTorch cache layer
ARG INSTALL_YOLO=true

# Install backend dependencies (omit AGPL ultralytics packages when INSTALL_YOLO=false)
COPY backend/requirements.txt backend/constraints.txt /app/
RUN if [ "$INSTALL_YOLO" = "true" ] && [ "$LEAN" != "true" ]; then \
        pip install --no-cache-dir -r requirements.txt -c constraints.txt; \
    else \
        if [ "$LEAN" = "true" ]; then SKIP='ultralytics|sentence-transformers'; else SKIP='ultralytics'; fi && \
        grep -v -E "^[[:space:]]*($SKIP)" requirements.txt > /tmp/requirements.public.txt && \
        pip install --no-cache-dir -r /tmp/requirements.public.txt -c constraints.txt && \
        rm -f /tmp/requirements.public.txt; \
    fi

# OpenCV libs (used for image geometry / inspection frame decoding)
RUN apt-get update && apt-get install -y --no-install-recommends libxcb1 libgl1 \
    && rm -rf /var/lib/apt/lists/*

# Copy selected ML assets; verify SHA-256 weights only in INSTALL_YOLO=true builds.
COPY --from=ml-assets /ml /app/ml
RUN if [ "$INSTALL_YOLO" = "true" ]; then python /app/ml/weights/download_weights.py; fi

# Stored BDA snapshot (read at ../bda/outputs) and the Copilot document corpus (read at ../knowledge/corpus)
COPY bda/outputs /app/bda/outputs
COPY knowledge /app/knowledge

# Copy application code
COPY backend /app/backend
COPY --from=frontend /fe/dist /app/frontend_dist

WORKDIR /app/backend

# Run as an unprivileged user. Uploads and the Hugging Face cache (Copilot embedding model, downloaded on first
# use) are the only paths the app writes to; mount a persistent volume at UPLOAD_DIR if uploads stay on disk.
ENV HF_HOME=/app/.cache/huggingface \
    YOLO_CONFIG_DIR=/app/.config/Ultralytics \
    MPLCONFIGDIR=/tmp/matplotlib \
    FRONTEND_DIST_DIR=/app/frontend_dist
RUN mkdir -p uploads/reports uploads/completions uploads/inspections /app/data "$HF_HOME" "$YOLO_CONFIG_DIR" \
    && useradd --system --uid 10001 --home-dir /app paventra \
    && chown -R paventra:paventra /app/backend/uploads /app/data "$HF_HOME" "$YOLO_CONFIG_DIR"
USER paventra

EXPOSE 8000

# Liveness only. Readiness (database reachable and schema migrated) is /api/ready.
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
    CMD curl -fsS "http://localhost:${PORT:-8000}/api/health" || exit 1

# Applies database migrations, then starts the API (see docker-entrypoint.sh).
CMD ["sh", "/app/backend/docker-entrypoint.sh"]
