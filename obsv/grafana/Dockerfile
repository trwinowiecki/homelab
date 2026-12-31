FROM grafana/grafana:13.4.1@sha256:5733544633c2af3000acf7cb689848aaa9a87f8562d15e3f27b3f0f1341263a7
USER root
ENV GF_PATHS_PLUGINS=/opt/grafana-plugins
RUN mkdir -p /opt/grafana-plugins \
    && (grafana cli --pluginsDir /opt/grafana-plugins plugins install victoriametrics-logs-datasource \
        || grafana-cli --pluginsDir /opt/grafana-plugins plugins install victoriametrics-logs-datasource) \
    && chown -R 472:472 /opt/grafana-plugins
USER grafana
