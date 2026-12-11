# 专项任务05 — 后端流水线审计报告

- **审计员**：t05-audit-be（只读审计，未修改 `backend/app/` 下任何文件）
- **仓库**：`D:\deepseek-chat\xingce-ai`（FastAPI + SQLAlchemy + SQLite），审计对象为**当前工作树**（`git status` 显示大量未提交变更，与 HEAD 不同）
- **审计日期**：2026-12-11
- **方法**：逐函数阅读 `backend/app/services/{parser,importer,sync_diff_service,github_service,sync_facade,distill_service,distill_worker,knowledge_aggregation_service,publish_service,admin_config_service}.py`、`backend/app/models.py`、`backend/app/api/v1/router.py`、`main.py`、`config.py`、`observability.py`，对需求逐条 grep 反证（"字段/函数是否存在调用点"），并跑 task05 测试 + 一个**只写 `.e2e/` 临时 SQLite** 的探针脚本实测端点行为。
- **边界**：生产库 `backend/data/xingce.db` 全程未读写；探针库为 `.e2e/probe_task05.db`（已删除）。

**判定统计（10 类需求）：PASS 3 / PARTIAL 5 / FAIL 2。**

---

## 0. 实测数字（先给结论）

| 项目 | 命令 / 方式 | 结果 |
|---|---|---|
| task05 测试 | `backend\.venv\Scripts\python.exe -X utf8 -m pytest backend\tests -k "task05" -q -rs` | **28 passed, 1 skipped, 90 deselected**，0 failed |
| 被跳过用例 | 同上 `-rs` | `backend\tests\test_task05_sync_diff.py:196: corpus not prepared`（`test_apply_diff_failure_keeps_old_version` 因 `db.info["corpus"]` 从未被设置而**永久 skip**） |
| `POST /admin/sync` 实测 | `.e2e/probe_t05_backend.py`（临时 SQLite） | **新仓库：`TypeError: register_repository() takes from 3 to 5 positional arguments but 6 were given`（500）；已注册仓库：`BadRequestError: name or full_name/url is required`（400）** → 该端点**两种输入都必失败** |
| `UpdateReport` 是否被写入 | 同一探针 + 全仓 grep | 跑完 sync 流程后 `update_reports` 行数 = **0**；全仓 `record_report` 只有定义与测试调用，**生产链路 0 调用** |
| 定时同步 | 全仓 grep `AUTO_SYNC|auto_sync` | 只有 `backend/app/config.py:35` 定义（未被任何代码引用）+ 历史审计文档提及；`main.py:26-49` lifespan 只做建表/FTS/建管理员，**无 scheduler/后台循环** |

---

## 1. 核对表（10 行）

