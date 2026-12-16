FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /workspace

RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements-lock.txt /workspace/backend/requirements-lock.txt
RUN pip install --no-cache-dir --only-binary :all: --require-hashes \
      -r /workspace/backend/requirements-lock.txt

COPY backend /workspace/backend
COPY scripts /workspace/scripts

RUN addgroup --system --gid 10001 appgroup \
    && adduser --system --uid 10001 --ingroup appgroup --no-create-home appuser \
    && mkdir -p /var/lib/retiro-storage \
    && chown -R appuser:appgroup /workspace /var/lib/retiro-storage

USER appuser
WORKDIR /workspace/backend
EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=3s --start-period=15s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)" || exit 1

CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
