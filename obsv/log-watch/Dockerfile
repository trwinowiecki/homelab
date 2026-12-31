FROM python:3.12-alpine@sha256:3ed2b2d6f92e4b4fce1ae0ea0e6759f05799626387ec288962e947565ab7d3dc
WORKDIR /app
RUN apk add --no-cache tzdata \
    && pip install --no-cache-dir pyyaml
COPY watch.py levels.py /app/
RUN chmod 644 /app/*.py
ENV PYTHONUNBUFFERED=1
EXPOSE 8081
CMD ["python3", "/app/watch.py"]