| # | 需求 | 判定 | 证据（文件:行） | 缺口 |
|---|---|---|---|---|
| 1 | 数据源管理：主仓库/Fork/上游/分支/手动与定时同步/记录 `base_commit` | **PARTIAL** | 模型 `models.py:768-786`（`name/full_name/url/branch/role/last_sync_commit/enabled/config_json`）；注册 `router.py:486-494` → `github_service.py:98-106`；手动同步 `router.py:497-502` → `github_service.py:117-208`；`POST /admin/sync` `router.py:960-962` → `sync_facade.py:13-44` | **`POST /admin/sync` 恒失败（P1-3）**；**定时同步零实现（P2-1）**；`role` 只是字符串，**无 Fork 血缘字段**（无 parent/fork_of）；`base_commit` 不落库（P2-3） |
| 2 | 差异检测：commit diff + 内容 hash 双通道、Markdown 解析、稳定 qid、六类变更判定、移动不算修改 | **PASS** | 解析 `parser.py:18-27,121-145,152-272`；快照+文件 SHA `sync_diff_service.py:48-67`；commit 区间 diff + 8 字段 qid 级比较与分类 `sync_diff_service.py:70-154`（`modified/answer_changed/explanation_changed/image_changed/dir_moved`，`109-137`）；commit 双快照对比 `sync_diff_service.py:164-198` | 仅 `dir_moved ≠ modified` 这一条依赖 `path` 变化 + 三个 hash 全等（`129-133`），语义正确；无实质缺口 |
| 3 | 增量入库：新增→入库+蒸馏；修改→留旧版+新版+重蒸馏；删除→归档；**仅格式变化不重蒸馏** | **PASS** | `importer.py:122-242`（`changed = bool(known_hashes) and current_hash not in known_hashes`，`148-158`；新版本 `version_no=max+1` `163-169`）；`normalized_hash`/`substantive_hash` 分离 `parser.py:126-145`；归档只置 `is_archived` `sync_diff_service.py:248-251`；移动不重蒸馏 `:293-295` | 归档后用户侧是否过滤 `is_archived` 未在本需求内验证（用户答题/错题/收藏三张表确实零改动，见用例 `test_task05_sync_diff.py:171-187`） |
| 4 | 异步任务：字段齐全、状态机、并发、去重、重试、断点续跑、暂停/恢复/取消、指定题重处理 | **PARTIAL** | 字段 `models.py:840-877`；去重 `distill_service.py:34-45`；worker `distill_worker.py:111-155`；重试 `:152-153`；`run_pending` `:158-204`；暂停/恢复/取消 `:228-260`；`recover_interrupted` `:285-306`；指定题 `:263-282`；端点 `router.py:510-656` | **并发参数未实现（P2-2）**；`review_required` 从不置位（P1-1）；`cancelled` 可作用于 success 任务（P3-2）；无 `task_id/qid/version/times` 列名（P3-1）；重启不自动续跑（P2-9） |
| 5 | 逐题蒸馏标准 JSON 十段 + 缺答案/缺图/不确定/解析疑似有误→`review_required` | **FAIL** | 十段只作为**聚合字段别名** `knowledge_aggregation_service.py:32-43`（`point/question_model/key_features/reasoning/official_solution/quick_solution/mistakes/mother_question/boundaries/relations`） | **无任何十段结构校验**：`distill_worker.py:136-145` 只要 client 返回 dict 就 `status="success"`，返回 `{"raw_markdown": ...}`（`:73-74`）也算成功；`review_required` 全服务层只有 3 处（`distill_service.py:39` 去重列表、`distill_worker.py:18` ACTIVE 列表、`:182` 统计计数器），**没有任何赋值点**；缺答案/缺图检测不存在 |
| 6 | 知识聚合：标准考点 ID；同名合并且不误合并；卡片保留 ID/版本/qid/题目版本/Prompt/模型/审核状态 | **PARTIAL** | 合并规则 `knowledge_aggregation_service.py:294-316`（同 subject 内**规范化名精确相等**或 `aliases_json` **精确别名**）+ DB 约束 `models.py:328-332` `UniqueConstraint("subject","name")`；卡片字段 `models.py:362-386`；`KnowledgeSubject.code` `models.py:306-312` | **`standard_point_id` 存的是考点名**（`knowledge_aggregation_service.py:638-639` `str(name)[:128]`），**不是标准编码**（P2-7）；审核状态 `review_status` 有列，但**没有 API 能把版本置为 `approved`**（`review_card_version` `:739-785` 未暴露）→ 发布链路不可达（P1-2）；未审核卡片对普通用户可见（P2-10） |
| 7 | 知识变更影响分析与报告（哪些卡片 / 影响题目数） | **PARTIAL** | `analyze_impact` `knowledge_aggregation_service.py:671-736`：只沿 `QuestionKnowledge → KnowledgeCard` 反查，返回 `items(point_ids/card_ids/relation_ids)`、聚合 id 列表、`rebuild_required` | **只覆盖"题→卡"，无"考点→受影响题数"汇总**；**无报告产物**（无 Markdown/JSON 文件、无独立端点），影响题目数只在发布校验里当 `question_count` 出现（`publish_service.py:120`）（P2-8） |
| 8 | 待发布版本 + 自动校验（题量/qid/答案/图片/解析/JSON/来源/关联），**失败保留旧版** | **PARTIAL** | 批次 `publish_service.py:42-55`、模型 `models.py:887-901`；校验 `:58-127`；发布 `:130-230`；端点 `router.py:610-628` | **题量校验空转**：`validate_batch` 的 `expected_min_questions` 默认 0，`router.py:617-621` 也不传（P2-4）；**图片只 warning**（`:93-96`）；**JSON 校验结果被丢弃**（`:113` 解析后不判空，P2-6）；**来源校验缺失**（无 source/repo 校验）；`ok=False` 拒发布且不碰旧卡 ✓，但**逐卡无 SAVEPOINT → 部分覆盖后仍报 failed**（`:210-221`，P2-5） |
| 9 | 同步更新报告（Markdown/JSON，含新增/修改/归档/蒸馏成功失败待审核数） | **FAIL** | `record_report` `publish_service.py:233-261`（造 `UpdateReport` + `counts_json/distill_json/timing_json/exceptions_json/impact_json`）、`models.py:904-921`；`GET /admin/update-reports` `router.py:603-607` | **`record_report` 生产链路 0 调用**（全仓只 router import + 测试 `test_task05_update_approval.py:156`）；**无 Markdown/JSON 生成器**；`SyncReport`（`github_service.py:179-186`）只含 commit/files_changed；`docs/sync-report-2026-12-11.json`、`docs/sync-update-report-2026-12-11.md` 内容完整但**全仓无任何代码生成它们**（grep 文件名 0 命中）→ 系外部 Session 脚本产物（P1-4） |
| 10 | API Key 安全：库里/接口不明文回显，日志不落 key | **PASS** | `admin_config_service.py:47-59`（`mask_secret`）、`:62-76`（`mask_base_url` 去凭据）、`:79-87`（`resolve_api_key` **只从 `os.environ[config.api_key_env]` 现读**）、`:104-117`（`model_payload` 只回 `api_key_env`+`api_key_masked`）、`:531-563`（`build_settings_payload` 无 key）；模型 `models.py:946-960` **只有 `api_key_env`，无明文列**；日志 `observability.py:39-59` `SENSITIVE_KEYWORDS` 含 `api_key/authorization/secret/token` + `redact_sensitive`，`:62-87` `log_event` 先脱敏再入库；用例 `backend/tests/test_admin_config.py:55-56` 断言 `api_key_masked == "sk-****5678"` | 两处 P3 边角：`model_payload` 返回**未脱敏 base_url**（P3-5）；`test_model_config` 失败时回显上游 `response.text[:300]`（`:227`，P3-6） |

