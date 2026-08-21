# ─────────────────────────────────────────────────────────────────────────────
# Stage: base — shared Python layer
# ─────────────────────────────────────────────────────────────────────────────
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# System dependencies required by some Python packages
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        curl \
        git \
        graphviz \
    && rm -rf /var/lib/apt/lists/*

# ─────────────────────────────────────────────────────────────────────────────
# Stage: builder — install all Python dependencies
# ─────────────────────────────────────────────────────────────────────────────
FROM base AS builder

# hatchling (the build backend) validates pyproject.toml's `readme` field
# exists at metadata-generation time, so it has to be copied in alongside
# pyproject.toml — not just at the final `COPY . .` in the dev stage below.
COPY pyproject.toml README.md ./
# Install all deps including dev/extras into a prefix we can copy later
RUN pip install --upgrade pip \
    && pip install -e ".[dev,parsing,embeddings,export]"

# ─────────────────────────────────────────────────────────────────────────────
# Stage: development — live-reload, all dev deps present
# ─────────────────────────────────────────────────────────────────────────────
FROM builder AS development

COPY . .
# Install the package in editable mode so src/ changes are picked up
RUN pip install -e ".[dev,parsing,embeddings,export]"

EXPOSE 8000
CMD ["uvicorn", "codeanalyzer.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]

# ─────────────────────────────────────────────────────────────────────────────
# Stage: test — identical to development, used by CI
# ─────────────────────────────────────────────────────────────────────────────
FROM development AS test

CMD ["pytest", "--tb=short", "-q"]

# ─────────────────────────────────────────────────────────────────────────────
# Stage: production — minimal runtime image, non-root user
# ─────────────────────────────────────────────────────────────────────────────
FROM base AS production

# Create non-root user
RUN groupadd --gid 1001 appgroup \
    && useradd --uid 1001 --gid appgroup --shell /bin/bash --create-home appuser

COPY pyproject.toml README.md ./
RUN pip install --upgrade pip \
    && pip install -e ".[parsing,embeddings,export]"

COPY --chown=appuser:appgroup src/ ./src/

USER appuser
EXPOSE 8000
CMD ["uvicorn", "codeanalyzer.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
