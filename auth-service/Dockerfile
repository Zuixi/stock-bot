# ---- Stage 1: dependency install ----
FROM ghcr.io/astral-sh/uv:python3.13-alpine@sha256:66cfb8e0b8aca1decede4fddf5fecd750eea0b5f82dad20a8355b6e67f0b3982 AS builder

WORKDIR /app

ARG UV_INDEX="https://pypi.tuna.tsinghua.edu.cn/simple"
ENV UV_DEFAULT_INDEX="${UV_INDEX}" \
    UV_HTTP_TIMEOUT="120" \
    UV_LINK_MODE="copy"

COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv export --frozen --no-dev --format requirements-txt -o /tmp/requirements.txt \
    && uv pip install --system --compile-bytecode --requirement /tmp/requirements.txt

# ---- Stage 2: runtime ----
FROM python:3.13-alpine@sha256:1a63a53928ce53d2b0baf08092a703f4840ac5dfbd61fd48802dbf48e08c801e AS runtime

WORKDIR /app

ARG VERSION=dev
ARG COMMIT=none
ARG BUILD_DATE=unknown

LABEL org.opencontainers.image.title="stock-bot-auth-service" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${COMMIT}" \
      org.opencontainers.image.created="${BUILD_DATE}"

ENV PYTHONUNBUFFERED=1 \
    TZ=Asia/Shanghai \
    APP_VERSION="${VERSION}" \
    APP_COMMIT="${COMMIT}" \
    AUTH_WORKERS=1

RUN addgroup -S app && adduser -S app -G app && chown app:app /app

COPY --from=builder /usr/local/lib/python3.13/site-packages /usr/local/lib/python3.13/site-packages
COPY --from=builder /usr/local/bin/uvicorn /usr/local/bin/alembic /usr/local/bin/
RUN rm -rf /usr/local/lib/python3.13/site-packages/pip \
       /usr/local/lib/python3.13/site-packages/pip-*.dist-info \
       /usr/local/bin/pip*

COPY --chown=app:app . .
RUN python -m compileall -q /app/app

USER app

EXPOSE 8001

CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port 8001 --workers ${AUTH_WORKERS:-1} --loop uvloop --http httptools --proxy-headers --no-access-log"]