---

## 2. 真实缺口清单（P1 → P3）

> 每条含"证据 → 后果 → 修复建议 → 预估规模"。规模：XS(<30 行) / S(30~120 行) / M(1~2 天) / L(>2 天)。

### P1

**P1-1 蒸馏结果无十段校验，`review_required` 从不置位（需求 5 整体未交付）**
- 证据：`distill_worker.py:136-145` —— `result = client(payload)`；`if not isinstance(result, dict): raise`；随后直接 `task.status="success"` + `aggregate_task(db, task)`。client 在模型返回非 JSON 时给出 `{"raw_markdown": content}`（`:71-74`），同样判 success。`knowledge_aggregation_service.py:32-43` 的十段别名是**唯一**体现十段要求的地方，取不到值时静默用空串（`aggregate_task` 内 `row.get(...) or ""`），不报错、不降级。全服务层 grep `review_required` 仅 3 处，**无赋值**。
- 后果：任何模型输出（包括空、乱码、Markdown）都会进 `success` 并生成"十段全空"的知识卡；"不确定/解析疑似有误→待审核"完全没有落点，`review_required` 状态在库里永不可能出现。
- 修复：①在 `distill_worker._run_one` 加 `_validate_output(result)`：十段 key 全在、非空、`answer`/`explanation` 与 `input_json` 一致；②规则：`question.answer` 空 / 无 `question_images` / `result` 非 JSON / 含"疑似/不确定/无法确定"标记 → `status="review_required"` + `review_status="pending"`；③`aggregate_task` 遇 `status != "success"` 直接拒绝建卡。
- 规模：**M**（worker 60~90 行 + 聚合守卫 20 行 + 3 个新用例）。

**P1-2 发布链路不可达：卡片版本永远没有 `approved`，`POST /admin/publish` 恒失败**
- 证据：`publish_service.py:185-195` 只发布 `KnowledgeCardVersion.status.in_(("approved","published"))` 的最新版本，否则 `errors.append(f"card {card_id} has no approved version")`；而唯一能把版本置 approved 的 `review_card_version`（`knowledge_aggregation_service.py:739-785`）**没有任何路由**（`router.py` 全文无 `review_card_version`/`card_version` 命中），`GET/POST /knowledge/*`（`router.py:424-451`）只有 points/cards/relations 的增查。新卡由 `_create_pending_card`（`:615-668`）一律建成 `status="pending_review"`。
- 后果：从 API 视角**无法完成"审核 → 发布"**；端到端用例只能绕过 API 直接写库（`test_task05_e2e_real_corpus.py:116` `card_version.status = "approved"`、`test_task05_update_approval.py:81`）——测试绿灯掩盖了生产不可用。
- 修复：新增 `GET /admin/knowledge/pending`（待审核版本列表）+ `POST /admin/knowledge/versions/{version_id}/review`（`{"approved": bool}`，`AdminDep`），内部调 `review_card_version`；与前端 `KnowledgeReviewView.vue:109,128` 期望的契约对齐。
- 规模：**M**（2 端点 + schema + 4 用例）。

