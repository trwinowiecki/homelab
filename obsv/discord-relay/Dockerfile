FROM python:3.12-alpine@sha256:3ed2b2d6f92e4b4fce1ae0ea0e6759f05799626387ec288962e947565ab7d3dc
WORKDIR /app
COPY relay.py /app/relay.py
RUN chmod 644 /app/relay.py
ENV PYTHONUNBUFFERED=1
EXPOSE 8080
USER nobody
CMD ["python3", "/app/relay.py"]
