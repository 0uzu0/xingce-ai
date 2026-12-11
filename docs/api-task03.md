# Task 03 API 契约（目标设计）

本文描述任务 03 要求统一后的 FastAPI `/api/v1` HTTP 契约。当前代码库可能仍在实现中；所有示例以目标契约为准，测试见：

- `backend/tests/test_task03_contract.py`
- `backend/tests/test_task03_grading.py`

所有路径均相对于 `/api/v1`。认证使用 `Authorization: Bearer <access_token>`；管理端接口同时要求 `role=admin`。

## 1. 统一响应格式

### 1.1 成功响应

当 `XINGCE_ENVELOPE_ENABLED=true` 时，所有成功响应（HTTP 2xx，204 除外）形如：

```json
{
  "code": 0,
  "message": "success",
  "data": { "id": 1, "name": "示例" },
  "request_id": "8f14e45fceea167a5a36dedd4bea2543"
}
```

`request_id` 由服务端生成，或回显请求头 `X-Request-ID`，同时写入响应头 `X-Request-ID`，便于跨服务追踪。

`XINGCE_ENVELOPE_ENABLED=false`（默认）保持旧版裸响应，便于既有前端平滑迁移。

### 1.2 错误响应

错误响应无论开关如何，统一为：

```json
{
  "code": 40100,
  "message": "Not authenticated",
  "data": null,
  "request_id": "8f14e45fceea167a5a36dedd4bea2543",
  "detail": "Not authenticated"
}
```

HTTP 状态码仍是标准 4xx/5xx；`code` 是业务错误码，非 0 表示失败。为兼容旧客户端，`detail` 与字符串形式的 `code` 可继续保留。

### 1.3 错误码表

| 业务 code | HTTP | 含义 |
|---:|---:|---|
| 40000 | 400 | 请求参数或业务参数错误 |
| 40100 | 401 | 未认证 / token 无效或过期 |
| 40300 | 403 | 已认证但角色或权限不足 |
| 40400 | 404 | 资源不存在 |
| 40900 | 409 | 状态冲突（例如重复交卷） |
| 42200 | 422 | 请求体 schema 校验失败 |
| 42900 | 429 | 请求频率超限 |
| 50000 | 500 / 502 | 服务内部错误或上游不可用 |

## 2. 分页格式

所有集合型接口（例如题目、试卷、错题本）使用同一分页结构：

```json
{
  "items": [ { "id": 1 } ],
  "total": 128,
  "page": 1,
  "page_size": 20
}
```

查询参数：`page`（从 1 开始）、`page_size`。错误示例：`page=0` 返回 `40000`。

## 3. 环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `XINGCE_ENVELOPE_ENABLED` | `false` | 为 `true` 时成功响应包一层 `{code,message,data,request_id}` |
| `XINGCE_RATE_LIMIT_ENABLED` | `true` | 开启内存固定窗口限流；登录 10 次/分钟/IP，AI 30 次/分钟/IP |
| `XINGCE_DB_PATH` | `backend/data/xingce.db` | SQLite 数据库路径 |
| `XINGCE_DATABASE_URL` / `DATABASE_URL` | 由 `XINGCE_DB_PATH` 推导 | SQLAlchemy 连接串，优先于 `XINGCE_DB_PATH` |
| `XINGCE_ADMIN_EMAIL` / `XINGCE_ADMIN_PASSWORD` | 空 | 启动时创建/修复管理员账号；为空则不创建 |
| `XINGCE_ALLOW_ADMIN_SELF_REGISTER` | `false` | 是否允许公开注册 admin 角色 |
| `XINGCE_AI_BASE_URL` / `OPENAI_BASE_URL` | 空 | OpenAI 兼容模型地址 |
| `XINGCE_AI_API_KEY` / `OPENAI_API_KEY` | 空 | 模型密钥；日志中永远脱敏 |
| `XINGCE_AI_MODEL` / `OPENAI_MODEL` | `gpt-4o-mini` | 默认模型名 |
| `XINGCE_SOURCE_REPO` | 空 | 题库同步源仓库 |

`log_event(level, message, db, **context)` 写入 `system_logs` 与结构化 stdout；`password`、`api_key` 等敏感键会自动脱敏。

## 4. 规格 API 清单

下表中 `P` 表示分页响应，`Auth` 表示需要 Bearer token，`Admin` 表示还需要管理员角色。

| 方法 | 路径 | 认证 | 说明 |
|---|---|---|---|
| POST | `/auth/refresh` | refresh token | 用 refresh token 换取新的 access/refresh token |
| POST | `/auth/logout` | Auth | 撤销当前会话的 refresh token |
| GET | `/questions/{id}` | 公开 | 题目详情；不存在时 40400 |
| GET | `/papers` | 公开 | 试卷列表（P） |
| GET | `/subjects` | 公开 | 科目列表 |
| PUT | `/practice/sessions/{id}/answers` | Auth | 保存单题答案；`{question_id, answer, time_spent_seconds?}` |
| POST | `/practice/sessions/{id}/submit` | Auth | 练习交卷；重复交卷 40900，报告不可变 |
| POST | `/exams` | Auth | 创建模拟考试会话 |
| GET | `/exams/{id}` | Auth | 获取考试会话/报告 |
| POST | `/exams/{id}/submit` | Auth | 考试交卷；重复交卷 40900 |
| GET | `/wrong-questions` | Auth | 错题本列表（P） |
| POST | `/wrong-questions/{id}/review` | Auth | 标记错题复习结果 |
| GET | `/knowledge/points`, `/knowledge/cards`, `/knowledge/cards/{id}`, `/knowledge/relations` | Auth | 知识点、知识卡、卡片详情及关系聚合视图（分别的接口） |
| POST | `/ai/explain`, `/ai/chat` | Auth | AI 解题/问答；未配置模型时返回本地兜底（分别的接口） |
| GET | `/statistics/overview`, `/statistics/daily`, `/statistics/subjects`, `/statistics/weak-points` | Auth | 概览、每日、学科、薄弱点统计（分别的接口） |
| POST | `/admin/sync` | Admin | 触发题库同步（只写 staging，不覆盖官方数据） |
| GET | `/admin/sync/history` | Admin | 同步历史 |
| GET | `/admin/distill/tasks` | Admin | 蒸馏任务列表 |
| POST | `/admin/distill/tasks` | Admin | 将题目加入蒸馏队列（幂等） |