**P1-3 `POST /api/v1/admin/sync` 两种输入都必失败**
- 证据：`sync_facade.py:24-30` 以 **6 个位置参数**调 `github_service.register_repository(...)`，而签名是 `register_repository(db, name, url, branch="main", role="staging")`（`github_service.py:98-100`，5 参）；探针实测 `TypeError: ... but 6 were given`。仓库已存在时走 `sync_facade.py:32-35` → `raise BadRequestError("name or full_name/url is required")`，探针实测 400。
- 后果：一条"一键同步"入口 100% 报错；只有 `POST /admin/repos` + `POST /admin/repos/{id}/sync`（`router.py:486-502`）这条更绕的路可用。
- 修复：`sync_facade.sync` 改为 `repo = register_repository(db, name, url, payload.branch, payload.role)`，并对已存在仓库走 `sync_repository(db, repo, dry_run=...)`；补 2 个 TestClient 用例（新仓库/重复仓库）。
- 规模：**S**。

**P1-4 同步更新报告无生成链路（需求 9 未交付）**
- 证据：`publish_service.record_report`（`:233-261`）能造出含 `counts_json/distill_json/timing_json/exceptions_json/impact_json` 的 `UpdateReport`，但**全仓 0 调用**（`router.py` 仅 import，唯一调用方是测试）。同步主链路 `github_service.sync_repository` 只写 `SyncHistory.summary_json`（`:187-189`）；`sync_diff_service.record_sync_history`（`:301-337`）只写 `commit_sha/status/summary_json{diff,apply}`。**无任何 to_markdown / 写文件的代码**；`docs/sync-update-report-2026-12-11.md` 里的"蒸馏成功/失败/待审核 0、归档 1 个 q1"等字段后端不产出。
- 后果：运维拿不到可归档的报告；`GET /admin/update-reports` 永远空表（前端页因此恒空态，见 `docs/task05-audit-frontend.md:43`）。
- 修复：①`apply_diff` 收尾时组装 counts（from `apply_diff.stats`）+ distill 统计（`select status,count(*) from distill_tasks where question_id in changed`）→ `record_report(...)`；②加 `render_update_report_markdown(report)` + `GET /admin/update-reports/{id}?format=md|json`；③报表落 `docs/`/`data/reports/`。
- 规模：**M**（统计查询 50 行 + 渲染 80 行 + 端点 + 用例）。

### P2

**P2-1 定时同步零实现**
- 证据：`config.py:35` `AUTO_SYNC_ENABLED` 全仓无消费点；`main.py:26-49` lifespan 仅 `create_all/ensure_fts/ensure_admin`，无 `APScheduler`、无 `asyncio.create_task`、无线程；`router.py` 无定时配置端点；前端只在 localStorage 存开关（`docs/task05-audit-frontend.md:32`）。
- 后果：需求"手动与定时同步"只交付了手动半条；`last_sync_commit` 需人工推进。
- 修复：加 `app/scheduler.py`（APScheduler BackgroundScheduler，`interval` 由 `AUTO_SYNC_ENABLED`+`AUTO_SYNC_INTERVAL_MINUTES` 驱动，任务=对 `enabled&role in (upstream,main)` 的仓库逐个 `sync_repository`，互斥锁防重入），在 lifespan 启停；或交付 compose 侧独立 scheduler 容器。
- 规模：**M**。

**P2-2 并发未实现（形参是装饰）**
- 证据：`distill_worker.run_pending(db, limit, concurrency=1, ...)`（`:158-204`）内是单层 `for` 循环，`concurrency` 未被引用；`_claim` 的 `locked_by`（`:111-119`）虽能互斥多进程，但进程内始终串行；`router.py:530-555` 只在请求内跑 20 条。
- 后果：批量蒸馏吞吐 = 单线程 × 单请求，模型调用串行。
- 修复：`ThreadPoolExecutor(max_workers=concurrency)` + 每线程独立 Session（沿用 router 里的 session 工厂写法），`_claim` 已足够；补并发用例（断言不同 task 被不同 worker 领取）。
- 规模：**M**。

**P2-3 基准 commit 未落库，`base_commit` 只存在于死表**
- 证据：`SyncHistory`（`models.py:791-807`）**无 `base_commit`/`head_commit` 列**，只有 `commit_sha`；`sync_repository` 建 history 时（`:151`）根本没设 `commit_sha`；`record_sync_history`（`sync_diff_service.py:301-337`）只写 `commit_sha=head_commit`；带 `base_commit` 列的 `UpdateReport.base_commit`（`models.py:904-908`）所在表从不写入。
- 后果：需求"记录基准 commit"实际只留了 head 的字符串（还在 JSON 里），无法审计"A→B 同步了多少"。
- 修复：`SyncHistory` 增 `base_commit`/`head_commit` 列（迁移 + `models.py` 同步 `synonym` 兼容），`sync_diff_service.record_sync_history` 与 `github_service.sync_repository` 都写入。
- 规模：**S**。

