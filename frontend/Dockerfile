# ---- Stage 1: build (used by CI/CD or FRONTEND_BUILD_TARGET=full) ----
FROM node:22-alpine AS builder

WORKDIR /app

ENV HTTP_PROXY="" \
    HTTPS_PROXY="" \
    http_proxy="" \
    https_proxy="" \
    no_proxy="*"

COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --include=optional

COPY . .

ENV VITE_API_BASE=""
RUN npm run build

# ---- Base nginx serve stage ----
FROM nginx:alpine@sha256:62ff2089abf5a9ed33bd232895bef5e22f7bb4b200675cec49a5ebc48e3d4ac8 AS runtime-base

ARG VERSION=dev
ARG COMMIT=none
ARG BUILD_DATE=unknown

LABEL org.opencontainers.image.title="stock-bot-frontend" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${COMMIT}" \
      org.opencontainers.image.created="${BUILD_DATE}"

ENV TZ=Asia/Shanghai

COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80
ENTRYPOINT []
CMD ["nginx", "-g", "daemon off;"]

# ---- Stage 2a: runtime (local fast build using prebuilt dist/, skips node stage) ----
FROM runtime-base AS runtime
COPY dist/ /usr/share/nginx/html/

# ---- Stage 2b: full (default final stage for CI/CD multi-stage builds) ----
FROM runtime-base AS full
COPY --from=builder /app/dist/ /usr/share/nginx/html/
