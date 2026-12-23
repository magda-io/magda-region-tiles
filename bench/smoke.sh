#!/usr/bin/env bash
# Probe a running tile server's HTTP behaviour.
# Usage: smoke.sh <base-url> [suffix]   e.g. smoke.sh http://127.0.0.1:3000 .pbf
B=$1
S=${2:-}
for p in /health /catalog /SA2_2021 / /_/metrics /config /reload /refresh /metrics \
  "/SA2_2021/12/3766/2459$S" "/SA2_2021/12/0/0$S" "/SA2_2021/13/0/0$S" \
  "/SA2_2021/12/99999/1$S" "/NOPE/1/1/1$S" "/SA2_2021/abc/1/1$S" "/SA2_2021/../SA1_2021/0/0/0$S"; do
  printf "%-34s " "$p"
  curl -s -o /dev/null --path-as-is -w "%{http_code} %{content_type} %{size_download}\n" "$B$p"
done
T="/SA2_2021/12/3766/2459$S"
echo "--- GET $T (Accept-Encoding: gzip)"
curl -s -D - -o /dev/null -H 'Accept-Encoding: gzip' "$B$T" | tr -d '\r' | grep -iv '^date:'
echo "--- GET $T (identity)"
curl -s -D - -o /dev/null "$B$T" | tr -d '\r' | grep -i 'content-\|etag\|last-mod\|cache'
echo "--- HEAD $T"
curl -s -I "$B$T" | tr -d '\r' | grep -i 'HTTP\|content-length\|content-encoding'
ETAG=$(curl -s -D - -o /dev/null -H 'Accept-Encoding: gzip' "$B$T" | tr -d '\r' | awk -F': ' 'tolower($1)=="etag"{print $2}')
LM=$(curl -s -D - -o /dev/null "$B$T" | tr -d '\r' | awk -F': ' 'tolower($1)=="last-modified"{print $2}')
[ -n "$ETAG" ] && curl -s -o /dev/null -w "--- If-None-Match: %{http_code}\n" -H 'Accept-Encoding: gzip' -H "If-None-Match: $ETAG" "$B$T"
[ -n "$LM" ] && curl -s -o /dev/null -w "--- If-Modified-Since: %{http_code}\n" -H "If-Modified-Since: $LM" "$B$T"
for m in POST PUT DELETE OPTIONS; do curl -s -o /dev/null -w "--- $m %{http_code}\n" -X $m "$B$T"; done
curl -s -o /dev/null -w "--- DELETE /cache/SA2_2021 %{http_code}\n" -X DELETE "$B/cache/SA2_2021"
