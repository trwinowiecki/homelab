FROM timberio/vector:0.64.0-debian@sha256:7082f74b3b403057f75fdde4233a61e91c665b3c94106cd1792b86c2a5042a63
USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl python3 ca-certificates \
    && rm -rf /var/lib/apt/lists/*
# vector.yaml and health_poll.py are bind-mounted at runtime from this repo.
CMD ["--config", "/etc/vector/vector.yaml"]
