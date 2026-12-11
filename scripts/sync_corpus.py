"""Incremental corpus sync: remote question bank -> production DB.

Pipeline (safe by default: the DB is copied first, user history is never
touched, old versions are kept, nothing is deleted physically):

1. copy the database;
2. fetch the corpus repo and compare local HEAD / origin / GitHub API;
3. parse the corpus into a qid keyed snapshot and compare **content** with the
   database (hashes alone are not trusted, the legacy importer hashed
   differently);
4. adopt the corpus hashes for byte-identical questions, so the next run does
   not mistake a hash-format drift for a modification;
5. run the incremental importer (new versions only for real changes);
6. archive questions the corpus no longer has (archive, never delete);
7. enqueue distillation for added/modified questions only;
8. analyse knowledge-card impact, rebuild FTS, run the consistency check;
9. record a ``sync_history`` row and the last synced commit.

Usage::

    python scripts/sync_corpus.py --dry-run
    python scripts/sync_corpus.py
    python scripts/sync_corpus.py --no-backup --report-out sync-report.json
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND = PROJECT_ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import app.database  # noqa: F401,E402  (registers sqlite pragmas)
from sqlalchemy import func, select  # noqa: E402

from app.config import settings  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.models import (  # noqa: E402
    DistillTask,
    ExamPaper,
    Favorite,
    GithubRepository,
    KnowledgeCard,
    PaperQuestion,
    Question,
    QuestionImage,
    QuestionMaterial,
    QuestionVersion,
    SyncHistory,
    User,
    UserAnswer,
    WrongQuestion,
)
from app.services import search_service  # noqa: E402
from app.services.distill_service import enqueue  # noqa: E402
from app.services.importer import consistency_check, import_corpus  # noqa: E402
from app.services.knowledge_aggregation_service import analyze_impact  # noqa: E402
from app.services.parser import parse_corpus  # noqa: E402

ORIGIN_REPO = "0uzu0/xingcezhenti"
UPSTREAM_REPO = "ERRRC/xingcezhenti"


def git(staging: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(staging), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return (proc.stdout or "").strip()


def github_head(repo: str) -> dict:
    """Latest commit of ``repo``; a network failure is reported, not raised."""
    try:
        with urllib.request.urlopen(f"https://api.github.com/repos/{repo}", timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        branch = data.get("default_branch") or "main"
        with urllib.request.urlopen(
            f"https://api.github.com/repos/{repo}/commits/{branch}", timeout=20
        ) as resp:
            commit = json.loads(resp.read().decode("utf-8"))
        return {
            "repo": repo,
            "default_branch": branch,
            "pushed_at": data.get("pushed_at"),
            "head": commit.get("sha"),
            "message": (commit.get("commit") or {}).get("message", "").splitlines()[:1],
            "date": ((commit.get("commit") or {}).get("committer") or {}).get("date"),
        }
    except Exception as exc:  # noqa: BLE001 - sync must survive offline runs
        return {"repo": repo, "error": str(exc)[:300]}


def counts(db) -> dict:
    def one(model) -> int:
        return int(db.scalar(select(func.count()).select_from(model)) or 0)

    return {
        "questions": one(Question),
        "archived_questions": int(
            db.scalar(
                select(func.count()).select_from(Question).where(Question.is_archived.is_(True))
            )
            or 0
        ),
        "papers": one(ExamPaper),
        "paper_questions": one(PaperQuestion),
        "versions": one(QuestionVersion),
        "images": one(QuestionImage),
        "materials": one(QuestionMaterial),
        "users": one(User),
        "user_answers": one(UserAnswer),
        "wrong_questions": one(WrongQuestion),
        "favorites": one(Favorite),
        "knowledge_cards": one(KnowledgeCard),
        "distill_tasks": one(DistillTask),
        "sync_history": one(SyncHistory),
    }


def _norm(text: str | None) -> str:
    return " ".join((text or "").split())


def _content_equal(row: Question, item: dict) -> bool:
    if _norm(row.stem) != _norm(item["stem"]):
        return False
    if _norm(row.answer) != _norm(item["answer"]):
        return False
    if _norm(row.explanation) != _norm(item["explanation"]):
        return False
    db_opts = json.dumps(row.options_json, ensure_ascii=False, sort_keys=True) if row.options_json else ""
    new_opts = json.dumps(item["options"], ensure_ascii=False, sort_keys=True) if item["options"] else ""
    return _norm(db_opts) == _norm(new_opts)


def build_snapshot(papers) -> tuple[dict[str, dict], int]:
    """qid keyed snapshot; aborts when one qid hashes differently per paper."""
    corpus: dict[str, dict] = {}
    hash_seen: dict[str, set[str]] = {}
    occurrences = 0
    for paper in papers:
        for question in paper.questions:
            occurrences += 1
            hash_seen.setdefault(question.qid, set()).add(question.normalized_hash)
            corpus.setdefault(
                question.qid,
                {
                    "qid": question.qid,
                    "normalized_hash": question.normalized_hash,
                    "substantive_hash": question.substantive_hash,
                    "path": question.source_path,
                    "stem": question.stem,
                    "answer": question.answer,
                    "explanation": question.explanation,
                    "options": question.options,
                },
            )
    unstable = {qid: sorted(v) for qid, v in hash_seen.items() if len(v) > 1}
    if unstable:
        raise SystemExit(
            f"abort: {len(unstable)} qids have occurrence dependent hashes, e.g. {list(unstable)[:3]}"
        )
    return corpus, occurrences


def diff_snapshot(corpus: dict[str, dict], db_map: dict[str, Question]) -> dict:
    added = [qid for qid in corpus if qid not in db_map]
    modified = [
        qid for qid, item in corpus.items() if qid in db_map and not _content_equal(db_map[qid], item)
    ]
    deleted = [
        qid for qid in db_map if qid not in corpus and not db_map[qid].is_archived
    ]
    changed = set(added) | set(modified)
    return {
        "added": added,
        "modified": modified,
        "deleted": deleted,
        "unchanged": [qid for qid in corpus if qid not in changed],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--staging",
        type=Path,
        default=PROJECT_ROOT / "data" / "source" / "xingcezhenti",
        help="corpus checkout (default: data/source/xingcezhenti)",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=BACKEND / "data" / "xingce.db",
        help="production database file (default: backend/data/xingce.db)",
    )
    parser.add_argument("--report-out", type=Path, default=None, help="write the JSON report here")
    parser.add_argument("--dry-run", action="store_true", help="compare only, write nothing")
    parser.add_argument("--no-backup", action="store_true", help="skip the pre-sync database copy")
    parser.add_argument("--skip-network", action="store_true", help="skip the GitHub API check")
    args = parser.parse_args(argv)

    staging = args.staging.resolve()
    db_path = args.db.resolve()
    if not staging.is_dir():
        raise SystemExit(f"corpus checkout not found: {staging}")

    report: dict = {"started_at": datetime.now().isoformat(timespec="seconds")}
    report["dry_run"] = bool(args.dry_run)

    if not args.dry_run and not args.no_backup:
        backup = db_path.with_name(f"xingce_backup_before_sync_{datetime.now():%Y%m%d_%H%M%S}.db")
        shutil.copy2(db_path, backup)
        report["backup"] = str(backup)

    db = SessionLocal()
    report["counts_before"] = counts(db)

    # 1. repository state -------------------------------------------------
    git(staging, "fetch", "--all", "--prune", "--tags")
    head = git(staging, "rev-parse", "HEAD")
    origin_main = git(staging, "rev-parse", "origin/main")
    report["git"] = {
        "staging": str(staging),
        "head": head,
        "origin_main": origin_main,
        "up_to_date": head == origin_main,
        "dirty": bool(git(staging, "status", "--porcelain")),
        "recent_commits": git(staging, "log", "-5", "--format=%H|%ci|%s").splitlines(),
    }
    if not args.skip_network:
        report["github"] = {
            "origin": github_head(ORIGIN_REPO),
            "upstream": github_head(UPSTREAM_REPO),
        }

    # 2. snapshot + diff --------------------------------------------------
    papers = parse_corpus(staging)
    corpus, occurrences = build_snapshot(papers)
    rows = list(db.scalars(select(Question)))
    db_map = {row.qid: row for row in rows}
    diff = diff_snapshot(corpus, db_map)

    report["diff"] = {
        "corpus_papers": len(papers),
        "corpus_occurrences": occurrences,
        "corpus_unique_qids": len(corpus),
        "db_questions": len(rows),
        "added": len(diff["added"]),
        "modified": len(diff["modified"]),
        "deleted": len(diff["deleted"]),
        "unchanged": len(diff["unchanged"]),
        "added_qids": sorted(diff["added"])[:20],
        "modified_qids": sorted(diff["modified"])[:20],
        "deleted_qids": sorted(diff["deleted"])[:20],
    }
    report["hash_only_mismatch"] = len(
        [
            qid
            for qid, item in corpus.items()
            if qid in db_map
            and db_map[qid].normalized_hash
            and db_map[qid].normalized_hash != item["normalized_hash"]
        ]
    )
    if args.dry_run:
        report["counts_after"] = report["counts_before"]
        report["finished_at"] = datetime.now().isoformat(timespec="seconds")
        _emit(report, args.report_out)
        db.close()
        return 0

    # 3. adopt corpus hashes for identical content ------------------------
    for qid in diff["unchanged"]:
        row = db_map[qid]
        item = corpus[qid]
        row.substantive_hash = item["substantive_hash"]
        row.normalized_hash = item["normalized_hash"]
        if row.source_file_path != item["path"]:
            row.source_file_path = item["path"]
        latest = db.scalar(
            select(QuestionVersion)
            .where(QuestionVersion.question_id == row.id)
            .order_by(QuestionVersion.version_no.desc())
        )
        if latest is not None:
            latest.substantive_hash = item["substantive_hash"]
            latest.normalized_hash = item["normalized_hash"]
            latest.qid = row.qid
    report["baseline_adopted"] = len(diff["unchanged"])
    db.flush()
    db.commit()

    # 4. incremental import ----------------------------------------------
    report["import"] = import_corpus(staging, db=db)
    db.commit()

    # 5. archive questions the corpus dropped -----------------------------
    archived: list[str] = []
    for qid in diff["deleted"]:
        row = db_map[qid]
        row.is_archived = True
        row.archived_at = datetime.now()
        row.status = "archived"
        archived.append(qid)
    db.flush()

    # 6. distill queue (added + modified only) ---------------------------
    enqueued = 0
    for qid in diff["added"] + diff["modified"]:
        row = db_map.get(qid) or db.scalar(select(Question).where(Question.qid == qid))
        if row is None:
            continue
        latest = db.scalar(
            select(QuestionVersion)
            .where(QuestionVersion.question_id == row.id)
            .order_by(QuestionVersion.version_no.desc())
        )
        if enqueue(db, int(row.id), question_version_id=latest.id if latest else None) is not None:
            enqueued += 1
    db.flush()
    db.commit()

    def status_count(*statuses: str) -> int:
        return int(
            db.scalar(
                select(func.count())
                .select_from(DistillTask)
                .where(DistillTask.status.in_(statuses))
            )
            or 0
        )

    report["distill"] = {
        "enqueued": enqueued,
        "pending": status_count("pending"),
        "success": status_count("success"),
        "failed": status_count("failed"),
        "review_required": status_count("review_required", "review"),
        "model_configured": bool(settings.ai_enabled),
    }

    # 7. knowledge-card impact -------------------------------------------
    changed_ids = [
        db_map[qid].id
        for qid in diff["modified"] + diff["added"]
        if qid in db_map and not db_map[qid].is_archived
    ]
    impact = analyze_impact(db, changed_ids) if changed_ids else {"cards": [], "questions": []}
    db.commit()
    report["knowledge_impact"] = {
        "changed_questions": len(changed_ids),
        "cards_affected": len(impact.get("cards") or []),
        "cards_total": int(db.scalar(select(func.count()).select_from(KnowledgeCard)) or 0),
        "detail": impact,
    }

    # 8. indexes + consistency -------------------------------------------
    report["fts"] = search_service.rebuild_fts(db)
    consistency = consistency_check(db)
    report["consistency"] = consistency

    # 9. sync history -----------------------------------------------------
    repo = db.scalar(select(GithubRepository).order_by(GithubRepository.id))
    if repo is None:
        repo = GithubRepository(
            name=ORIGIN_REPO,
            full_name=ORIGIN_REPO,
            url=f"https://github.com/{ORIGIN_REPO}",
            branch="main",
            role="local",
        )
        db.add(repo)
        db.flush()
    report["repository_row"] = {"id": int(repo.id), "full_name": repo.full_name}

    history = SyncHistory(
        repository_id=repo.id,
        commit_sha=head,
        status="success",
        started_at=datetime.fromisoformat(report["started_at"]),
        finished_at=datetime.now(),
        summary_json={
            "diff": {
                "base_commit": head,
                "head_commit": origin_main,
                "summary": {
                    "added": len(diff["added"]),
                    "modified": len(diff["modified"]),
                    "deleted": len(diff["deleted"]),
                    "unchanged": len(diff["unchanged"]),
                    "archived": archived,
                },
                "questions": [{"qid": q, "change_type": "modified"} for q in sorted(diff["modified"])]
                + [{"qid": q, "change_type": "deleted"} for q in archived],
            },
            "apply": {
                "stats": {
                    "added": len(diff["added"]),
                    "modified": len(diff["modified"]),
                    "deleted": len(archived),
                    "unchanged": len(diff["unchanged"]),
                    "enqueued": enqueued,
                },
                "impact": report["knowledge_impact"]["detail"],
                "fts": report["fts"],
                "consistency": consistency,
            },
        },
    )
    db.add(history)
    db.flush()
    repo.last_sync_commit = head
    repo.last_synced_commit = head
    db.commit()

    report["counts_after"] = counts(db)
    report["sync_history_id"] = int(history.id)
    report["finished_at"] = datetime.now().isoformat(timespec="seconds")
    db.close()

    _emit(report, args.report_out)
    return 0 if consistency.get("ok") else 2


def _emit(report: dict, out: Path | None) -> None:
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if out is not None:
        out.write_text(text, encoding="utf-8")
    print(text[:4000])


if __name__ == "__main__":
    raise SystemExit(main())
