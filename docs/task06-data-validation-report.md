# Task06 数据校验报告

- **校验对象**: `backend/data/xingce.db`（正式库，全程以 sqlite3 `mode=ro` URI 打开 + `PRAGMA query_only=ON`，只读，未修改任何 .db）
- **校验脚本**: `scripts/verify_data_task06.py`（保留，可复跑：`backend\.venv\Scripts\python.exe scripts\verify_data_task06.py`）
- **原始结果 JSON**: `docs/task06-results.json`
- **语料根目录**: `data/source/xingcezhenti`（解析器：`backend/app/services/parser.py` 的 `parse_corpus`）
- **校验时间**: 2026-12-11

## 总体结论

| # | 检查项 | 结果数字 | 判定 |
|---|--------|---------|------|
| 1 | 原始 qid 数量 | 431 份试卷、8418 个题次、3370 个唯一 qid | ✅ 通过 |
| 2 | 入库数量 | questions 3371 = active 3370 + archived 1（qid=q1 测试种子）；exam_papers 438（7 archived）；paper_questions 8418；question_versions 3564；question_materials 1383；question_images 5604 | ✅ 通过 |
| 3 | 重复题数量 | 同 qid 多行 0 组；同 (source_id, source_qid) 多行 0 组；同 normalized_hash 跨多 qid 0 组 | ✅ 通过 |
| 4 | 缺失答案数量 | 全库 1 条（qid=q1，archived 测试种子）；active 中 0 条 | ✅ 通过 |
| 5 | 缺失解析数量 | 全库 1 条（qid=q1，archived 测试种子）；active 中 0 条 | ✅ 通过 |
| 6 | 图片路径有效性 | question_images 5604 行，5604 个文件全部存在于 `data/source/xingcezhenti` 下；0 孤儿、0 坏外键 | ✅ 通过 |
| 7 | 材料和小题关联 | question_materials 1383 行全部 question_id 有效、content 非空；paper_questions 带 material_key 2178 行全部有对应材料行；0 孤儿材料 | ✅ 通过 |
| 8 | 题目版本完整性 | 3370 个 corpus 题目全部有版本、version_no 连续 1..N、无重复 (question_id, version_no)、最新版本 hash 与 question 行一致 0 不符；仅 q1（测试种子）无版本 | ✅ 通过 |
| 9 | 蒸馏记录关联 | distill_tasks 0 行、distill_results 0 行，表均存在，孤儿引用 0 | ✅ 通过（空表校验通过） |
| 10 | 知识卡关联 | knowledge_cards / knowledge_relations / question_knowledge / knowledge_points 表均存在，均为 0 行，引用完整性校验通过 | ✅ 通过（空表校验通过） |

**总体判定：全部 10 项通过，无数据异常。**

---

## 逐项明细

### 1. 原始 qid 数量

**检查口径**: `sys.path` 加入 `backend` 后调用 `app.services.parser.parse_corpus(Path("data/source/xingcezhenti"))`，对全部 `ParsedPaper` 的 `ParsedQuestion.qid` 求并集；并统计题次（occurrences，逐 paper 计数）。

| 指标 | 数字 |
|------|------|
| 解析出的试卷文件数 | 431 |
| 题次合计（含跨卷重复 qid 的出现次数） | 8418 |
| 唯一 qid 数 | **3370** |

### 2. 入库数量

**检查口径**: `SELECT COUNT(*)` 及 `is_archived=1` 过滤、`status` 分组（SQL 见脚本第 2 节）。

| 表 | 总数 | archived | active |
|----|------|----------|--------|
| questions | **3371** | 1（qid=q1，status=archived，测试种子） | 3370（status=active 3370） |
| exam_papers | 438 | 7 | 431 |
| paper_questions | 8418 | — | — |
| question_versions | 3564 | — | — |
| question_materials | 1383 | — | — |
| question_images | 5604 | — | — |

**与语料对账**: questions.active(3370) = 唯一 qid(3370) ✅；paper_questions(8418) = 语料题次(8418) ✅；exam_papers.active(431) = 解析试卷数(431) ✅。q1 为人工测试种子，不计入语料，符合预期。

### 3. 重复题数量

**检查口径**:
- 同 qid 多行：`GROUP BY qid HAVING COUNT(*) > 1`（含 archived 行）。
- 同 (source_id, source_qid) 多行：`GROUP BY source_id, source_qid HAVING COUNT(*) > 1`。
- 同内容多 qid：`GROUP BY normalized_hash HAVING COUNT(DISTINCT qid) > 1`。

| 检查 | 数字 |
|------|------|
| 同 qid 多行分组 | **0**（多余行 0） |
| 同 (source_id, source_qid) 多行 | 0 |
| 同 normalized_hash 跨多 qid 分组 | **0** |

无重复题。异常明细：无。

### 4. 缺失答案数量

**检查口径**: `SELECT COUNT(*) FROM questions WHERE answer IS NULL OR TRIM(answer) = ''`（另按 `is_archived=0` 复核 active 口径）。

| 口径 | 数字 |
|------|------|
| 全库 | **1** |
| 仅 active | **0** |

异常明细（全库仅 1 条，即测试种子）: qid=q1（archived）。预期内，不判异常。

