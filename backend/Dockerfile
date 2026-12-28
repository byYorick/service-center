FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app

# WeasyPrint system libraries and Cyrillic font (docs/07-printing.md)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpango-1.0-0 \
    libpangoft2-1.0-0 \
    libharfbuzz-subset0 \
    libcairo2 \
    libgdk-pixbuf-2.0-0 \
    libffi-dev \
    shared-mime-info \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml constraints.txt ./
RUN pip install -c constraints.txt . && pip check

COPY apps apps
COPY config config
COPY manage.py .
RUN rm apps/common/management/commands/seed_demo.py

RUN adduser --disabled-password --gecos "" appuser \
    && mkdir -p /app/media /app/staticfiles \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2"]


# Optional local OCR for the workshop. The default image keeps its original runtime.
FROM runtime AS with-ocr
USER root
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng     && rm -rf /var/lib/apt/lists/*
USER appuser

FROM runtime AS browser-tests
USER root
RUN pip install -c constraints.txt factory-boy && pip check
COPY --chown=appuser:appuser tests tests
USER appuser

FROM runtime AS production
