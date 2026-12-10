"""Operational CLI: corpus import/consistency checks, server, distillation."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# Accept the conventional DATABASE_URL alias used by deployment tooling and
# smoke tests; config.py owns XINGCE_DATABASE_URL as the canonical name.
if os.getenv("DATABASE_URL") and not os.getenv("XINGCE_DATABASE_URL"):
    url = os.environ["DATABASE_URL"]
    os.environ["XINGCE_DATABASE_URL"] = url
    if url.startswith("sqlite:///") and os.name == "nt":
        # Normalise `sqlite:///D:/...` to the sqlite driver's absolute Windows form.
        raw = url[len("sqlite:///") :].replace("\\", "/")
        if len(raw) > 2 and raw[1] == ":":
            os.environ["XINGCE_DATABASE_URL"] = f"sqlite:///{raw}"
        # Keep the URL syntactically absolute for SQLAlchemy (sqlite:///D:/...),
        # but create the physical file using native Windows separators.
        db_path = Path(raw.replace("/", "\\"))
        db_path.parent.mkdir(parents=True, exist_ok=True)
        db_path.touch(exist_ok=True)

from app.config import settings
from app.observability import configure_logging


def _print(payload: object) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


def main() -> int:
    parser = argparse.ArgumentParser(prog="xingce-backend")
    sub = parser.add_subparsers(dest="command", required=True)
    import_cmd = sub.add_parser("import", help="import the real Markdown corpus")
    import_cmd.add_argument("source", nargs="?", default=None)
    check_cmd = sub.add_parser("check", help="consistency check of the persisted corpus")
    check_cmd.add_argument("source", nargs="?", default=None)
    serve = sub.add_parser("serve", help="start the FastAPI app")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    sub.add_parser("distill", help="show the distillation queue status")
    args = parser.parse_args()
    configure_logging()

    if args.command != "serve":
        from app.database import init_db

        init_db()

    if args.command == "import":
        from app.services.importer import import_corpus

        result = import_corpus(args.source)
        _print(result)
        return 0 if not result.get("errors") else 1

    if args.command == "check":
        from app.services.importer import consistency_check

        _print(consistency_check())
        return 0

    if args.command == "distill":
        from app.database import SessionLocal
        from app.services.ai_service import process_pending

        with SessionLocal() as db:
            _print(process_pending(db))
        return 0

    import uvicorn

    uvicorn.run("app.main:app", host=args.host, port=args.port, reload=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
