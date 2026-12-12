# syntax=docker/dockerfile:1
# Multi-stage build:
#   stage 1 (builder) installs dependencies into an isolated venv,
#   stage 2 (runtime) carries only the venv + application code and runs as a
#   non-root user. backend/.dockerignore keeps dev artefacts (tests/, *.db,
#   .venv/, data/) out of the build context, so no user data is baked in.

FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build
COPY requirements.txt ./requirements.txt
RUN python -m venv /opt/venv \
    && /opt/venv/bin/python -m pip install --upgrade pip \
    && /opt/venv/bin/python -m pip install -r requirements.txt

FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    XINGCE_DATA_DIR=/app/data \
    PATH="/opt/venv/bin:${PATH}"

# git is required by the GitHub repository sync (clone/fetch staging copy);
# ca-certificates is needed for HTTPS clones and model API calls.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates gosu \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --home /app --shell /usr/sbin/nologin xingce \
    && mkdir -p /app/data \
    && chown -R xingce:xingce /app/data

WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY --chown=xingce:xingce . /app

# The entrypoint starts as root only to repair ownership of the mounted data
# volume (a volume created by an older root-running image stays root-owned),
# then drops to uid 10001. Without it an upgrade fails with SQLite's
# "attempt to write a readonly database" and the API crash-loops.
# Container entry scripts for the worker / scheduler containers. They are
# baked in instead of bind-mounted from the host: a host checkout extracted
# with a restrictive umask (root:root 0600) made `python /opt/worker.py` fail
# with `[Errno 13] Permission denied` when the platform runs containers as an
# unprivileged uid.
COPY --chown=xingce:xingce entrypoints/ /opt/entrypoints/
RUN chmod 0755 /opt/entrypoints/*.py /app/docker-entrypoint.sh
ENTRYPOINT ["/app/docker-entrypoint.sh"]

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
