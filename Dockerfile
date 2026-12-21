# Lotwise homeowner web app + agent endpoints (A2A, MCP) for Cloud Run.
# Build and run locally:  docker build -t lotwise . && docker run -p 8080:8080 lotwise
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    # Test mode unless a deploy sets LOTWISE_ENV=prod (it should not, until rows are signed off)
    LOTWISE_ENV=demo \
    LOTWISE_PARCEL_SOURCE=synthetic \
    OTEL_INSTRUMENTATION_A2A_SDK_ENABLED=false \
    PORT=8080

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY lotwise ./lotwise
RUN useradd --system --uid 10001 lotwise && chown -R lotwise /app
USER lotwise

EXPOSE 8080
# Cloud Run sets $PORT and terminates TLS in front of the container.
CMD ["sh", "-c", "exec uvicorn lotwise.web.app:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*' --no-server-header"]
