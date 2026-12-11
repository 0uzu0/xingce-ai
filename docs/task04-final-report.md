# 专项任务 04 交付报告

日期：2026-12-11  
项目：`D:\deepseek-chat\xingce-ai`  
状态：实现与验证完成，未执行 git commit。

## 1. 交付范围

围绕用户任务 `m04263`，本次已完成并验证：

1. 六种练习模式：顺序、随机、考点专项、历年试卷、错题重练、收藏练习。
2. 每次练习创建独立 session，保存题目顺序、题目版本、用户答案、答题用时。
3. 模拟考试完整流程：试卷/题量/时长选择、服务端开始时间与截止时间、自动保存、切题、答题卡、标记不确定、倒计时、断线恢复、主动交卷、到时自动交卷、服务端判分、成绩快照、错题生成和学习数据更新。
4. 倒计时以服务端时间为准，前端仅展示；交卷支持 `finish_token` 幂等。
5. 智能错题本生命周期：答错收录、错因/掌握状态、复习、再答、掌握评估、历史错误次数和复习轨迹；答对不删除错题。
6. AI 九段讲题：官方解析与 AI 内容分离展示，包含考查点、条件、答案理由、推理、干扰项、快解、知识点、边界、训练建议。
7. 混合 RAG：关键词 + 向量/语义检索 + 元数据过滤；结果携带 qid、版本、知识卡版本、citations。
8. 个性化训练：基于真实答题统计计算模块正确率、考点薄弱度、耗时和反复错误，样本不足时给出提示。
9. AI 训练题生成：指定考点/难度/题量，给出标准答案与推理，做唯一性和计算校验，标记 AI 生成，不冒充官方真题。
10. 前端新增训练计划、AI 生成题页面及六模式练习入口。

## 2. 主要文件

### 后端

- `backend/app/models.py`
- `backend/app/schemas.py`
- `backend/migrations/versions/0003_task04_schema.py`
- `backend/app/api/v1/router.py`
- `backend/app/services/practice_service.py`
- `backend/app/services/grading_service.py`
- `backend/app/services/rag_service.py`（如存在，以工作树为准）
- `backend/app/services/generated_question_service.py`（如存在，以工作树为准）
- `backend/tests/test_task04_practice_exam.py`
- `backend/tests/test_task04_wrong_recommendation.py`

### 前端

- `frontend/src/types/api.ts`
- `frontend/src/api/practice.ts`
- `frontend/src/api/exams.ts`
- `frontend/src/api/ai.ts`
- `frontend/src/api/dashboard.ts`
- `frontend/src/stores/practiceSession.ts`
- `frontend/src/views/practice/PracticeStartView.vue`
- `frontend/src/views/practice/PracticeSessionView.vue`
- `frontend/src/views/exam/ExamConfigView.vue`
- `frontend/src/views/exam/ExamSessionView.vue`
- `frontend/src/components/practice/AnswerSheet.vue`
- `frontend/src/views/analysis/AnalysisView.vue`
- `frontend/src/views/ai/AiAssistantView.vue`
- `frontend/src/views/wrong/WrongBookView.vue`
- `frontend/src/utils/answerSections.ts`
- `frontend/src/router/index.ts`
- `frontend/tests/practice-session.spec.ts`

### 验证脚本

- `scripts/verify_e2e.py`：修正练习模式契约，从旧的 `mode: "practice"` 改为合法六模式之一 `mode: "sequential"`。

## 3. 集成修复记录

最终集成阶段发现并修复了以下问题：

1. FastAPI 同一函数叠加两个路径参数名不同的路由装饰器，导致 `{id}` 路由把 `session_id` 错当成 query 参数并返回 422。已改为独立 alias 函数：
   - `save_answer_put` / `save_answer_put_alias`
   - `submit_exam` / `submit_exam_alias`
   - `submit_practice` / `submit_practice_alias`
   - `exam_detail` / `exam_detail_alias`
2. `POST /api/v1/exams` 创建响应未暴露服务端签发的 `finish_token`。已改为 `session_detail(..., include_finish=True)`。
3. 首次交卷返回的动态报告与重复交卷/GET 返回的不可变存储报告字段不一致。已在 `grading_service.persist_report` 与 `stored_report` 中持久化并统一 `finish_token`、`finish_reason`、`auto_submitted`。
4. OpenAPI 契约缺少 `PUT /api/v1/practice/sessions/{id}/answers`、`POST /api/v1/practice/sessions/{id}/submit`、`GET /api/v1/exams/{id}`、`POST /api/v1/exams/{id}/submit`。已由 alias 函数补齐。
5. 真实语料 E2E 脚本仍使用旧练习模式值 `practice`，与六模式枚举冲突。已改为 `sequential`。

## 4. 验证结果

### 后端全量测试

命令：

```powershell
cd D:\deepseek-chat\xingce-ai\backend
.\.venv\Scripts\python.exe -m pytest -q
```

结果：`63 passed`，无失败。

### 前端测试

命令：

```powershell
cd D:\deepseek-chat\xingce-ai\frontend
node_modules\.bin\vitest.CMD run
```

结果：

- 5 个测试文件全部通过
- 47/47 tests passed

### 前端类型检查

命令：

```powershell
cd D:\deepseek-chat\xingce-ai\frontend
node_modules\.bin\vue-tsc.CMD --noEmit
```

结果：通过，退出码 0。

### 真实语料端到端验证

命令：

```powershell
cd D:\deepseek-chat\xingce-ai
backend\.venv\Scripts\python.exe scripts\verify_e2e.py --source data\source\xingcezhenti
```

结果：`ALL CHECKS PASSED`，退出码 0。

关键证据：

- 首次导入：437 套试卷、3370 道题、8418 个题目关联。
- 第二次导入：0 added / 0 modified，幂等。
- 一致性检查：`ok=true`，无空答案、无孤立关联、无重复 occurrence、无重复 sequence。
- FTS 检索与 fallback 检索均命中。
- 练习 session：autosave + finish 通过。
- 模拟考试：report 生成通过。
- 错题、收藏、统计、AI 讲题、管理端同步/蒸馏入口通过。
- 历史记录保护：重新导入后 `answers=1, favorites=1, wrong=1, users=1`，答题/错题/收藏历史保留。

### 迁移验证

在隔离探针库执行：

```powershell
alembic upgrade head
alembic downgrade 0002
alembic upgrade head
```

结果：均成功，退出码 0；探针库已删除，未对正式库执行破坏性迁移。

## 5. 数据与历史保护

- 未执行 git commit。
- 未覆盖正式数据库。
- 未清理或改写历史答题记录、错题记录、收藏记录。
- AI 蒸馏未对未变化历史题目重复执行；真实 E2E 中蒸馏任务为 pending，且模型未配置时没有伪造 AI 输出。
- 管理端同步验证使用 dry-run，未触发正式远程覆盖。

## 6. 已知环境与说明

- 前端环境无全局 pnpm，验证使用 `frontend/node_modules/.bin` 下的本地二进制。
- E2E 输出中中文检索词在某些 Windows 控制台下显示为乱码，但 FTS/fallback 均返回 5 hits，不影响断言结果。
- `XINGCE_JWT_SECRET` 未设置时后端会提示使用开发默认密钥；这是本地验证环境行为，生产部署必须设置唯一密钥。

## 7. 结论

专项任务 04 的练习与考试功能、前端交互、真实数据端到端流程、历史数据保护和一致性检查均已完成验证。当前工作树包含完整实现与测试，可直接进入人工验收或提交评审流程。
