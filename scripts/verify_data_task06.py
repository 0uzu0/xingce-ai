# -*- coding: utf-8 -*-
"""Task06 数据校验脚本（严格只读）。

只读校验正式库 backend/data/xingce.db（sqlite3 以 mode=ro URI 打开），
逐项输出 10 项检查结果并把 Markdown 报告写入 docs/task06-data-validation-report.md。
不写库、不修改任何 .db 文件。

用法:
    backend\\.venv\\Scripts\\python.exe scripts\\verify_data_task06.py
"""
from __future__ import annotations

import json
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # D:\deepseek-chat\xingce-ai
BACKEND = ROOT / "backend"
DB_PATH = BACKEND / "data" / "xingce.db"
CORPUS_ROOT = ROOT / "data" / "source" / "xingcezhenti"
REPORT_PATH = ROOT / "docs" / "task06-data-validation-report.md"

sys.path.insert(0, str(BACKEND))

from app.services.parser import parse_corpus  # noqa: E402

MAX_SAMPLES = 20
results: dict[str, dict] = {}


def q(con: sqlite3.Connection, sql: str, params: tuple = ()) -> list[tuple]:
    return con.execute(sql, params).fetchall()


def one(con: sqlite3.Connection, sql: str, params: tuple = ()):
    return con.execute(sql, params).fetchone()[0]


def clip(samples, limit=MAX_SAMPLES):
    return samples[:limit]


# ---------------------------------------------------------------- 连接（只读）
con = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
con.row_factory = sqlite3.Row
print(f"[open] read-only: {DB_PATH}")
con.execute("PRAGMA query_only = ON")  # 双保险：连接级只读

tables = {r[0] for r in q(con, "SELECT name FROM sqlite_master WHERE type='table'")}

# ---------------------------------------------------------------- 1 原始 qid
print("[1] parsing corpus ...")
papers = parse_corpus(CORPUS_ROOT)
orig_occurrences = 0
orig_qids: set[str] = set()
per_paper_counts = []
for paper in papers:
    ids = {qq.qid for qq in paper.questions}
    orig_occurrences += len(paper.questions)
    orig_qids |= ids
    per_paper_counts.append((paper.relative_path, len(paper.questions)))
results["1_original_qid"] = {
    "papers": len(papers),
    "occurrences": orig_occurrences,
    "unique_qids": len(orig_qids),
}

# ---------------------------------------------------------------- 2 入库数量
total = one(con, "SELECT COUNT(*) FROM questions")
archived = one(con, "SELECT COUNT(*) FROM questions WHERE is_archived = 1")
active = total - archived
status_rows = q(con, "SELECT status, COUNT(*) FROM questions GROUP BY status")
paper_total = one(con, "SELECT COUNT(*) FROM exam_papers")
paper_arch = one(con, "SELECT COUNT(*) FROM exam_papers WHERE is_archived = 1")
pq_total = one(con, "SELECT COUNT(*) FROM paper_questions")
qv_total = one(con, "SELECT COUNT(*) FROM question_versions")
qm_total = one(con, "SELECT COUNT(*) FROM question_materials")
qi_total = one(con, "SELECT COUNT(*) FROM question_images")
results["2_db_counts"] = {
    "questions_total": total, "questions_active": active, "questions_archived": archived,
    "status_breakdown": {r[0]: r[1] for r in status_rows},
    "exam_papers": paper_total, "exam_papers_archived": paper_arch,
    "paper_questions": pq_total, "question_versions": qv_total,
    "question_materials": qm_total, "question_images": qi_total,
}

