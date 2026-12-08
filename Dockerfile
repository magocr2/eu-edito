# =====================================================================
# Stage 1: Download & Extract Static FFmpeg 9.1 GPL ("Gauss")
# =====================================================================
FROM alpine:3.20 AS ffmpeg9
RUN apk add --no-cache curl tar xz
WORKDIR /dl
RUN ARCH="$(uname -m)" && \
    if [ "$ARCH" = "aarch64" ]; then \
      FF_URL="https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-n9.1-latest-linuxarm64-gpl-9.1.tar.xz"; \
    else \
      FF_URL="https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-n9.1-latest-linux64-gpl-9.1.tar.xz"; \
    fi && \
    curl -fsSL -o ffmpeg.tar.xz "$FF_URL" && \
    mkdir -p /extracted && \
    tar -xf ffmpeg.tar.xz -C /extracted --strip-components=1

# =====================================================================
# Stage 2: Node 22 LTS + HyperFrames 0.10.15 + GSAP + Pinned Headless Shell
# =====================================================================
FROM node:22-bookworm-slim AS node_deps
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl unzip && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY package.json package-lock.json* ./
RUN npm install --omit=dev --no-audit --no-fund && \
    mkdir -p /opt/hf_browser && \
    (HYPERFRAMES_CACHE_DIR=/opt/hf_browser npx hyperframes browser ensure || true) && \
    chmod -R a+rX /opt/hf_browser

# =====================================================================
# Stage 3: Production Runtime (Python 3.11 + FFmpeg 9.1 + HyperFrames)
# =====================================================================
FROM python:3.11-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PORT=8090 \
    HF_HOME=/tmp/hf_cache \
    HYPERFRAMES_BROWSER_PATH=/usr/bin/chromium \
    PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium \
    HYPERFRAMES_CHROME_SANDBOX=0 \
    HYPERFRAMES_CACHE_DIR=/tmp/hf_cache_hyperframes \
    CONTAINER=true \
    PRODUCER_LOW_MEMORY_MODE=true \
    HYPERFRAMES_RENDER_LOCK=off

RUN apt-get update && apt-get install -y --no-install-recommends \
    chromium \
    libgbm1 libnss3 libatk-bridge2.0-0 libdrm2 libxcomposite1 \
    libxdamage1 libxrandr2 libcups2 libasound2 libpangocairo-1.0-0 \
    libxshmfence1 libgtk-3-0 \
    fontconfig fonts-liberation fonts-noto-core fonts-noto-color-emoji fonts-dejavu-core \
    libglib2.0-0 libgl1 libgomp1 ca-certificates && \
    rm -rf /var/lib/apt/lists/*

COPY --from=ffmpeg9 /extracted/bin/ffmpeg /usr/local/bin/ffmpeg
COPY --from=ffmpeg9 /extracted/bin/ffprobe /usr/local/bin/ffprobe
COPY --from=node_deps /usr/local/bin/node /usr/local/bin/node
COPY --from=node_deps /opt/hf_browser /opt/hf_browser

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --from=node_deps /app/node_modules ./node_modules
COPY package.json ./package.json
COPY backend ./backend
COPY web ./web
COPY fonts ./fonts
COPY assets ./assets

RUN mkdir -p /usr/share/fonts/eu-edito && cp -r ./fonts/* /usr/share/fonts/eu-edito/ && fc-cache -fv && \
    ffmpeg -version | head -n 2 && node -v && \
    (chromium --headless=new --no-sandbox --disable-gpu --dump-dom about:blank >/dev/null 2>&1 && echo CHROMIUM_OK || echo CHROMIUM_FAIL)

EXPOSE 8090
CMD ["python", "backend/server.py"]
