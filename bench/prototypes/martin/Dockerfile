FROM ghcr.io/maplibre/martin:2.1.0
ARG FORMAT

COPY data/ /data/
COPY martin-${FORMAT}.yaml /config/martin.yaml
ENTRYPOINT ["/usr/local/bin/martin", "--config", "/config/martin.yaml"]