## 5. 请求 / 响应示例

### 5.1 刷新 token

```http
POST /api/v1/auth/refresh
Content-Type: application/json

{"refresh_token":"eyJhbGciOi..."}
```

```json
{"code":0,"message":"success","data":{"access_token":"eyJ...","refresh_token":"eyJ...","token_type":"bearer","expires_in":3600,"refresh_expires_in":2592000},"request_id":"..."}
```

登出：

```http
POST /api/v1/auth/logout
Authorization: Bearer <access_token>
```

### 5.2 题目与试卷

```http
GET /api/v1/questions/42
GET /api/v1/papers?page=1&page_size=20
GET /api/v1/subjects
```

题目详情（成功信封中的 `data`）：

```json
{"id":42,"qid":"Q-0042","stem":"1+1=?","options":{"A":"1","B":"2"},"answer":"B","subject":"数学","module":"数量关系"}
```

### 5.3 练习：保存答案与交卷

```http
PUT /api/v1/practice/sessions/7/answers
Authorization: Bearer <access_token>
Content-Type: application/json

{"question_id":42,"answer":"B","time_spent_seconds":12}
```

```json
{"code":0,"message":"success","data":{"session_id":7,"question_id":42,"saved":true,"is_correct":true},"request_id":"..."}
```

```http
POST /api/v1/practice/sessions/7/submit
Authorization: Bearer <access_token>
```

```json
{"code":0,"message":"success","data":{"session_id":7,"total":20,"answered":20,"correct":15,"accuracy":0.75,"items":[]},"request_id":"..."}
```

重复提交返回 `40900`、`message="session already submitted"`，报告内容不变。

评分规则：

- 仅当题目存在标准答案时才判分；无标准答案时 `is_correct=false`，不计入正确数。
- 无试卷计分规则（如 `paper_questions`）时不返回虚构 `score`；总分为 `null`/缺省。
- 已提交报告不可变：再次 GET 返回相同内容。

### 5.4 模拟考试

```http
POST /api/v1/exams
Authorization: Bearer <access_token>
Content-Type: application/json

{"title":"全真模拟","paper_id":1,"question_count":20,"seed":7}
```

```http
GET /api/v1/exams/9
POST /api/v1/exams/9/submit
Authorization: Bearer <access_token>
```

考试报告结构与练习相同，重复交卷返回 `40900`。

### 5.5 错题本

```http
GET /api/v1/wrong-questions?page=1&page_size=20
POST /api/v1/wrong-questions/5/review
Content-Type: application/json

{"correct":true,"note":"已掌握"}
```

错题列表的 `data` 使用统一分页结构；`review` 成功后 `resolved=true`。

### 5.6 知识与 AI

```http
GET /api/v1/knowledge/points
GET /api/v1/knowledge/cards
GET /api/v1/knowledge/cards/42
GET /api/v1/knowledge/relations

POST /api/v1/ai/explain
Content-Type: application/json

{"question_id":42,"question":"为什么选 B？","history":[]}

POST /api/v1/ai/chat
Content-Type: application/json

{"question":"继续解释","history":[]}
```

```json
{"code":0,"message":"success","data":{"answer":"...","local":false,"model":"gpt-4o-mini"},"request_id":"..."}
```

### 5.7 统计

```http
GET /api/v1/statistics/overview
GET /api/v1/statistics/daily?days=30
GET /api/v1/statistics/subjects
GET /api/v1/statistics/weak-points?days=30
```

分别返回概览、每日趋势、学科表现和薄弱点列表；响应中的 `data` 字段即对应聚合结果。

### 5.8 管理端

```http
POST /api/v1/admin/sync
Authorization: Bearer <admin_access_token>
Content-Type: application/json

{"repo_id":1,"dry_run":true}
```

```http
GET /api/v1/admin/sync/history
GET /api/v1/admin/distill/tasks?status=pending
POST /api/v1/admin/distill/tasks
Content-Type: application/json

{"question_id":42,"priority":1,"prompt":"..."}
```

未登录访问管理接口返回 `40100`；学生 token 返回 `40300`。

## 6. 鉴权与限流

- Access token 用于普通认证接口；refresh token 仅用于 `/auth/refresh` 与 `/auth/logout` 撤销。
- 刷新成功后旧 refresh token 立即失效；登出后其 refresh token 立即失效。
- 登录连续失败或频繁请求达到阈值时返回 `42900`，响应头可包含 `Retry-After`。
- 健康检查、`/openapi.json`、`/docs`、`/redoc` 不计入限流。
