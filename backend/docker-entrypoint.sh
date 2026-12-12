#!/bin/sh
# Container entrypoint: make the data volume usable, then drop privileges.
#
# The image runs the application as the unprivileged ``xingce`` user (uid
# 10001). A Docker named volume created by an older root-running image — or a
# bind mount on a NAS — is still owned by root, and SQLite then fails every
# write with "attempt to write a readonly database", which used to crash the
# API on startup. Starting as root just long enough to fix ownership keeps
# `docker compose up` working without manual chown steps.
set -e

DATA_DIR="${XINGCE_DATA_DIR:-/app/data}"

if [ "$(id -u)" = "0" ]; then
  mkdir -p "$DATA_DIR" 2>/dev/null || true
  if [ -d "$DATA_DIR" ]; then
    chown -R xingce:xingce "$DATA_DIR" 2>/dev/null \
      || echo "xingce-entrypoint: warning: could not chown $DATA_DIR (read-only mount?)" >&2
  fi
  if command -v gosu >/dev/null 2>&1; then
    exec gosu xingce "$@"
  fi
  echo "xingce-entrypoint: gosu missing, continuing as root" >&2
fi

exec "$@"
