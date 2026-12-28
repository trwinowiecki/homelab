FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b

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
