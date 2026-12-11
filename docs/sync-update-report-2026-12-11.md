# 行测题库增量更新报告（2026-12-11）

## 结论摘要

| 项目 | 结果 |
|---|---|
| 主仓库 / 上游最新 Commit | `3016728e6f8e07e335904b849435f2f116893e48`（主仓库与上游同一提交，上游无新提交） |
| 本次新增题目 | **0** |
| 本次实质修改题目 | **0** |
| 本次归档题目 | **1**（`q1`，历史测试种子数据，非真实题库 qid） |
| 蒸馏成功 | **0** |
| 蒸馏失败 | **0** |
| 蒸馏待审核 | **0** |
| 数据一致性 | **通过**（`ok: true`，6 项检查全 0 异常） |
| 用户历史（答题/错题/收藏） | 未写入、未删除任何行 |

一句话：远程题库相对本地已导入快照**没有任何题目新增、修改或删除**，因此没有触发 qid 级增量写入、没有重新蒸馏任何历史题目；本轮实际完成的是「把同步流程跑通并修复过程中暴露的 3 个真实缺陷 + 清理 2 处历史测试垃圾数据」。

---

## 1. 仓库检查

| 项目 | 结果 |
|---|---|
| 主仓库 | `0uzu0/xingcezhenti`，默认分支 `main` |
| 主仓库远端 HEAD | `3016728e6f8e07e335904b849435f2f116893e48`（2026-11-30 21:47:26 +0800，`chore: 占位文件调整为三个，问号并入末句`） |
| 上游仓库 | `ERRRC/xingcezhenti` |
| 上游最新提交 | 与主仓库同一 SHA（GitHub API `pushed_at=2026-11-30T13:47:39Z`） |
| 本地 staging | `xingce-platform\data\source\xingcezhenti`（`xingce-ai\data\source\xingcezhenti` 为 Junction），HEAD 与远端一致，工作树干净 |
| 结论 | **上游无新提交**，无需 `git pull`；本轮比对对象为同一 commit 的本地工作树 |

## 2. 本地数据库与远程差异

比对口径：解析远程语料生成快照 → 按 **qid** 对齐 → 逐字段比较内容（题干/选项/答案/解析），**不依赖哈希**（哈希仅用于版本记录）。

| 指标 | 数值 |
|---|---|
| 远程语料试卷 | 431 套（原先把 6 个模块 `README.md` 误当试卷，已跳过） |
| 远程题目出现次数 | 8,418 |
| 远程唯一 qid | 3,370 |
| 本地库 questions | 3,371（3,370 有效 + 1 已归档） |
| qid 新增 | 0 |
| qid 修改 | 0 |
| qid 删除（远程已无） | 1 → `q1`，归档而非物理删除 |

`q1` 说明：该记录来自早期测试种子（`stem="s"`、`answer` 为空），被试卷 id=69（`title="t"`、`source_sha="x"`）关联了 899 次（`seq=1..899`，全部指向同一 question）。它不是上游真实 qid，按「异常先保留旧版本」原则**归档**（`is_archived=1`），未物理删除，仍可回溯。

## 3. 按 qid 增量更新

- 新增 0 条、修改 0 条：导入器对 3,370 个 qid 全部判定 `unchanged`。
- 新建 `question_versions`：**0**（未对无变化题目产生任何新版本）。
- 对「内容逐字相同、仅哈希口径不同」的题目，采纳了远程语料的最新哈希，避免下一轮把历史口径差异误判为修改。
- 归档 1 条（`q1`），并清理其 899 条 `paper_questions` 重复关联；`paper_questions` 9,317 → **8,418**（与远程出现次数一致）。

## 4. AI 蒸馏

| 类别 | 数量 |
|---|---|
| 入队 | 0 |
| 成功 | 0 |
| 失败 | 0 |
| 待审核 | 0 |

原因：本轮无新增、无实质修改题目，**没有入队对象**；同时当前环境 `settings.ai_enabled=false`（无 `.env`、无 `XINGCE_AI_*` 环境变量，未配置可用模型），蒸馏服务按设计保留队列不执行。历史题目**未被重新蒸馏**。

## 5. 知识卡与知识关联

- `knowledge_cards` = 0、`knowledge_points` = 0、`knowledge_relations` = 0：库中尚无知识卡数据。
- 影响分析（`analyze_impact`）对本次变更集返回空集，因此没有知识卡/关联需要更新，也没有产生待审核变更。

## 6. 检索索引

| 索引 | 结果 |
|---|---|
| `question_fts` | 已重建，3,371 行（与 questions 一致） |
| `knowledge_fts` | 已重建，0 行（无知识卡） |

## 7. 历史记录保护

| 表 | 更新前 | 更新后 |
|---|---|---|
| `user_answers` | 0 | 0 |
| `wrong_questions` | 0 | 0 |
| `favorites` | 0 | 0 |

三张表本轮**没有任何写入或删除**（当前库中本就无记录）。更新前已做完整备份，任何一步失败都可用备份回滚。

## 8. 一致性检查

`consistency_check` 输出：

```
questions 3371 / unique_qid 3371 / paper_questions 8418 / papers 438 / versions 3564
empty_answer 0 / orphan_paper_questions 0 / duplicate_occurrences 0 / duplicate_sequences 0
ok: true
```

