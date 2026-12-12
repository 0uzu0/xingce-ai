#!/bin/sh
# Container entrypoint: make the data volume usable, then drop privileges.
#
# The image runs the application as the unprivileged ``xingce`` user (uid
# 10001). A Docker named volume created by an older root-running image — or a
# bind mount on a NAS — is still owned by root, and SQLite then fails every
# write with "attempt to write a readonly database", which used to crash the
# API on startup. Starting as root just long enough to fix ownership keeps
# `docker compose up` working without manual chown steps.
#
# Some hosts (UGOS/Docker UIs, a compose ``user:`` override, Kubernetes
# ``runAsUser``) start the container as a uid of their choosing. Then the
# container is already unprivileged, cannot chown, and the only thing it can do
# is say clearly which uid needs the directory.
set -e

DATA_DIR="${XINGCE_DATA_DIR:-/app/data}"
# Allow the operator to align ownership with a uid the platform forces on the
# container, e.g. XINGCE_RUN_UID=10000 XINGCE_RUN_GID=10000.
RUN_UID="${XINGCE_RUN_UID:-10001}"
RUN_GID="${XINGCE_RUN_GID:-10001}"

# A directory can look writable to os.access and still fail for SQLite, so
# probe with an actual write. $0 is the directory when this runs.
probe_write() {
  sh -c 'touch "$0/.write-probe" && rm -f "$0/.write-probe"' "$DATA_DIR" 2>/dev/null
}

if [ "$(id -u)" = "0" ]; then
  mkdir -p "$DATA_DIR" 2>/dev/null || true
  if [ -d "$DATA_DIR" ]; then
    if ! chown -R "$RUN_UID:$RUN_GID" "$DATA_DIR" 2>/tmp/xingce-chown.err; then
      echo "xingce-entrypoint: warning: chown $DATA_DIR failed: $(cat /tmp/xingce-chown.err 2>/dev/null)" >&2
    fi
  else
    echo "xingce-entrypoint: warning: $DATA_DIR does not exist and could not be created" >&2
  fi

  if command -v gosu >/dev/null 2>&1; then
    if ! gosu "$RUN_UID:$RUN_GID" sh -c 'touch "$0/.write-probe" && rm -f "$0/.write-probe"' "$DATA_DIR" 2>/dev/null; then
      echo "xingce-entrypoint: warning: $DATA_DIR is not writable by uid $RUN_UID:$RUN_GID; the API will start in read-only mode" >&2
      ls -ld "$DATA_DIR" >&2 || true
    fi
    exec gosu "$RUN_UID:$RUN_GID" "$@"
  fi
  echo "xingce-entrypoint: gosu missing, continuing as root" >&2
  exec "$@"
fi

# Already unprivileged: this uid cannot repair ownership, so report precisely
# what has to change on the host instead of letting SQLite fail later.
CUR_UID="$(id -u)"
CUR_GID="$(id -g)"
if [ -d "$DATA_DIR" ] && ! probe_write; then
  echo "xingce-entrypoint: warning: running as uid $CUR_UID:$CUR_GID but $DATA_DIR is not writable by it." >&2
  echo "xingce-entrypoint: fix on the host: sudo chown -R $CUR_UID:$CUR_GID <host path mounted at $DATA_DIR>" >&2
  echo "xingce-entrypoint: or remove any 'user:' override so the entrypoint starts as root and can chown it." >&2
  ls -ld "$DATA_DIR" >&2 || true
fi

exec "$@"
