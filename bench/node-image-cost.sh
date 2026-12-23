#!/bin/sh
# Image cost on a clean node. Run inside a fresh Docker (containerd image
# store, overlayfs snapshotter) such as docker:dind, with GNU coreutils.
# For each image and trial: drop the kernel caches, time `docker pull`
# (download + extract), record the data layer's allocated/apparent bytes
# and inodes and the filesystem df/inode deltas, then time `docker rmi`
# (and the containerd garbage collection that follows).
# Usage: node-image-cost.sh <registry> <trials> <image:tag>...
REG=$1; TRIALS=$2; shift 2
SNAP=/var/lib/docker/containerd/daemon/io.containerd.snapshotter.v1.overlayfs/snapshots
now() { date +%s.%N; }
for img in "$@"; do
  ref="$REG/$img"
  for t in $(seq 1 "$TRIALS"); do
    docker rmi -f "$ref" >/dev/null 2>&1
    sync; echo 3 > /proc/sys/vm/drop_caches
    i0=$(df --output=iused /var/lib/docker | tail -1)
    b0=$(df -B1 --output=used /var/lib/docker | tail -1)
    s=$(now); docker pull -q "$ref" >/dev/null; sync; e=$(now)
    i1=$(df --output=iused /var/lib/docker | tail -1)
    b1=$(df -B1 --output=used /var/lib/docker | tail -1)
    layer=$(ls -d $SNAP/*/fs/tiles $SNAP/*/fs/data 2>/dev/null | head -1)
    alloc=$(du -s -B1 "$layer" | cut -f1)
    appar=$(du -s -B1 --apparent-size "$layer" | cut -f1)
    inodes=$(find "$layer" | wc -l)
    s2=$(now); docker rmi -f "$ref" >/dev/null; sync; e2=$(now)
    echo "$img trial=$t pull_s=$(awk "BEGIN{print $e - $s}") rmi_s=$(awk "BEGIN{print $e2 - $s2}") data_alloc=$alloc data_apparent=$appar data_inodes=$inodes df_used_delta=$((b1-b0)) df_inode_delta=$((i1-i0))"
  done
done