# ---------------------------------------------------------------- 3 重复题
dup_qid_rows = q(con, """
    SELECT qid, COUNT(*) c,
           SUM(CASE WHEN is_archived = 0 THEN 1 ELSE 0 END) active_c
    FROM questions GROUP BY qid HAVING c > 1 ORDER BY c DESC, qid
""")
dup_qids = [(r["qid"], r["c"], r["active_c"]) for r in dup_qid_rows]
dup_src = q(con, """
    SELECT qid, COUNT(*) c FROM questions
    GROUP BY source_id, source_qid HAVING c > 1
""")
dup_content = q(con, """
    SELECT normalized_hash, COUNT(*) c, COUNT(DISTINCT qid) dq,
           GROUP_CONCAT(qid) qids
    FROM questions WHERE normalized_hash IS NOT NULL
    GROUP BY normalized_hash HAVING dq > 1 ORDER BY dq DESC, c DESC
""")
dup_content_rows = [(r["normalized_hash"][:12], r["dq"], r["c"], r["qids"]) for r in dup_content]
results["3_duplicates"] = {
    "qid_multirow_groups": len(dup_qids),
    "qid_multirow_extra_rows": sum(c - 1 for _, c, _ in dup_qids),
    "source_pair_dups": len(dup_src),
    "same_content_multiqid_groups": len(dup_content_rows),
}

# ---------------------------------------------------------------- 4/5 缺答案/解析
miss_answer = one(con, "SELECT COUNT(*) FROM questions WHERE answer IS NULL OR TRIM(answer) = ''")
miss_answer_active = one(con, "SELECT COUNT(*) FROM questions WHERE (answer IS NULL OR TRIM(answer) = '') AND is_archived = 0")
miss_expl = one(con, "SELECT COUNT(*) FROM questions WHERE explanation IS NULL OR TRIM(explanation) = ''")
miss_expl_active = one(con, "SELECT COUNT(*) FROM questions WHERE (explanation IS NULL OR TRIM(explanation) = '') AND is_archived = 0")
ma_samples = [r["qid"] for r in q(con, "SELECT qid FROM questions WHERE answer IS NULL OR TRIM(answer) = '' ORDER BY qid")]
me_samples = [r["qid"] for r in q(con, "SELECT qid FROM questions WHERE explanation IS NULL OR TRIM(explanation) = '' ORDER BY qid")]
results["4_missing_answer"] = {"total": miss_answer, "active": miss_answer_active, "samples": ma_samples}
results["5_missing_explanation"] = {"total": miss_expl, "active": miss_expl_active, "samples": me_samples}

# ---------------------------------------------------------------- 6 图片路径
print("[6] checking image files ...")
img_rows = q(con, "SELECT id, question_id, material_id, qid, path FROM question_images")
missing_imgs, resolved_ok, ambiguous = [], 0, 0
for r in img_rows:
    p = (r["path"] or "").replace("\\", "/").strip()
    if not p:
        missing_imgs.append((r["id"], r["qid"], "<empty path>"))
        continue
    candidates = []
    if Path(p).is_absolute():
        candidates.append(Path(p))
    else:
        candidates.append(CORPUS_ROOT / p)
        candidates.append(ROOT / p)
    if any(c.is_file() for c in candidates):
        resolved_ok += 1
    else:
        missing_imgs.append((r["id"], r["qid"], p))
orphan_img = one(con, "SELECT COUNT(*) FROM question_images WHERE question_id IS NULL")
bad_fk_img_q = one(con, "SELECT COUNT(*) FROM question_images qi LEFT JOIN questions q ON q.id = qi.question_id WHERE qi.question_id IS NOT NULL AND q.id IS NULL")
bad_fk_img_m = one(con, "SELECT COUNT(*) FROM question_images qi LEFT JOIN question_materials m ON m.id = qi.material_id WHERE qi.material_id IS NOT NULL AND m.id IS NULL")
results["6_images"] = {
    "total_rows": len(img_rows), "exists": resolved_ok, "missing": len(missing_imgs),
    "orphan_question_null": orphan_img,
    "bad_fk_question": bad_fk_img_q, "bad_fk_material": bad_fk_img_m,
    "missing_samples": clip(missing_imgs),
}