**P2-4 发布校验的"题量"维度空转**
- 证据：`publish_service.py:72-73` 只有在 `expected_min_questions` 为真时才检查；`router.py:617-621` 的 `POST /admin/publish/validate` 只接 `batch_id`，`publish_batch` 内部也不传（`:130-230` 未出现该参数）。
- 后果：需求列出的"题量"校验项在生产路径上永远不触发；空批次（0 题）也能通过校验（`question_count:0, ok:true`）。
- 修复：`PublishValidateIn` 增 `expected_min_questions: int = 1`，router 透传；`publish_batch` 的 validator 闭包同样传。
- 规模：**XS~S**。

**P2-5 发布失败非原子：部分卡片已被覆盖，批次仍标 failed**
- 证据：`publish_batch`（`:130-230`）逐卡 `try/except`，出错时 `batch.status="failed"` 但**前面已成功写入的 `KnowledgeCard`/`Version` 没有回滚**（无 `db.begin_nested()`/SAVEPOINT），最后只在成功分支 `rebuild_index`（`:222-223`）。
- 后果：与"校验失败保留旧版本"语义冲突 —— 校验通过但发布中途失败，会出现"一半新一半旧"且无重试入口（`retry` 端点只有蒸馏的）。
- 修复：单卡 `with db.begin_nested():`，失败即回滚该卡；或先全量 dry-run 再单事务提交。
- 规模：**S**。

**P2-6 校验里的 JSON 检查结果被丢弃**
- 证据：`publish_service.py:112-113` `else: _json_loads(latest.content)` —— 返回值未被断言也未 append error；`_json_loads` 对坏 JSON 返回 `{}`（见同文件上半部定义）。
- 后果：需求"JSON 校验"项形同虚设，坏 JSON 卡片可通过校验。
- 修复：`parsed = _json_loads(latest.content); if not isinstance(parsed, dict) or not parsed: errors.append(...)`。
- 规模：**XS**。

**P2-7 `standard_point_id` 名不符实，且无"标准编码"链路**
- 证据：`knowledge_aggregation_service.py:638-639` `standard_point_id=str(name)[:128]`（存的是考点中文名）；`KnowledgeSubject.code`（`models.py:306-312`，`UniqueConstraint("code")`）与 `KnowledgePoint.subject_id`（`models.py:328-341`）**在聚合里都没被使用**（`_find_point` 只按 `subject` 文本 + `name` 匹配，`:294-316`）。
- 后果：对外承诺"标准考点 ID"，实际是可变中文名，改一次名就断链；跨学科同名考点靠 `subject` 文本隔离，同样脆弱。
- 修复：`KnowledgePoint` 增 `code`（学科 code + 序号），聚合时写入 `subject_code.point_code` 到 `standard_point_id`；保留 `name` 仅作显示。
- 规模：**M**。

**P2-8 影响分析缺"影响题目数"汇总与报告，且无独立端点**
- 证据：`analyze_impact`（`:671-736`）只从 `changed_question_ids` 反查 `QuestionKnowledge`；没有 `point → question` 反向统计；无 Markdown/JSON 输出；`router.py` 无 `/admin/impact*` 端点，只有 `POST /admin/sync/apply`（`:576-600`）顺带返回 `impact`。
- 后果：需求"知识变更影响分析与报告"只完成"哪些卡片受影响"的**内部数据结构**，"影响题目数"与"报告"缺失。
- 修复：`analyze_impact` 增加 `affected_question_count`（按 point_id 反查 `QuestionKnowledge` 去重）与 `markdown` 字段；新增 `GET /admin/impact?change_ids=`。
- 规模：**M**。

**P2-9 重启不自动续跑，`recover_interrupted` 靠人工触发**
- 证据：`main.py:26-49` lifespan 未调用 `recover_interrupted`；唯一调用点是 `router.py:530-555` 的 `POST /admin/distill/process` 与测试。
- 后果：进程崩溃后 `running` 任务永久悬挂（直到有人手动点"处理队列"）。
- 修复：lifespan 内 `with SessionLocal() as db: recover_interrupted(db)`（加开关，避免多实例重复执行）。
- 规模：**S**。

**P2-10 未审核卡片对普通用户可见（发布前泄漏）**
- 证据：`router.py:434-436` `GET /knowledge/cards` 只要求 `UserDep`（任意登录用户），`serialize.card_payload` = `as_dict(row)`（`serialization.py:132-133`）**吐出全部列**，含 `status="pending_review"` 的卡片正文与 `review_status`；`GET /knowledge/points`（`:424-426`）同理不过滤。
- 后果：需求 6/8 的"审核→发布"闸门在读取侧被绕过：用户能直接看到未审核、未发布的知识卡。
- 修复：非管理员请求强制 `status in ("published",)` / `review_status == "approved"`（service 层加参数，管理员可全量）。
- 规模：**S**。

