# syntax=docker/dockerfile:1

# ── Stage 1: install dependencies ─────────────────────────────────────
FROM python:3.12-slim AS builder

WORKDIR /build

COPY pyproject.toml .

# Install production dependencies only (no dev extras)
RUN pip install --no-cache-dir --prefix=/install . -i https://repo.guanmai.cn/repository/pypi-internal/simple

# ── Stage 2: runtime ─────────────────────────────────────────────────
FROM python:3.12.7 AS runtime-base

WORKDIR /app

# Copy installed packages from builder
COPY --from=builder /install/lib /usr/local/lib
COPY --from=builder /install/bin /usr/local/bin

# Copy application code
COPY alembic/ alembic/
COPY alembic.ini .
COPY app/ app/

# Create static directory (for uploaded images etc.)
RUN --mount=type=cache,target=/var/cache/apt \
    --mount=type=cache,target=/var/lib/apt/lists \
    \
    cat <<EOF > /etc/apt/sources.list.d/debian.sources && \
    apt-get update && \
    apt-get install -y --no-install-recommends \
        git locales tzdata vim \
    && \
    locale-gen zh_CN.UTF-8 en_US.UTF-8 && \
    ln -sf /usr/share/zoneinfo/Asia/Shanghai /etc/localtime && \
    echo "Asia/Shanghai" > /etc/timezone && \
    dpkg-reconfigure -f noninteractive tzdata && \
    mkdir -p static/images
Types: deb
# http://snapshot.debian.org/archive/debian/20241202T000000Z
URIs: https://repo.guanmai.cn/repository/debian
Suites: bookworm bookworm-updates
Components: main
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg

Types: deb
# http://snapshot.debian.org/archive/debian-security/20241202T000000Z
URIs: https://repo.guanmai.cn/repository/debian-security
Suites: bookworm-security
Components: main
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg
EOF

EXPOSE 8000

# Health check using the existing /health endpoint
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2", "--limit-max-request-size", "20971520"]
