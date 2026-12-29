# Behind 6, CPU installation. Build with: docker build -t behind6:local .
# The web stage builds the interface. The app stage holds the Python server and the built files.

FROM node:24-slim AS web

WORKDIR /build/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.13-slim AS app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    BEHIND6_DATA=/data

RUN groupadd --system behind6 \
    && useradd --system --gid behind6 --home-dir /app --shell /usr/sbin/nologin behind6 \
    && mkdir /data \
    && chown behind6:behind6 /data

WORKDIR /app

# requirements.txt pins the CPU onnxruntime package. This image has no GPU profile.
COPY requirements.txt ./
COPY starter/requirements.txt ./starter/requirements.txt
RUN pip install -r requirements.txt

# The player models are fetched here, so the running container needs no network.
COPY vision/__init__.py vision/models.py ./vision/
RUN python -m vision.models

COPY server ./server
COPY scoring ./scoring
COPY vision ./vision
COPY fixtures ./fixtures
COPY starter ./starter
COPY docs ./docs
COPY LICENSE ./
COPY --from=web /build/web/dist ./web/dist

USER behind6
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/session', timeout=4).status == 200 else 1)"]

CMD ["uvicorn", "server.main:app", "--host", "0.0.0.0", "--port", "8000"]