### P3

**P3-1 任务表字段命名与需求不一致，且无耗时字段**
- 证据：`models.py:840-877` —— `id`（非 `task_id`）、`source_id`（非 `qid`）、`question_version_no`（非 `version`）、`model_name`/`prompt_version_name`、`error_message`（非 `error`）；**无 `times`/耗时列**；唯一带 `latency_ms` 的 `AiCallLog`（`models.py:1187-1204`）**无任何写入者**（全仓 grep 只有定义与 `__all__`）。
- 修复：加 `duration_ms` 列并在 `_run_one` 记录；`AiCallLog` 在 client 调用后落一行（provider=base_url host、task_id、latency、status）。
- 规模：**S**。

**P3-2 `cancel_task` 无状态守卫**
- 证据：`distill_worker.py:254-260` 直接把任何任务置 `cancelled`（对比 `pause_task:228-238` 会拒绝 `success/cancelled`）。
- 后果：可"取消"一个已成功、已聚合出卡的任务，状态自相矛盾。
- 规模：**XS**。

**P3-3 失败路径用例永久跳过**
- 证据：`test_task05_sync_diff.py:190-196` `corpus = db.info.get("corpus")` → `pytest.skip("corpus not prepared")`，`db.info` 从未被赋值。
- 后果："apply_diff 失败必须保留旧版本"这条 P1 级保障**没有可执行断言**（publish 侧有 `test_task05_update_approval.py:121-147` 覆盖）。
- 修复：把 `_make_repo`/`_original` 产物挂到 `db.info["corpus"]`，或改用参数传入语料 root。
- 规模：**XS**。

**P3-4 模型密钥只认全局 env，按模型配的 `api_key_env` 不生效**
- 证据：`distill_worker.py:42` `api_key = getattr(model, "api_key", None) or settings.ai_api_key`，而 `ModelConfig`（`models.py:946-960`）只有 `api_key_env`、无 `api_key` 属性 → 前半段恒 None。
- 后果：多模型/多供应商无法各自用不同 key（`admin_config_service.resolve_api_key` 明明已实现 env-name 解析，蒸馏链路没用它）。
- 修复：改为 `api_key = resolve_api_key(model) or settings.ai_api_key`。
- 规模：**XS**。

**P3-5 `model_payload` 返回未脱敏 `base_url`**
- 证据：`admin_config_service.py:104-117` 返回 `"base_url": config.base_url` 原值；`build_settings_payload`（`:531-563`）才用 `mask_base_url`。
- 后果：若某管理员把 `https://user:pass@host/v1` 填进去，凭据会经 `/admin/models` 回显（且进 SystemLog 的话已被 `redact_sensitive` 兜住，仅接口层）。
- 修复：`model_payload` 同时给 `base_url_masked`（或对非 owner 角色脱敏）。
- 规模：**XS**。

**P3-6 连通性测试回显上游错误体**
- 证据：`admin_config_service.py:222-228` `"error": response.text[:300]`。
- 后果：部分供应商会在 4xx 体里回显请求头/密钥片段。
- 修复：错误体只留状态码 + 前 80 字符，或先过 `redact_sensitive`。
- 规模：**XS**。

---

## 3. 已通过项的证据摘要

### 需求 2（差异检测）—— 真双通道，不是只比 commit
- 文件级：`sync_diff_service.snapshot_path`（`:48-67`）对每篇 md 算 `file_sha256` 并按 qid 收集 8 字段快照；`diff_snapshots`（`:70-154`）先做文件级 added/deleted/modified（按 SHA），再逐 qid 分类：`stem/options/material/normalized_hash` 变→`modified`，`answer` 变→`answer_changed`，`explanation` 变→`explanation_changed`，`path` 变但三 hash 全等→`dir_moved`，`images` 变→`image_changed`（`:109-137`）。
- commit 级：`diff_repository`（`:164-198`）用 `git checkout --detach --force` 分别导出 base/head 两棵树做快照对比（`:157-161,184-189`），并拒绝 `official` + 主分支（`:172-173`）。
- 稳定 qid：`parser.py:18-21` 正则从标题 `第N题 <sub>qid 610001 · 二级分类` 内嵌 qid 提取；`test_task05_parser_qid_diff.py:89` 断言目录移动后 qid/hash 不变。
- 解析器：`parse_paper`（`:152-255`）支持材料块、选项、图片（md/html 两种写法）、答案/解析段，`parse_corpus` 只扫 `NN-*/*.md` 并跳过 `README.md`（`:258-272`）。

