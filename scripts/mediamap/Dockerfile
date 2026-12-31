FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76

WORKDIR /app

COPY mediamap_arr.py \
     mediamap_scan.py \
     mediamap_server.py \
     /app/scripts/

COPY mediamap/static/ /app/scripts/mediamap/static/

ENV MEDIAMAP_HOST=0.0.0.0 \
    MEDIAMAP_PORT=9927 \
    MEDIAMAP_MEDIA_ROOT=/data \
    MEDIAMAP_CACHE=/config/scan.json \
    PYTHONUNBUFFERED=1

EXPOSE 9927

CMD ["python3", "/app/scripts/mediamap_server.py"]
