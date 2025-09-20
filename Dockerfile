# Use Python 3.11 slim image as base
FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Create non-root user for security
RUN groupadd -r appuser && useradd -r -g appuser appuser

# Copy requirements first for better Docker layer caching
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY prom2json.py .
COPY README.md .

# Change ownership to non-root user
RUN chown -R appuser:appuser /app

# Switch to non-root user
USER appuser

# Expose default port
EXPOSE 8080

# Set default environment variables
ENV PROMETHEUS_URL=""
ENV METRICS=""
ENV PORT=8080
ENV HOST=0.0.0.0
ENV MINUTES_BACK=1440
ENV REFRESH_INTERVAL=300
ENV STEP=60s
ENV INCLUDE_LABELS=""
ENV VERBOSE=false

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import requests; requests.get(f'http://localhost:{PORT}/health', timeout=5)" || exit 1

# Default command
CMD python prom2json.py \
    --prometheus-url="${PROMETHEUS_URL}" \
    --metrics="${METRICS}" \
    --port="${PORT}" \
    --host="${HOST}" \
    --minutes-back="${MINUTES_BACK}" \
    --refresh-interval="${REFRESH_INTERVAL}" \
    --step="${STEP}" \
    ${INCLUDE_LABELS:+--include-labels="${INCLUDE_LABELS}"} \
    ${VERBOSE:+--verbose}