# ---------------------------------------------------------------- 7 材料关联
bad_qm_fk = one(con, "SELECT COUNT(*) FROM question_materials m LEFT JOIN questions q ON q.id = m.question_id WHERE q.id IS NULL")
bad_qm_empty = one(con, "SELECT COUNT(*) FROM question_materials WHERE content IS NULL OR TRIM(content) = ''")
pq_with_key = one(con, "SELECT COUNT(*) FROM paper_questions WHERE material_key IS NOT NULL AND TRIM(material_key) <> ''")
pq_key_missing_mat = q(con, """
    SELECT pq.id, pq.question_id, pq.material_key, q.qid
    FROM paper_questions pq
    LEFT JOIN question_materials m
      ON m.question_id = pq.question_id AND m.material_key = pq.material_key
    LEFT JOIN questions q ON q.id = pq.question_id
    WHERE pq.material_key IS NOT NULL AND TRIM(pq.material_key) <> '' AND m.id IS NULL
""")
# 有材料行的题目里，material 行的 question_id 对应的题目是否仍存在于 paper_questions（关联面校验）
qm_without_pq = one(con, """
    SELECT COUNT(DISTINCT m.question_id) FROM question_materials m
    LEFT JOIN paper_questions pq ON pq.question_id = m.question_id
    WHERE pq.id IS NULL
""")
results["7_materials"] = {
    "question_materials_total": qm_total,
    "bad_fk_question": bad_qm_fk,
    "empty_content": bad_qm_empty,
    "paper_questions_with_material_key": pq_with_key,
    "paper_q_key_without_material": len(pq_key_missing_mat),
    "missing_samples": clip([(r["id"], r["question_id"], r["material_key"], r["qid"]) for r in pq_key_missing_mat]),
    "material_questions_without_paper_occurrence": qm_without_pq,
}

# ---------------------------------------------------------------- 8 版本完整性
print("[8] checking versions ...")
qv_stats = q(con, """
    SELECT question_id, COUNT(*) n, MIN(version_no) mn, MAX(version_no) mx,
           COUNT(DISTINCT version_no) dn
    FROM question_versions GROUP BY question_id
""")
qv_map = {r["question_id"]: r for r in qv_stats}
q_no_version = []
q_bad_range = []
dup_version_pairs = q(con, "SELECT question_id, version_no, COUNT(*) c FROM question_versions GROUP BY question_id, version_no HAVING c > 1")
hash_mismatch = []
latest_hash_rows = q(con, """
    SELECT v.question_id, v.version_no, v.normalized_hash, v.substantive_hash,
           q.normalized_hash q_norm, q.substantive_hash q_sub, q.qid
    FROM question_versions v
    JOIN (SELECT question_id, MAX(version_no) mx FROM question_versions GROUP BY question_id) t
      ON t.question_id = v.question_id AND t.mx = v.version_no
    JOIN questions q ON q.id = v.question_id
""")
for r in latest_hash_rows:
    mism = []
    if (r["normalized_hash"] or "") != (r["q_norm"] or ""):
        mism.append("normalized_hash")
    if (r["substantive_hash"] or "") != (r["q_sub"] or ""):
        mism.append("substantive_hash")
    if mism:
        hash_mismatch.append((r["qid"], r["question_id"], r["version_no"], ",".join(mism)))
for qid_row in q(con, "SELECT id, qid FROM questions"):
    st = qv_map.get(qid_row["id"])
    if st is None:
        q_no_version.append(qid_row["qid"])
    elif st["mn"] != 1 or st["dn"] != st["n"] or st["mx"] != st["n"]:
        q_bad_range.append((qid_row["qid"], st["mn"], st["mx"], st["n"], st["dn"]))
results["8_versions"] = {
    "question_versions_total": qv_total,
    "questions_with_versions": len(qv_stats),
    "questions_without_version": len(q_no_version),
    "no_version_samples": clip(q_no_version),
    "non_contiguous_questions": len(q_bad_range),
    "non_contiguous_samples": clip(q_bad_range),
    "dup_question_version_pairs": len(dup_version_pairs),
    "latest_hash_mismatch": len(hash_mismatch),
    "hash_mismatch_samples": clip(hash_mismatch),
}

