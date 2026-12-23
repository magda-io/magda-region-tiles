# syntax=docker/dockerfile:1.10
#
# magda-region-tiles: Martin serving the bundled region boundary archives.
#
# Targets:
#   full (default)  Martin + the eight bundled PMTiles archives in /data
#   slim            Martin only, for custom archives mounted read-only
#
# The archives aren't in Git. By default they are downloaded from the
# `data-v<DATA_VERSION>` GitHub release and checked against data/SHA256SUMS.
# To build from local archives instead:
#   docker build --build-arg DATA_SOURCE=local --build-context localdata=<dir> .

ARG MARTIN_IMAGE=ghcr.io/maplibre/martin:2.1.0
ARG DATA_SOURCE=release

# --- data from the GitHub release ------------------------------------------
FROM --platform=$BUILDPLATFORM alpine:3.22 AS data-release
ARG DATA_VERSION=1.0.0
ARG DATA_BASE_URL=https://github.com/magda-io/magda-region-tiles/releases/download/data-v${DATA_VERSION}
COPY data/SHA256SUMS /data/SHA256SUMS
RUN apk add --no-cache curl \
 && cd /data \
 && for f in $(awk '{print $2}' SHA256SUMS); do \
      curl -fsSL --retry 5 --retry-all-errors -o "$f" "$DATA_BASE_URL/$f"; \
    done \
 && sha256sum -c SHA256SUMS \
 && rm SHA256SUMS \
 && chmod 0444 /data/* && touch -d @0 /data/* /data

# --- data from a local directory (--build-context localdata=<dir>) ---------
FROM --platform=$BUILDPLATFORM alpine:3.22 AS data-local
COPY data/SHA256SUMS /data/SHA256SUMS
COPY --from=localdata *.pmtiles /data/
RUN cd /data && sha256sum -c SHA256SUMS && rm SHA256SUMS \
 && chmod 0444 /data/* && touch -d @0 /data/* /data

FROM data-${DATA_SOURCE} AS data

# --- server only ------------------------------------------------------------
FROM ${MARTIN_IMAGE} AS slim
LABEL org.opencontainers.image.source="https://github.com/magda-io/magda-region-tiles" \
      org.opencontainers.image.description="Read-only Martin tile server for MAGDA region boundary overlays" \
      org.opencontainers.image.licenses="Apache-2.0"
COPY --link config/martin.yaml /config/martin.yaml
USER 65532:65532
EXPOSE 3000
ENTRYPOINT ["/usr/local/bin/martin"]
CMD ["--config", "/config/martin.yaml"]

# --- server + bundled archives (default) ------------------------------------
FROM slim AS full
LABEL org.opencontainers.image.licenses="Apache-2.0 AND CC-BY-4.0"
COPY --link LICENSE DATA_LICENSES.md /licenses/
COPY --link --from=data /data/ /data/
