FROM python:3.12-alpine@sha256:3ed2b2d6f92e4b4fce1ae0ea0e6759f05799626387ec288962e947565ab7d3dc
WORKDIR /app
RUN apk add --no-cache tzdata \
    && pip install --no-cache-dir pyyaml
COPY exporter.py /app/exporter.py
RUN chmod 644 /app/exporter.py
ENV PYTHONUNBUFFERED=1
EXPOSE 9103
CMD ["python3", "/app/exporter.py"]