# ---------------------------------------------------------------- 9 蒸馏记录
dt_exists = "distill_tasks" in tables
dr_exists = "distill_results" in tables
acl_exists = "ai_call_logs" in tables
dt_total = one(con, "SELECT COUNT(*) FROM distill_tasks") if dt_exists else None
dt_orphan_q = one(con, "SELECT COUNT(*) FROM distill_tasks t LEFT JOIN questions q ON q.id = t.question_id WHERE t.question_id IS NOT NULL AND q.id IS NULL") if dt_exists else None
dt_orphan_v = one(con, "SELECT COUNT(*) FROM distill_tasks t LEFT JOIN question_versions v ON v.id = t.question_version_id WHERE t.question_version_id IS NOT NULL AND v.id IS NULL") if dt_exists else None
dr_total = one(con, "SELECT COUNT(*) FROM distill_results") if dr_exists else None
dr_orphan_t = one(con, "SELECT COUNT(*) FROM distill_results r LEFT JOIN distill_tasks t ON t.id = r.task_id WHERE r.task_id IS NOT NULL AND t.id IS NULL") if dr_exists else None
dr_orphan_q = one(con, "SELECT COUNT(*) FROM distill_results r LEFT JOIN questions q ON q.id = r.question_id WHERE r.question_id IS NOT NULL AND q.id IS NULL") if dr_exists else None
dr_orphan_v = one(con, "SELECT COUNT(*) FROM distill_results r LEFT JOIN question_versions v ON v.id = r.question_version_id WHERE r.question_version_id IS NOT NULL AND v.id IS NULL") if dr_exists else None
results["9_distill"] = {
    "distill_tasks_table": dt_exists, "distill_results_table": dr_exists, "ai_call_logs_table": acl_exists,
    "distill_tasks": dt_total, "task_orphan_question": dt_orphan_q, "task_orphan_version": dt_orphan_v,
    "distill_results": dr_total, "result_orphan_task": dr_orphan_t, "result_orphan_question": dr_orphan_q,
    "result_orphan_version": dr_orphan_v,
}

# ---------------------------------------------------------------- 10 知识卡
kc_exists = "knowledge_cards" in tables
kr_exists = "knowledge_relations" in tables
qk_exists = "question_knowledge" in tables
kp_exists = "knowledge_points" in tables
kc_total = one(con, "SELECT COUNT(*) FROM knowledge_cards") if kc_exists else None
kr_total = one(con, "SELECT COUNT(*) FROM knowledge_relations") if kr_exists else None
qk_total = one(con, "SELECT COUNT(*) FROM question_knowledge") if qk_exists else None
kp_total = one(con, "SELECT COUNT(*) FROM knowledge_points") if kp_exists else None
qk_orphan_q = one(con, "SELECT COUNT(*) FROM question_knowledge k LEFT JOIN questions q ON q.id = k.question_id WHERE q.id IS NULL") if qk_exists else None
qk_orphan_p = one(con, "SELECT COUNT(*) FROM question_knowledge k LEFT JOIN knowledge_points p ON p.id = k.point_id WHERE p.id IS NULL") if qk_exists else None
kr_orphan = 0
if kr_exists:
    kr_orphan = one(con, """
        SELECT COUNT(*) FROM knowledge_relations r
        LEFT JOIN knowledge_points fp ON fp.id = r.from_point_id
        LEFT JOIN knowledge_points tp ON tp.id = r.to_point_id
        LEFT JOIN questions fq ON fq.id = r.from_question_id
        WHERE (r.from_point_id IS NOT NULL AND fp.id IS NULL)
           OR (r.to_point_id IS NOT NULL AND tp.id IS NULL)
           OR (r.from_question_id IS NOT NULL AND fq.id IS NULL)
    """)
results["10_knowledge"] = {
    "knowledge_cards_table": kc_exists, "knowledge_relations_table": kr_exists,
    "question_knowledge_table": qk_exists, "knowledge_points_table": kp_exists,
    "knowledge_cards": kc_total, "knowledge_relations": kr_total,
    "question_knowledge": qk_total, "knowledge_points": kp_total,
    "qk_orphan_question": qk_orphan_q, "qk_orphan_point": qk_orphan_p, "kr_orphan": kr_orphan,
}

con.close()

# ---------------------------------------------------------------- 输出
print(json.dumps({k: v for k, v in results.items()}, ensure_ascii=False, indent=1, default=str))
out = ROOT / "docs" / "task06-results.json"
out.write_text(json.dumps(results, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print(f"[done] results -> {out}")