6 项检查全部通过，无异常项。

## 9. 异常与处置（本轮修复的真实缺陷）

同步首次运行即暴露 3 个代码缺陷和 2 处数据垃圾。全部按「先保留旧版本、不覆盖正式数据」处理：

1. **哈希把来源路径与材料计入 → 版本爆炸**（`backend\app\services\parser.py` `_finalize`）
   同一 qid 在 A/B 两卷出现、材料文本不同（437 vs 484 字符）时，192 个 qid 的哈希随出现位置变化，导入器误判为「内容变更」，一次同步写出 5,048 条垃圾版本（`question_versions` 3,564 → 8,655，库涨到 100MB）。
   修复：`normalized_hash` 只覆盖 题干+选项+答案+解析（材料改由 `QuestionMaterial` 单独按内容比对），`substantive_hash` 不再包含 `source_path`；目录移动改由 `sync_diff_service` 的路径比对发现。
   处置：从备份 `xingce_backup_before_schema_20261211_140423.db` 恢复并重跑 `scripts\upgrade_db.py`（ok，53 表），损坏库另存 `xingce_corrupted_versions_*.db`。

2. **版本号复用导致 UNIQUE 冲突**（`backend\app\services\importer.py` `_import_question`）
   同一 qid 在一次导入中被多次访问时，`row.versions` 看不到本次新增的版本，重复分配同一 `version_no` → `IntegrityError: UNIQUE constraint failed: question_versions.question_id, question_versions.version_no`，同步直接中断。
   修复：`db.flush()` 后从 DB 查询已存哈希与 `max(version_no)`，变更判定改用内容哈希 `normalized_hash`。

3. **共享材料在 A/B 卷之间来回翻转（非幂等）**（`backend\app\services\importer.py` `_material_for`）
   原先「内容不同就更新」，同一 `(question_id, material_key)` 每次导入都被重写成另一卷的变体。
   修复：仅在新内容**更长**时替换，收敛到最长变体；连续两次导入 0 变更（模拟验证 0 updates / 0 creates）。

4. **数据垃圾**：试卷 id=69（`title="t"`）挂 899 条 `paper_questions` 全指向 `q1`；6 个模块 `README.md` 被解析成空试卷。→ 7 套试卷归档、899 行重复关联删除。

## 10. 代码与测试变更

| 文件 | 变更 |
|---|---|
| `backend\app\services\parser.py` | 哈希口径修正（去掉 material / source_path）；`parse_corpus` 跳过 `README.md` |
| `backend\app\services\importer.py` | 版本号取 `max+1`、known_hashes 走 DB、材料「更长者胜」收敛 |
| `scripts\sync_corpus.py` | 新增：可复用的同步流水线（备份 → 仓库检查 → 快照比对 → 增量导入 → 归档 → 蒸馏入队 → 影响分析 → 重建索引 → 一致性 → 记录），支持 `--dry-run` / `--no-backup` / `--skip-network` |
| `backend\tests\test_task05_parser_qid_diff.py` | 目录移动用例改为「哈希不变，移动由路径比对发现」 |
| `backend\tests\test_task05_incremental_idempotency.py` | 新增 5 个回归用例：跨卷哈希一致、README 跳过、重复导入不产版本、材料收敛、内容变更只产 1 个版本 |

测试：`backend` 全量 `pytest tests` → **96 项：95 通过、1 跳过、0 失败**。

## 11. 备份与可回滚点

| 文件 | 说明 |
|---|---|
| `backend\data\xingce_backup_before_sync_20261211_141640.db` | 本次同步前完整备份（41 MB） |
| `backend\data\xingce_backup_before_schema_20261211_140423.db` | schema 升级前备份（40 MB，已用于从版本爆炸中恢复） |
| `backend\data\xingce_corrupted_versions_20261211_141448.db` | 版本爆炸时的损坏库（95 MB），仅留证 |

中间复跑产生的备份（`141241` / `141346` / `141524` / `141809` / `141841`、`before_schema_141449`）已清理，避免 40 MB 级别的冗余副本堆积。

## 12. 最终数字

- 新增：**0**
- 修改：**0**
- 归档：**1**（`q1` 测试种子）
- 蒸馏成功：**0**
- 蒸馏失败：**0**
- 蒸馏待审核：**0**

---

### 附注

- 同步记录：`sync_history` 保留 `1,2,3`（历史）+ `4`（本次语料导入）+ `5`（本次同步权威记录，含 diff/apply/impact/fts/consistency 明细）；复跑产生的中间记录已清理。
- 机器可读报告：`docs\sync-report-2026-12-11.json`（由 `scripts\sync_corpus.py --report-out` 生成，含 counts_before/after、git、github、diff、distill、fts、consistency）。
- 复跑验证：`scripts\sync_corpus.py --dry-run` → added 0 / modified 0 / deleted 0 / unchanged 3370 / hash_only_mismatch 0，说明当前库与远程语料完全对齐且流程幂等。
- `import_corpus` 报告中的 `materials: 294` 是「语料中 distinct (source_path, material_key) 数量」，不是本次变更数（该字段会被覆盖），真实材料行为 1,383 行、本轮 0 变更。