### 5. 缺失解析数量

**检查口径**: `SELECT COUNT(*) FROM questions WHERE explanation IS NULL OR TRIM(explanation) = ''`（另按 active 复核）。

| 口径 | 数字 |
|------|------|
| 全库 | **1** |
| 仅 active | **0** |

异常明细（全库仅 1 条，即测试种子）: qid=q1（archived）。预期内，不判异常。

### 6. 图片路径有效性

**检查口径**: 遍历 question_images 全部 5604 行，对每行 `path` 按相对路径解析到 `data/source/xingcezhenti/` 下（另尝试仓库根作兜底），`os.path.isfile` 判断存在；附加检查 question_id 为空的孤儿行、question_id / material_id 外键悬挂。

| 检查 | 数字 |
|------|------|
| 图片行总数（全量，非抽样） | 5604 |
| 文件存在 | **5604** |
| 文件缺失 | **0** |
| question_id 为空的孤儿行 | 0 |
| question_id 悬挂引用 | 0 |
| material_id 悬挂引用 | 0 |

异常明细：无。

### 7. 材料和小题的关联

**检查口径**:
- `question_materials` 每行 `question_id` LEFT JOIN `questions` 检悬挂；`content` 空值检查。
- `paper_questions` 中 `material_key` 非空的行，按 `(question_id, material_key)` LEFT JOIN `question_materials` 检查是否有对应材料行。
- 孤儿材料：material 的 question_id 无任何 paper_questions 出现（按 DISTINCT question_id 统计）。

| 检查 | 数字 |
|------|------|
| question_materials 总行数 | 1383 |
| question_id 悬挂 | **0** |
| content 空的行 | 0 |
| paper_questions 带 material_key 的行 | 2178 |
| 其中无对应材料行 | **0** |
| 孤儿材料（question 无出卷关联） | **0** |

异常明细：无。

### 8. 题目版本完整性

**检查口径**:
- 每 question 聚合 `question_versions`：`COUNT(*)`、`MIN(version_no)`、`MAX(version_no)`、`COUNT(DISTINCT version_no)`；要求至少 1 个版本，且 `{version_no} == 1..N` 连续（即 min=1、max=n、distinct=n）。
- `(question_id, version_no)` 重复检查。
- 最新版本（`MAX(version_no)`）的 `normalized_hash`、`substantive_hash` 与 `questions` 行同列逐一比对。

| 检查 | 数字 |
|------|------|
| question_versions 总数 | 3564 |
| 有版本的题目 | 3370 / 3370（corpus 全覆盖） |
| 无版本的题目 | **1**（qid=q1，archived 测试种子，预期内） |
| version_no 不连续的题目 | **0** |
| 重复 (question_id, version_no) 对 | 0 |
| 最新版本 hash 与 question 行不一致 | **0** |

异常明细：无（q1 无版本属测试种子预期行为）。

### 9. 蒸馏记录关联

**检查口径**: 确认 `distill_tasks` / `distill_results` / `ai_call_logs` 表存在；对 `distill_tasks.question_id→questions`、`distill_tasks.question_version_id→question_versions`、`distill_results.task_id→distill_tasks`、`distill_results.question_id→questions`、`distill_results.question_version_id→question_versions` 逐一 LEFT JOIN 检孤儿。

| 检查 | 数字 |
|------|------|
| distill_tasks 表存在 | ✅，行数 **0** |
| distill_results 表存在 | ✅，行数 **0** |
| ai_call_logs 表存在 | ✅ |
| 各类孤儿引用 | 全部 **0** |

当前无蒸馏数据，表结构与引用完整性校验通过（不适用业务数字，判「通过（空表）」）。

### 10. 知识卡关联

**检查口径**: 确认 `knowledge_cards` / `knowledge_relations` / `question_knowledge` / `knowledge_points` 表存在；`question_knowledge.question_id→questions`、`question_knowledge.point_id→knowledge_points`、`knowledge_relations` 的 `from_point_id` / `to_point_id` / `from_question_id` 逐一 LEFT JOIN 检孤儿。

| 检查 | 数字 |
|------|------|
| knowledge_cards 表存在 | ✅，行数 **0** |
| knowledge_relations 表存在 | ✅，行数 **0** |
| question_knowledge 表存在 | ✅，行数 **0** |
| knowledge_points 表存在 | ✅，行数 **0** |
| 各类孤儿引用 | 全部 **0** |

当前无知识卡数据，表结构与引用完整性校验通过（判「通过（空表）」）。

---

## 对账说明

- questions.active (3370) 与语料唯一 qid (3370) 一致；多出的 1 行为 archived 测试种子 q1，与库背景「1 条 archived qid=q1 测试种子」吻合。
- paper_questions (8418) 与语料题次 (8418) 一致；exam_papers.active (431) 与解析试卷数 (431) 一致，7 张 archived 试卷与库背景吻合。
- 其余各表计数与库背景基线（question_versions 3564 / question_materials 1383 / question_images 5604 / knowledge_cards 0 / distill_tasks 0）完全一致。
- 全部校验为只读：sqlite3 以 `file:...?mode=ro` URI 打开并执行 `PRAGMA query_only = ON`，未发生任何写操作。