### 需求 3（增量语义）—— substantive / normalized 双 hash 是硬证据
- `parser._finalize`（`:121-145`）：`normalized_hash = sha256(归一化题干+选项+答案+解析)`，`substantive_hash = sha256(normalized + 排序去重后的图片路径)`；注释明确"source path 绝不参与 substantive hash，否则同一 qid 每次移动都像被修改"。
- `importer._import_question`（`:122-242`）用 `QuestionVersion.normalized_hash` 判重：`changed = bool(known_hashes) and current_hash not in known_hashes` → 纯空格/标题层级/格式变化 hash 相同 → `unchanged`，**不建版本、不入蒸馏队列**（用例 `test_task05_importer.py:61`、`test_task05_sync_diff.py:146`）。
- 删除仅 `is_archived=True`（`sync_diff_service.py:248-251`），用户历史零改动（`test_task05_sync_diff.py:178,187` 断言 `UserAnswer` 计数仍为 1，且归档后仍为 1）。
- 移动不算修改：`apply_diff` 只对非 `dir_moved` 变更入队（`:293-295`），`stats` 里单列。

### 需求 4（任务管理可用部分）
- 去重：`enqueue` 对同 `(question_id, question_version_id)` 且状态在 `pending/processing/running/review_required/paused` 的既有任务直接复用并累加 `priority`（`distill_service.py:34-45`），用例 `test_task05_distill_state_machine.py:55`。
- 重试：失败即 `retry_count+1` 且 `next_run_at = now + 30*retry_count`（`distill_worker.py:146-155`），`max_retries` 默认 3；`retry_task` 手工重置 `pending`（`:216-225`）。
- 断点续跑：`recover_interrupted`（`:285-306`）把 `running` 回 `pending`、到期的 `failed` 重新排队，返回 `{recovered,requeued}`；用例 `test_task05_distill_state_machine.py:110`。
- 暂停/恢复/取消/指定题重处理端点齐全：`router.py:631-665`（`/admin/distill/tasks/{id}/retry|pause|resume|cancel`、`/admin/distill/reprocess`）。
- 互斥：`_claim` 以 `locked_by` + `ACTIVE_STATUSES` 做 CAS（`:111-119`），多进程安全（仅进程内串行）。

### 需求 6（聚合不误合并的规则证据）
- 同 subject 内**规范化名精确相等**或 `aliases_json` **精确命中别名**才复用考点（`:294-316`）；`_normalize_name` 只做去空白/去标点/小写（`:129-134`），无编辑距离、无模糊匹配 → **不会把"工程问题"和"工程问题-行程"合并**。
- DB 兜底 `UniqueConstraint("subject","name")`（`models.py:328-332`）。
- 反例验证：`test_task05_knowledge_aggregation.py:93` 断言"同 name 合并、跨 subject 别名不串联"。
- 卡片溯源齐全：`KnowledgeCard`（`models.py:362-386`）有 `version/current_version_id/source_hash/standard_point_id/source_qids_json/source_versions_json/prompt_version/model_name/review_status/metadata_json`；`aggregate_task` 以 `source_hash = sha256(qid+version_no+prompt_version+model_name+content)`（`:262-279`）做幂等（重复蒸馏不再造卡，`:517-536`）。

### 需求 8（校验与"失败保留旧版"）
- `validate_batch`（`:58-127`）产出 `{ok, errors, warnings, question_count}` 并写回 `batch.validation_json`；有 error 且 `status=="pending"` → `validation_failed`（`:124-126`）。
- `publish_batch`（`:130-230`）先跑 callable validator（`:144-160`）、再查 `validation_json["ok"]`（`:163-175`），任一失败即 `batch.status="failed"` 并 return，**不触碰任何卡片版本**；成功才逐卡写 `status="published"/version/current_version_id` 并 `rebuild_index`（`:196-223`）。用例 `test_task05_update_approval.py:121-147`（先失败→旧卡完好→再成功→发布）。
- 校验项逐条对账：题量（空转，见 P2-4）、qid 重复（`:81-83`）、答案空（`:84-85`）、答案格式 `^[A-F]+$`（`:86-87`）、解析空（warning，`:88-89`）、知识关联（`:90-92`）、图片路径扁平（warning，`:93-96`）、卡片存在/有版本（`:102-111`）、JSON（丢弃结果，见 P2-6）、来源（**缺失**）。

