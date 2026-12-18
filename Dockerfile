ARG NODE_BASE_IMAGE=node:22-bookworm-slim
ARG PYTHON_BASE_IMAGE=python:3.12-slim
ARG APT_MIRROR=
ARG PLAYWRIGHT_DOWNLOAD_HOST=
ARG PIP_INDEX_URL=https://pypi.org/simple

FROM ${NODE_BASE_IMAGE} AS frontend-build
WORKDIR /build/frontend
COPY frontend/package.json frontend/pnpm-lock.yaml frontend/pnpm-workspace.yaml ./
RUN corepack enable && pnpm install --frozen-lockfile
COPY frontend/ ./
COPY shared/sehuatang_reply_messages.json /build/shared/sehuatang_reply_messages.json
RUN pnpm run build

FROM ${PYTHON_BASE_IMAGE} AS runtime
ARG APT_MIRROR
ARG PLAYWRIGHT_DOWNLOAD_HOST
ARG PIP_INDEX_URL

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_CONFIG_DIR=/app/data/configs \
    LOG_DIR=/app/data/logs

WORKDIR /app

RUN if [ -n "$APT_MIRROR" ]; then \
        for f in /etc/apt/sources.list /etc/apt/sources.list.d/*.sources; do \
            [ -e "$f" ] && sed -i \
                -e "s|https\?://deb.debian.org|$APT_MIRROR|g" \
                -e "s|https\?://security.debian.org|$APT_MIRROR|g" "$f" || true; \
        done; \
    fi \
    && apt-get update \
    && apt-get install -y --no-install-recommends curl libatomic1 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt /app/backend/requirements.txt
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r /app/backend/requirements.txt
RUN PLAYWRIGHT_DOWNLOAD_HOST="${PLAYWRIGHT_DOWNLOAD_HOST}" \
    python -m playwright install --with-deps chromium

COPY backend /app/backend
COPY shared /app/shared
COPY scraper /app/scraper
COPY --from=frontend-build /build/frontend/dist /app/backend/app/static

RUN mkdir -p /app/data/configs /app/data/logs

EXPOSE 18642
VOLUME ["/app/data"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:18642/api/init/config >/dev/null || exit 1

CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "18642"]
