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
    if ! chown -R xingce:xingce "$DATA_DIR" 2>/tmp/xingce-chown.err; then
      echo "xingce-entrypoint: warning: chown $DATA_DIR failed: $(cat /tmp/xingce-chown.err 2>/dev/null)" >&2
    fi
  else
    echo "xingce-entrypoint: warning: $DATA_DIR does not exist and could not be created" >&2
  fi

  if command -v gosu >/dev/null 2>&1; then
    # Prove the drop actually leaves a writable data dir, and say so loudly
    # before uvicorn starts, instead of surfacing as a bare 500 later.
    if ! gosu xingce sh -c 'touch "$0/.write-probe" && rm -f "$0/.write-probe"' "$DATA_DIR" 2>/dev/null; then
      echo "xingce-entrypoint: warning: $DATA_DIR is not writable by uid 10001; the API will start in read-only mode" >&2
      ls -ld "$DATA_DIR" >&2 || true
    fi
    exec gosu xingce "$@"
  fi
  echo "xingce-entrypoint: gosu missing, continuing as root" >&2
fi

exec "$@"
