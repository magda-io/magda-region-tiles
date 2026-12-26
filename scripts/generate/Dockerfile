# Toolchain for generate_layer.sh: the versions the region tiles were made with.
FROM ghcr.io/osgeo/gdal:ubuntu-small-3.9.0
RUN apt-get update \
  && apt-get install -y --no-install-recommends ca-certificates g++ git libsqlite3-dev make nodejs unzip zlib1g-dev \
  && git clone --depth 1 --branch 2.55.0 https://github.com/felt/tippecanoe.git /tmp/tippecanoe \
  && make -C /tmp/tippecanoe -j4 \
  && make -C /tmp/tippecanoe install \
  && rm -rf /tmp/tippecanoe /var/lib/apt/lists/*
COPY add_fid.js generate_layer.sh /usr/local/bin/
ENTRYPOINT ["/usr/local/bin/generate_layer.sh"]
