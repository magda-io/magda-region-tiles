FROM nginxinc/nginx-unprivileged:1.30.6-alpine
ARG ENCODING=raw
USER root
ADD tiles.tar /tiles/
COPY nginx.conf /etc/nginx/nginx.conf
COPY encoding-${ENCODING}.conf /etc/nginx/tiles-encoding.conf
USER 101
EXPOSE 3000