### 需求 10（密钥安全）—— 结论是全绿
- 库：`ModelConfig` 只有 `api_key_env`（`models.py:946-960`）；`UserSetting` 未被用来存 key（`update_settings` 只写 `allow_admin_self_register`，`admin_config_service.py:566-574`）。
- 接口：`model_payload` 只回 `api_key_env`/`api_key_masked`/`configured`（`:104-117`），`mask_secret` 首 3 + `****` + 尾 4（`:47-59`）；`build_settings_payload` 连 base_url 都掩码（`:556`）。
- 日志：`log_event` 入库前 `redact_sensitive`（`observability.py:62-87`），`SENSITIVE_KEYWORDS` 覆盖 `api_key/authorization/secret/token/password`（`:39`），`JsonFormatter` 同样脱敏（`:13-26`）；`sync_repository`/`apply_diff` 的 `log_event` 只带仓库名/计数，不带 key。
- 调用期：`distill_worker._default_client` 把 key 放 `Authorization` 头（`:65`），**不写日志、不写 task 行**。

---

## 4. 测试命令与数字（可复现）

```powershell
cd D:\deepseek-chat\xingce-ai
# 1) task05 全量（含跳过原因）
backend\.venv\Scripts\python.exe -X utf8 -m pytest backend\tests -k "task05" -q -rs
# => 28 passed, 1 skipped, 90 deselected, 0 failed
#    SKIPPED [1] backend\tests\test_task05_sync_diff.py:196: corpus not prepared

# 2) 只读探针（临时 SQLite，验证 /admin/sync 与 UpdateReport 写入）
backend\.venv\Scripts\python.exe -X utf8 .e2e\probe_t05_backend.py
# => register_repository signature: (db, name, url, branch='main', role='staging')
#    case A(new):   TypeError: register_repository() takes from 3 to 5 positional arguments but 6 were given
#    case B(exists): BadRequestError: name or full_name/url is required
#    update_reports count: 0
#    建表成功（42 张表，含 distill_tasks/knowledge_cards/publish_batches/update_reports/sync_history）
```

用例分布（`pytest -k task05` 命中 10 个文件）：
`test_task05_parser_qid_diff.py`(5) / `test_task05_sync_diff.py`(5，1 skip) / `test_task05_importer.py`(3) / `test_task05_incremental_idempotency.py`(5) / `test_task05_distill_state_machine.py`(4) / `test_task05_knowledge_aggregation.py`(3) / `test_task05_update_approval.py`(3) / `test_task05_e2e_real_corpus.py`(1，真语料存在时才跑)。

> 测试纪律良好：`backend/tests/_task05_fixtures.py:26-56` 的 `task05_db()` 用 `tmp_path` 临时库 + `StaticPool` + monkeypatch `database.engine/SessionLocal`，**从不触碰生产库**；`test_task05_e2e_real_corpus.py:29` 用外部真语料（`D:\deepseek-chat\xingce-platform\data\source\xingcezhenti`），缺失即 skip。

---

## 5. 交叉验证与备注

1. **与前端审计互证**：`docs/task05-audit-frontend.md:32`（定时同步 FAIL：后端无 scheduler）、`:40`（`/admin/knowledge/pending` 与 `/admin/knowledge/{vid}/review` 后端不存在）、`:44`（发布页 4 个动作端点全不通）与本报告的 P2-1 / P1-2 / P1-2 完全一致 —— 前后端是**同一个洞的两侧**，不是单侧契约错。
2. **与既有任务审计互证**：`docs/task06-deploy-report.md:23` 已记录 `AUTO_SYNC_ENABLED`/`auto_import_on_startup` 为死配置（与 P2-1 同源）。
3. **API 权限**：所有 `/admin/*` 端点签名均带 `AdminDep`（`deps.py:83`，`require_roles("admin")`），`POST /knowledge/points|cards|relations` 也是 admin；只有 `GET /knowledge/*` 是任意登录用户 —— 这是 P2-10 的成因，不是权限漏洞。
4. **本报告未覆盖**（超出 10 类需求，仅提示）：`backend/app/models.py:220` 与 `:224` 对 `QuestionVersion.is_archived` 声明了**两次** `mapped_column`（后者带 `server_default=func.false()` 生效、前者被类字典覆盖丢弃，语义相同故 dangling，但属脏代码 P3）；`GithubRepository.last_sync_at` 在 `github_service.py:178` 被赋值但模型无该列 → 静默丢弃（同 P2-3 一并修）。
5. **审计未做**：未登录真实 GitHub、未调真实模型、未读写生产库，故"远端 fetch 是否被网络策略阻断"未验证（`refresh_from_remote` 行为仅静态阅读）。
