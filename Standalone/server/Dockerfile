# Cabinet Builder web app: the stand-alone cabinet builder in a browser.
# Build from the repo root:  docker build -f Standalone/server/Dockerfile -t cabinet-builder .
FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    PORT=8077 DATA_DIR=/data EXPORT_DIR=/exports FLUIDNC=192.168.0.23 PUID=99 PGID=100 TZ=America/Toronto
WORKDIR /app
COPY . /app
RUN apt-get update && apt-get install -y --no-install-recommends tzdata && rm -rf /var/lib/apt/lists/* \
 && python -c "import sys; sys.path.insert(0, '/app/Standalone'); import cabinet_app; print('engine ok')"
VOLUME ["/data", "/exports"]
EXPOSE 8077
HEALTHCHECK --interval=60s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8077/api/schema', timeout=4)"
CMD ["python", "/app/Standalone/server/app_server.py"]
