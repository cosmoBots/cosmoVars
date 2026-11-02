# cosmovars service image (ADR-0011). Single process, SQLite on a volume (ADR-0009).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    COSMOVARS_DATA=/data

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir ".[service]" \
    && useradd --system --home /app cosmovars \
    && mkdir -p /data && chown cosmovars /data

USER cosmovars
VOLUME ["/data"]
EXPOSE 8080

CMD ["uvicorn", "cosmovars.service.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8080", "--workers", "1"]
