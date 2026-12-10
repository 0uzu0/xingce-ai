# API 文档（/api/v1）

- Base URL：`/api/v1`（前端通过 `VITE_API_BASE_URL` 覆盖）
- 认证：`Authorization: Bearer <access_token>`，token 由 `POST /auth/login` 签发，默认有效期 60 分钟。
- 错误：统一返回 `{"detail": "<中文错误信息>"}`；业务错误码见 `app/errors.py`（`XingceError.code`）。
- 所有列表接口均返回真实数据库数据，不存在 mock 分支。

## 1. 系统

| 方法 | 路径 | 鉴权 | 说明 |
| --- | --- | --- | --- |
| GET | `/health` | 无 | `{status, questions, papers}`，用于存活检查与题库计数 |

## 2. 认证

| 方法 | 路径 | 鉴权 | 请求 | 响应 |
| --- | --- | --- | --- | --- |
| POST | `/auth/register` | 无 | `{email, password, full_name?, role?}` | `UserOut` |
| POST | `/auth/login` | 无 | `{email, password}` | `{access_token, token_type:"bearer", expires_in}` |
| GET | `/auth/me` | 用户 | — | `UserOut` |

`role` 取值 `student` / `admin`；`admin` 才能访问 `/admin/*` 与知识库写接口。

## 3. 题库与搜索

| 方法 | 路径 | 鉴权 | 参数 |
| --- | --- | --- | --- |
| GET | `/questions` | 无 | `q, module, second_level, qid, limit(1-200, 默认 20), offset(≥0)` |
| GET | `/search` | 无 | `q`（必填字符串，可为空）, `limit(1-200, 默认 20)` |

`/questions` 返回 `{total, items:[{id, qid, module, second_level, question_type, stem, options, answer, explanation, source}]}`。

`/search` 优先使用 SQLite FTS5（`trigram` 分词，支持中文子串），命中为空或查询长度 < 3 时回退到参数化 `LIKE` 模糊匹配；返回 `{query, items:[{id, qid, module, second_level, stem, snippet, score, source:"fts"|"like"}]}`。

## 4. 练习

| 方法 | 路径 | 请求 / 说明 |
| --- | --- | --- |
| POST | `/practice/sessions` | `{mode?, paper_id?, qid?, qids?, module?, second_level?, limit?, total_questions?, shuffle?}` → `ExamOut`（含 `session_id` 与题目列表） |
| GET | `/practice/sessions/{session_id}` | 恢复会话（含已答内容） |
| POST | `/practice/sessions/{session_id}/answers` | `{question_id?, answer, time_spent_seconds?}` → `{session_id, question_id, qid, answer, correct_answer, explanation, correct, is_correct, saved}`，用于逐题自动保存 |
| POST | `/practice/sessions/{session_id}/finish` | 交卷，写入 `user_answers` / `wrong_questions` / `study_records`，返回带 `score_json` 的 `ExamOut` |

## 5. 模拟考试

| 方法 | 路径 | 请求 / 说明 |
| --- | --- | --- |
| POST | `/exams` | `{title?, paper_id?, module?, question_count(1-200, 默认 20), seed?, shuffle?}` → `ExamOut` |
| GET | `/exams/{session_id}/report` | `{session_id, paper_id, total, answered, correct, accuracy, items[]}` |
| POST | `/exams/{session_id}/finish` | 同练习交卷，按 `paper_questions` 计分 |

## 6. 错题与收藏

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/wrong-questions?include_resolved=false` | 错题列表（含题干摘要、错误次数、最近错误时间） |
| POST | `/wrong-questions` | `{question_id?, reason?}` 手动加入错题本 |
| GET | `/wrong-questions/review?limit=20` | 复习队列（未掌握、按最近错误时间升序） |
| POST | `/wrong-questions/{wrong_id}/review` | `{correct?, note?, reason?}` 标记复习结果；`correct=true` 置 `resolved` |
| GET | `/favorites` | 收藏列表 |
| POST | `/favorites` | `{question_id}` 收藏（幂等） |
| DELETE | `/favorites/{question_id}` | 取消收藏 |

## 7. 统计

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/stats?days=30` | `{user_id, total_questions, total_answers, total_sessions, accuracy, answered, correct, by_module, trend[]}`，`trend` 为按日聚合的答题量与正确率 |

## 8. 知识库

读接口需登录，写接口需 `admin`。

| 方法 | 路径 | 请求 |
| --- | --- | --- |
| GET | `/knowledge/points` | 考点列表（`name, subject, level, parent_id`） |
| POST | `/knowledge/points` | `{name, description?, subject?, parent_id?, level?}` |
| GET | `/knowledge/cards?point_id=` | 知识卡列表（`title, content, status, version`） |
| POST | `/knowledge/cards` | `{point_id, title, content, status?, version?}` |
| GET | `/knowledge/relations?question_id=` | 知识关联（点-点、题-点、相似题） |
| POST | `/knowledge/relations` | `{from_point_id?, to_point_id?, from_question_id?, to_question_id?, relation_type, weight?}` |

## 9. AI 讲题

| 方法 | 路径 | 请求 / 说明 |
| --- | --- | --- |
| POST | `/tutor/ask` | `{question?, message?, question_id?, qid?, user_answer?, history[]}` → `{answer, source, sources[], model?, local, citations[], question_id?}` |

未配置模型（`model_configs` 为空或无可用 API Key）时不报错：返回本地检索式讲解（题干 + 官方解析 + 关联知识卡），`local=true`、`source="local"`，并在 `citations` 标注来源题号与知识卡。配置模型后自动走 OpenAI 兼容接口。

## 10. 后台管理（需 `admin`）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/admin/stats` | `{users, questions, papers, exams, sessions, answers, logs, distill_pending, repositories, occurrences}` |
| POST | `/admin/search/rebuild` | 重建 FTS5 索引，返回重建行数 |
| GET | `/admin/repos` | 仓库列表 |
| POST | `/admin/repos` | `{name?, full_name, url, branch?, role?}` 登记仓库（主仓库 `role=primary`，上游 `role=upstream`） |
| POST | `/admin/repos/{repo_id}/sync` | query `dry_run?`（默认 `false`）；先用 git 把 `repo.url` 克隆/快进到 `XINGCE_GITHUB_STAGING_PATH/<owner__repo>` 再导入，`changes[]` 会带上 `fetch`（含 `commit`、`branch`）与 `staging_import` 记录，并更新 `last_sync_commit` / `last_sync_at`；返回 `{commit, changes[], added, modified, unchanged, protected, applied}`；主仓库数据受保护，上游覆盖会被拒绝 |
| GET | `/admin/syncs` | 同步历史 |
| GET | `/admin/distill?status=pending` | 蒸馏任务列表 |
| POST | `/admin/distill/enqueue` | `{qid?|question_id?, priority?, prompt?}` 入队 |
| POST | `/admin/distill/process` | 处理队列；未配置模型时任务保持 `pending` 并返回原因，不会伪造蒸馏结果 |

## 11. 兼容与迁移说明

- 旧版原型（`xingce-platform`）的 `/api/*` 不带版本号，本仓库统一为 `/api/v1`。
- SQLite 为默认数据库；切换 PostgreSQL 只需设置 `DATABASE_URL=postgresql+psycopg://...` 并执行 `alembic upgrade head`，FTS5 检索会自动降级为 `LIKE`。
- 所有写接口幂等：重复导入/重复收藏/重复加入错题均不会产生重复记录。
