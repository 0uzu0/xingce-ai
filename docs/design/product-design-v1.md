# 行测智学 · 产品设计与 UI/UX 规范 v1.0

> 专项任务 01 交付物。本文档是唯一视觉与结构基准：先有规范，后有实现。
> 配套：系统架构图 `diagrams/system-architecture.html`、核心业务流程图 `diagrams/core-workflow.html`、
> 架构与流程图 `diagrams/*.html`（8 张，已产出）。

---

## 一、产品定位

**个人专属 AI 行测学习平台**。以真实真题为底座，通过 AI 蒸馏把题目沉淀为结构化知识卡，
再以刷题、模考、错题、追问反哺个人能力画像，形成闭环：

```
真题导入 → 题库整理 → AI 知识蒸馏 → 知识库构建
     ↓                                    ↓
在线刷题 → 模拟考试 → 错题分析 → AI 个性化学习
```

目标用户：单人（备考者本人）+ 管理员（同一人）。因此：
- 不做多人协作、社交、排行。
- 管理端（题库同步、蒸馏、审核）与学习端（刷题、模考、错题）双布局分离。
- 一切数据本地优先：SQLite 单文件，答题记录永不因题库更新丢失。

## 二、设计原则

1. **现代化 SaaS 风格**：轻量浅色、留白充分、圆角卡片、扁平层级。
2. **PC 优先，兼容平板与手机**：≥1280px 三栏完整；768–1279px 侧栏折叠为图标；<768px 单栏堆叠。
3. **圆角卡片**：所有内容承载在卡片上，卡片是唯一的视觉容器。
4. **轻量浅色主题**：不做暗色模式（v1 范围外）。
5. **信息层级清楚**：页面标题 → 区块标题 → 卡片标题 → 正文，四级封顶。
6. **避免过度装饰**：无渐变横幅、无大阴影、无插画背景；色彩只用于语义。
7. **操作路径短**：任意学习动作 ≤3 次点击；高频动作（继续刷题、看错题）首页直达。
8. **统一视觉规范**：颜色、字号、圆角、间距全部来自下方变量，禁止硬编码。

## 三、全局设计规范

### 3.1 设计变量（唯一来源）

```css
:root {
  /* 色彩 */
  --brand:        #2563EB;  /* 主色：主按钮、链接、选中态、进度 */
  --brand-soft:   #EFF6FF;  /* 主色浅底：选中行背景、标签底色 */
  --success:      #16A34A;  /* 答对、完成、健康 */
  --success-soft: #F0FDF4;
  --warning:      #F59E0B;  /* 待复习、待审核、中等难度 */
  --warning-soft: #FFFBEB;
  --error:        #EF4444;  /* 答错、失败、高难度 */
  --error-soft:   #FEF2F2;
  --page-bg:      #F5F7FB;  /* 页面背景 */
  --card-bg:      #FFFFFF;  /* 卡片背景 */
  --ink:          #1E293B;  /* 主文字 */
  --muted:        #64748B;  /* 次级文字 */
  --border:       #E2E8F0;  /* 边框、分隔线 */

  /* 尺寸 */
  --sidebar-w:    230px;    /* 左侧导航 */
  --header-h:     64px;     /* 顶部导航 */
  --content-max:  1440px;   /* 页面内容最大宽度 */
  --radius-lg:    14px;     /* 大卡片（页面级区块） */
  --radius-md:    10px;     /* 普通卡片 */
  --radius-input: 8px;      /* 输入框 */
  --radius-btn:   8px;      /* 按钮 */
}
```

### 3.2 字号与间距

| 用途 | 规格 |
| --- | --- |
| 页面标题（PageHeader） | 20px / 600 / ink |
| 区块标题 | 16px / 600 / ink |
| 卡片标题 | 14px / 600 / ink |
| 正文 / 表格 | 14px / 400 / ink |
| 辅助说明 | 12px / 400 / muted |
| 数字大字（StatCard） | 28px / 700 / ink |
| 区块纵向间距 | 24px；卡片内 16px；相关元素间 8px |
| 卡片内边距 | 20px（大卡片 24px） |

### 3.3 语义色使用规则

- 色彩只表达**状态与语义**（正确/错误/进行中/难度），不做纯装饰。
- 难度：简单=success、中等=warning、困难=error（圆点 + 文字标签）。
- 模块色（六大模块）：资料分析/言语理解/判断推理/数量关系/常识判断/政治理论，统一用
  brand 系 + neutral，仅以图标与文字区分，不用六种彩虹色。

### 3.4 统一组件库（18 个）

| 组件 | 状态 | 说明 |
| --- | --- | --- |
| AppSidebar | 改造（现 SideNav） | 左侧导航 230px，分组：学习 / 题库 / AI / 管理；底部显示用户与退出 |
| AppHeader | ✅ 已有 | 64px，面包屑 + 全局搜索入口 + 同步状态灯 |
| PageContainer | ✅ 已有 | max-width 1440px 居中，24px 边距 |
| PageHeader | ✅ 已有 | 标题 + 描述 + 右侧主操作区 |
| StatCard | ✅ 已有 | 数字大字 + 标签 + 趋势/进度条，四列栅格 |
| DataCard | 新增 | 通用内容卡片（标题 + 描述 + slot），radius-md |
| FilterPanel | 新增 | 筛选行容器：模块/年份/地区/难度等下拉 + 重置，吸顶可选 |
| SearchBar | 新增 | 全局/局部搜索输入，8px 圆角，回车触发，带清空 |
| DataTable | 新增 | 封装 n-data-table：斑马纹可选、行 hover brand-soft、空态接 EmptyState |
| EmptyState | 新增 | 图标 + 一句话 + 主 CTA 按钮 |
| LoadingState | 新增 | 骨架屏（卡片/表格两种形状），≥300ms 才显示避免闪烁 |
| ErrorState | 新增 | 错误文案 + 重试按钮；网络错误统一文案「网络异常，请重试」 |
| ConfirmDialog | 新增 | 危险操作二次确认（交卷、删除、覆盖同步），红/蓝主按钮两型 |
| Pagination | 新增 | 页码 + 每页条数（20/50/100）+ 总数显示 |
| QuestionCard | 新增 | 题干 + 材料 + 选项渲染核心（单选/多选/图片/资料分析子题） |
| KnowledgeCard | 新增 | 知识卡展示核心：考点名 + 结论 + 要点 + 例题引用 + 关联考点 |
| AnswerOption | 新增 | 选项行：字母徽标 + 文案 + 选中/正确/错误三态 |
| ProgressIndicator | 新增 | 线性进度条 + 环形进度两型，用于正确率/答题进度/蒸馏进度 |

### 3.5 全局布局

```
┌──────────┬────────────────────────────────────────────┐
│ AppSidebar 230px │ AppHeader 64px（面包屑/搜索/状态）     │
│  (fixed)         ├────────────────────────────────────────┤
│                  │ PageContainer（max 1440px）             │
│                  │   PageHeader                            │
│                  │   区块 × N（radius-lg / radius-md 卡片） │
└──────────┴────────────────────────────────────────────┘
页面背景 --page-bg；学习端与管理端共用此骨架，仅侧栏分组不同。
```

## 四、页面清单与路由结构

### 4.1 页面清单（学习端 · LearningLayout）

| # | 路由 | 页面 | 优先级 |
| --- | --- | --- | --- |
| 1 | `/` | 学习首页 | P0 |
| 2 | `/questions` | 题库中心 | P0 |
| 3 | `/questions/:qid` | 题目详情（静态查看 + 解析入口） | P1 |
| 4 | `/practice` | 答题页（练习模式，三栏） | P0 |
| 5 | `/practice/:sessionId/analysis/:recordId` | 解析页 | P0 |
| 6 | `/exams` | 模拟考试 · 配置中心 | P1 |
| 7 | `/practice/:sessionId`（exam 模式） | 考试答题（三栏 + 计时锁） | P1 |
| 8 | `/exams/:examId/report` | 成绩报告 | P1 |
| 9 | `/wrong` | 错题本 | P1 |
| 10 | `/knowledge` | 知识库导航 | P1 |
| 11 | `/knowledge/:pointId` | 知识卡详情 | P0 |
| 12 | `/ai` | AI 智能助手（独立聊天界面） | P1 |
| 13 | `/statistics` | 学习统计 | P2 |
| 14 | `/profile` | 个人中心 | P2 |

### 4.2 页面清单（管理端 · AdminLayout，前缀 `/admin`）

| # | 路由 | 页面 | 优先级 |
| --- | --- | --- | --- |
| 15 | `/admin` | 系统仪表盘 | P0 |
| 16 | `/admin/repos` | GitHub 仓库管理 + 题库同步 | P0 |
| 17 | `/admin/syncs` | 同步与更新历史 | P1 |
| 18 | `/admin/distill` | 蒸馏任务（队列 / 处理 / 审核） | P1 |
| 19 | `/admin/points` | 考点管理（三级分类维护） | P2 |
| 20 | `/admin/knowledge-review` | 知识卡审核 | P1 |
| 21 | `/admin/models` | 模型管理（接入配置 / 连通性测试） | P2 |
| 22 | `/admin/prompts` | Prompt 管理（版本 + 试运行） | P2 |
| 23 | `/admin/logs` | 日志管理（导入 / 同步 / 蒸馏 / 审计） | P2 |

> 实现现状（2026-12-11）：学习端 14 条路由**已全部实现**（实际路径 `/question-bank`、`/wrong-book`、`/ai-assistant`，另加 `/favorites` 与 `/login`）；管理端由单页拆分为 **12 页**（本表 9 页 + 题库管理 `/admin/questions` + 系统设置 `/admin/settings`）。以 `frontend/src/router/index.ts` 为准。

### 4.3 导航结构

```
AppSidebar（学习端）                 AppSidebar（管理端）
├─ 学习                              ├─ 总览
│  ├─ 学习首页 /                      │  └─ 系统仪表盘 /admin
│  ├─ 模拟考试 /exams                 ├─ 题库
│  └─ 错题本 /wrong                   │  ├─ GitHub 仓库 /admin/repos
├─ 题库                               │  └─ 更新历史 /admin/syncs
│  ├─ 题库中心 /questions             ├─ AI 与知识
│  └─ 知识库 /knowledge               │  ├─ 蒸馏任务 /admin/distill
├─ AI 助手 /ai                        │  ├─ 知识卡审核 /admin/knowledge-review
├─ 统计 /statistics                   │  ├─ 考点管理 /admin/points
└─ 个人 /profile                      │  ├─ 模型管理 /admin/models
                                     │  └─ Prompt 管理 /admin/prompts
                                     └─ 日志 /admin/logs
```

学习端与切换到管理端：侧栏底部「管理」入口（仅 admin 角色可见）。
AppHeader 常驻：面包屑、全局 SearchBar（跳题库中心带关键词）、GitHub 同步状态灯
（绿=正常 / 黄=同步中 / 红=失败，点击进 `/admin/repos`）。

## 五、逐页设计

> 每页给出：布局结构 → 关键交互 → 状态设计。组件名均来自 §3.4。

### 5.1 学习首页 `/`（实现：`frontend/src/views/dashboard/DashboardView.vue`）

**结构（自上而下）**
1. **欢迎区**：问候语 + 今日打卡天数 + 「继续刷题」主按钮（brand 实心）+「开始模考」次按钮。
2. **学习数据统计**：StatCard ×4（累计刷题 / 正确率 / 连续学习天数 / 待复习错题）。
3. **每日任务**：DataCard，3 条任务（今日 20 题 / 复习 10 道错题 / 学 3 张新知识卡），
   每条含 ProgressIndicator（x/y）+「去完成」。
4. **学习趋势**：近 14 天答题量柱状 + 正确率折线（同轴双系）。
5. **六大模块正确率**：横向条形 ×6，低于 60% 的模块条尾带「加强」标签（warning）。
6. **薄弱考点 Top5**：表格（考点 / 所属模块 / 正确率 / 错误次数 / 去学习→知识卡）。
7. **最近练习**：最近 5 条答题记录（时间 / 范围 / 题数 / 正确率 / 查看解析）。
8. **待复习错题**：按遗忘曲线到期排序 Top5 +「进入错题本」。
9. **快捷入口**：图标磁贴 ×6（题库 / 模考 / 错题 / 知识库 / AI / 统计）。

**交互**：继续刷题→恢复最近未完成会话，无会话则开新练习（默认 20 题混合）；
薄弱考点行点击直达知识卡详情。

**状态**：首次无数据→EmptyState「先做第一组题，数据会出现在这里」CTA=开始刷题；
统计接口失败→ErrorState 重试；模块正确率加载中→骨架条。

### 5.2 题库中心 `/questions`

**结构**：PageHeader（题库总数 / 试卷数 / 最近同步时间）→ FilterPanel（两行）→
DataTable 题目列表 → Pagination。

- 筛选行 1：SearchBar（题干关键词）+ 模块（6 项）+ 年份 + 地区。
- 筛选行 2：试卷类型 + 考点（三级级联）+ 难度 + 做题状态（全部/已做/未做/错题/收藏）。
- 列表列：qid / 模块 / 题型徽标 / 题干截断 60 字 / 难度 / 年份·地区 / 状态图标 / 操作（练习/收藏）。
- 点击行 → 题目详情 `/questions/:qid`。

**交互**：筛选变更即查询（防抖 300ms）；「练习本页筛选结果」按钮→以当前筛选开新会话；
关键词 <2 字符不触发检索（FTS trigram 最小长度）。

**状态**：检索中 LoadingState（表格骨架）；无结果 EmptyState「换个关键词试试」+
「清空筛选」；后端 500 → ErrorState 重试。

### 5.3 答题页 `/practice`（实现：`frontend/src/views/practice/PracticeSessionView.vue`）

**三栏布局**（1120px 内容区 + 两侧 260px，<1280px 时左右栏折叠为抽屉）：

**左栏 260px — 题目导航**
- 答题卡网格：每题一格，状态色（未答=白底 border / 已答=brand 底 / 标记=右上角 warning
  三角 / 错过的资料分析子题跟随主题）。
- 状态图例 + 统计（已答 x / 总 y）。
- 点击格跳题；资料分析主题格缩进显示子题格。

**中栏自适应 — 作答区**
- 试卷信息条：来源试卷 / 年份地区 / 模块 / 题型 / 难度 / qid。
- QuestionCard：材料块（资料分析： collapsible 卡片内表格/图）→ 题干（含图片，点击放大）
  → AnswerOption 列表（单选 / 多选复选框样式）。
- 底部操作：上一题 / 下一题 / 标记本题 / 收藏本题；练习模式额外显示「提交本题」即时判分。

**右栏 260px — 会话面板**
- 练习模式：本会话进度 ProgressIndicator、正确 x 错误 y、用时。
- 考试模式：倒计时（剩余 <5 分钟变 error 色并每分钟提醒）、交卷按钮（ConfirmDialog）。
- 收藏 / 标记快捷开关；「断线恢复」提示条（检测到未完成会话时显示恢复入口）。

**必须支持**：单选、多选、判断（原始数据存在的题型自动映射）、图片题、
资料分析材料+子题（材料独立卡片、子题共享作答）、自动保存（切换题目 / 答案变更 2s
防抖 POST）、断线恢复（localStorage 暂存 + 会话接口对账）、考试状态恢复
（重新进入按服务端 remaining 秒恢复倒计时）。

**状态**：保存失败→右上角轻提示「已本地暂存，网络恢复后自动同步」；
题目图片加载失败→占位框 +「点击重试」；交卷确认弹窗列出未答题数。

### 5.4 解析页 `/practice/:sessionId/analysis/:recordId`（实现：`frontend/src/views/analysis/AnalysisView.vue`）

**结构**：顶部结果摘要条（本题答案 / 我的答案 / 对错徽标 / 用时）+ 左右题切换 →
标签页 ×6：

1. **官方解析**：原文解析 + 正确选项高亮（AnswerOption 正确态）。
2. **AI 讲解**：流式输出，解题思路分步；无模型配置时回退知识卡摘要并提示
   「未配置模型，以下为知识卡要点」。
3. **最快解法**：结构化技巧卡（适用条件 → 步骤 → 秒杀公式）。
4. **考点知识卡**：本题考点 KnowledgeCard 内嵌，可跳转详情。
5. **易错点**：错误率数据 + 常见错误原因标签。
6. **同类真题**：同考点题目列表（题干截断 + 正确率），点击跳题库详情。

**交互**：「加入错题重练」按钮（答错时）→ 生成只含同类题的 5 题小练习；
「问 AI」浮动按钮→携带本题上下文跳转 `/ai`。

### 5.5 模拟考试

- **配置页 `/exams`**：考试类型卡（完整卷 120 分钟 / 言语专项 35 题 / 资料专项 20 题 /
  自定义：勾选模块 + 题数 + 时长）→ ConfirmDialog 开始。
- **考试答题**：复用三栏答题页，exam 模式：无即时判分、右栏倒计时锁、答题卡必现、
  最后一题「交卷」+ 顶部常驻倒计时。
- **交卷确认**：未答 x 题 / 标记 y 题 / 剩余 z 分钟，确认后锁定。
- **成绩报告 `/exams/:examId/report`**：总分大字 + 六模块雷达/条形 + 用时分布 +
  错题 Top +「生成考后 AI 分析」（异步任务，完成后通知）。
- **考后分析**：按模块给出失分归因 + 薄弱考点 + 下一步计划卡（写回首页每日任务）。

### 5.6 知识库 `/knowledge`、知识卡详情 `/knowledge/:pointId`（实现：`frontend/src/views/knowledge/KnowledgeView.vue` + `KnowledgeCardView.vue`）

- **导航页**：左栏六大模块 → 三级考点树（L1 模块 / L2 类别 / L3 考点，当前路径高亮
  brand-soft）；右栏该考点下知识卡列表（含 AI 蒸馏来源徽标 / 待审核徽标）。
- **详情页**：KnowledgeCard 主体（考点名 / 一句话结论 / 要点列表 / 易错提示 /
  典型真题 2–3 道（可展开题干与答案）/ 关联知识 chips 点击跳转）+
  右侧「考典关系」小图（前驱 / 后继考点）+「做相关题」CTA。
- **状态**：待审核知识卡在学习端默认隐藏；蒸馏失败显示占位卡 + 前往后台处理。

### 5.7 错题本 `/wrong`

- FilterPanel：模块 / 考点 / 错误次数区间 / 掌握状态（未掌握 / 复习中 / 已掌握）/
  时间范围。
- 列表：题干截断 / 最近错误时间 / 历史错误次数徽标（≥3 次 error 色）/ 错误原因
  （知识性 / 审题 / 计算粗心 / 时间不够，可多选）/ 掌握状态。
- 详情抽屉：原题 + 我的历次答案时间线 + 解析入口。
- 批量操作：「重练选中」生成练习会话；「标记已掌握」ConfirmDialog（写掌握状态）。

### 5.8 AI 智能助手 `/ai`

- 独立聊天布局：中央对话流（用户右侧气泡 brand 底 / AI 左侧白卡），底部输入区
  （输入框 + 发送 + 快捷提问 chips：「这道题为什么选 B」/「这类题的通用解法」）。
- 左栏会话历史（多轮对话按会话保存）；右栏上下文面板：当前携带的题目 /
  相关知识卡 / 相似题推荐 3 道（点击跳题库）。
- 支持从解析页「问 AI」带题进入；解题追问保留题目引用块。
- 状态：流式输出光标；失败气泡「重试」按钮；无模型配置→首条系统消息引导后台配置。

### 5.9 后台管理（实现：`frontend/src/views/admin/*.vue`）

- **仪表盘 `/admin`**：StatCard ×4（题目总数 / 知识卡数 / 蒸馏成功率 / 待审核数）；
  同步与蒸馏近 7 天趋势；异常卡片（失败同步 / 失败蒸馏 / 校验不一致）直达处理。
- **仓库管理 `/admin/repos`**：仓库表格（owner/repo、分支、角色 official/local、
  最近同步 commit、状态）+ 注册仓库表单 + 每行「立即同步」。
- **同步执行**：点击同步→行内进度（克隆→解析→增量导入→一致性检查四步
  ProgressIndicator）；完成后展示增量报告（新增 x / 修改 y / 归档 z）。
- **更新历史 `/admin/syncs`**：每次同步记录（时间 / commit / 增量数字 / 耗时 / 结果），
  可展开看 qid 明细；异常同步保留旧版本标记。
- **蒸馏任务 `/admin/distill`**：队列表格（qid / 考点 / 状态 pending|running|
  succeeded|failed|pending_review）+「入队未蒸馏题目」「处理 N 条」按钮；
  知识卡审核页内嵌于详情：对比原文与蒸馏结果，「通过 / 驳回（填原因）」。
- **考点管理 `/admin/points`**：三级树 + 新建/合并/停用（停用需 ConfirmDialog，
  有题目挂载时提示转移）。
- **模型管理 `/admin/models`**：Base URL / API Key（掩码）/ 模型名 / 超时 +
  「连通性测试」按钮（真实请求 1 次，显示延迟与返回样例）。
- **Prompt 管理 `/admin/prompts`**：Prompt 列表（蒸馏 / AI 讲解 / 考后分析）+
  版本对比 + 试运行（选 1 道真实题目预览输出）。
- **日志管理 `/admin/logs`**：四类日志 Tab（导入/同步/蒸馏/审计），DataTable +
  时间倒序 + 级别过滤 + 详情展开。

## 六、页面交互说明（全局规则）

| 规则 | 约定 |
| --- | --- |
| 主操作 | 每屏一个 brand 实心主按钮；其余为描边/文字按钮 |
| 表单校验 | 失焦校验 + 提交前汇总；错误文案在字段下方 12px error 色 |
| 危险操作 | 一律 ConfirmDialog（交卷 / 删除 / 停用 / 覆盖同步） |
| 自动保存 | 答题数据 2s 防抖上报；成功不打扰，失败本地暂存并静默重试 |
| 跳转保留 | 从列表进入详情后返回，恢复原筛选与页码 |
| 加载反馈 | ≥300ms 显示骨架屏；按钮内 loading；禁止整页白屏 |
| 空态 | 一律 EmptyState 且给出下一步动作（从不显示裸表格空态） |
| 错误 | 统一 ErrorState；401 跳登录；403 提示无权限 |
| 键盘 | 答题页 A–D 选答案、←/→ 切题、M 标记、Enter 下一题 |
| 移动端 | <768px：侧栏→汉堡抽屉；答题页三栏→纵向堆叠（导航抽屉化） |

## 七、页面状态说明（统一四态）

每个数据区块必须实现且仅实现以下四态之一：

1. **Loading**：骨架屏（形状贴合最终内容），按钮禁用。
2. **Empty**：EmptyState（图标 + 原因 + CTA）。区分「无数据」与「筛选无结果」两种文案。
3. **Error**：ErrorState + 重试；连续 2 次失败后建议检查网络或后台。
4. **Success**：正常渲染；局部刷新用行内 loading，不整卡闪烁。

会话类状态（答题）：进行中 / 已完成 / 已交卷 / 网络中断（可恢复）；
考试额外：倒计时进行中 / 时间到自动交卷。
任务类状态（同步、蒸馏）：排队 / 执行中 / 成功 / 失败（保留旧版本） / 待人工审核。

## 八、系统架构图与业务流程图

- 系统架构：`diagrams/system-architecture.html`
  （浏览器 SPA → Nginx 反代 → FastAPI 服务层 → SQLite/FTS5；外部 GitHub 仓库与
  OpenAI 兼容模型；NAS Docker 双容器部署）。
- 核心业务流程：`diagrams/core-workflow.html`
  （真题导入 → 题库整理 → AI 蒸馏（失败→人工审核分支）→ 知识库 → 刷题 → 模考 →
  错题分析 → AI 个性化学习闭环，答错回流错题本重练）。
- 用户学习旅程：`diagrams/user-journey.html`
  （学习者视角：进入平台 → 学习练习 → 巩固提升，AI 助手与数据资产双支撑）。
- 页面路由结构：`diagrams/page-funnel.html`
  （SPA 路由树：八大一级入口与各页二级视图，与本文 §4、§九-2 对齐）。
- 同步状态机：`diagrams/sync-state.html`
  （GitHub 题库同步生命周期：空闲→拉取→比对→增量→蒸馏入队→完成；冲突/失败一律保留旧版本可回滚）。
- 模拟考试流程：`diagrams/exam-flow.html`
  （考前配置 → 考中答题/计时/自动保存/断线恢复 → 交卷确认 → 成绩报告 → 考后分析）。
- 错题闭环：`diagrams/wrongbook-flow.html`
  （答错自动入册 → AI 错误归因 → 遗忘曲线复习计划 → 重练 → 掌握判定回流）。
- 知识库结构：`diagrams/kb-navigator.html`
  （六大模块 → 二级分类 → 三级考点树，知识卡按考点挂载）。

## 九、设计交付物清单

| # | 交付物 | 路径 |
| --- | --- | --- |
| 1 | 完整页面清单 | 本文 §4.1–4.2 |
| 2 | 页面路由结构 | 本文 §4.1–4.2（与 `frontend/src/router/index.ts` 对齐）＋ `diagrams/page-funnel.html` |
| 3 | 前端导航结构 | 本文 §4.3 |
| 4 | 页面组件结构 | 本文 §3.4 + §5 各页结构 |
| 5 | 设计变量 | 本文 §3.1–3.3（实现落位于 `frontend/src/assets/tokens.css`） |
| 6 | 页面交互说明 | 本文 §6 |
| 7 | 页面状态说明 | 本文 §7 |
| 8 | 系统架构图 | `diagrams/system-architecture.html` |
| 9 | 主要业务流程图 | `diagrams/core-workflow.html` ＋ `diagrams/user-journey.html`、`diagrams/sync-state.html`、`diagrams/exam-flow.html`、`diagrams/wrongbook-flow.html`、`diagrams/kb-navigator.html` |
| 10 | 页面设计图稿 | `mockups/dashboard.html`、`mockups/answering.html`、`mockups/analysis.html`、`mockups/knowledge-card.html`、`mockups/admin-dashboard.html`（✅ 5 张全部产出，2026-12-11，单文件离线、无外部资源） |

## 十、规范 → 实现差异表（专项任务 02 开发完成后回填）

> 下表为 2026-12-11 前端开发完成后的实际状态。**规范是视觉与结构基准，实现以本表「处理结果」列为准**；两者不一致时以实现为准并保留本表作为差异记录。

| 项 | 本规范 | 实现现状 | 处理结果 |
| --- | --- | --- | --- |
| 成功色 | #16A34A | #10B981 | ✅ 已按规范替换（`frontend/src/assets/tokens.css`） |
| 大卡片圆角 | 14px | 12px | ✅ 已按规范替换（`tokens.css`） |
| 组件库 | 18 组件 | ✅ 18 个全部落地 | `common/` 15 个 + `question/` 2 个（QuestionCard、AnswerOption）+ `knowledge/KnowledgeCardView` + `exam/` 2 个（AnswerSheet、CountdownTimer）；旧版根级 `AppHeader/PageHeader/SideNav/StatCard/StatePanel.vue` 已删除，改名 `SideNav`→`AppSidebar`、拆出 `EmptyState/LoadingState/ErrorState` |
| 管理端路由 | 9 页 | ✅ 12 页（多出题库管理、系统设置） | 规范 §4.2 全部落地：`admin-dashboard / admin-repositories / admin-history / admin-distillation / admin-knowledge / admin-cards / admin-models / admin-prompts / admin-logs`，另补 `admin-questions`（题库管理）、`admin-settings`（系统设置） |
| AnswerOption 三态 | 选中/正确/错误 | ✅ 四态 | `normal / selected / correct / wrong` |
| 考试倒计时恢复 | 服务端 remaining 为准 | 服务端 remaining 为准，前端仅展示与本地 tick | ✅ 已对齐：`ExamSessionView` 展示用服务端下发 `remaining_seconds`，本地 tick 只做倒计时显示，交卷以服务端校验为准 |
| 学习端路由前缀 | `/questions`、`/wrong`、`/ai` | `/question-bank`、`/wrong-book`、`/ai-assistant` | ✅ 语义化命名，与 `frontend/src/router/index.ts` 统一；另新增 `/favorites`（收藏夹）与 `/login` |
| 5 张高保真图稿 | `mockups/*.html` | ✅ 5 张全部产出 | `docs/design/mockups/`：`dashboard.html`、`answering.html`、`analysis.html`、`knowledge-card.html`、`admin-dashboard.html`；单文件离线、复用 `tokens.css` 变量、无外部资源，每张均含状态示例与「对应 Vue 实现」附录表 |
| 键盘快捷键 | A–D / ←→ / M / Enter | ✅ 全部实现 | `frontend/src/composables/useAnswerKeyboard.ts`，答题页与考试页共用；输入框聚焦时不劫持按键 |
| 2s 防抖自动保存 | 答题数据 2s 防抖上报 | ✅ 已实现 | `frontend/src/stores/practiceSession.ts` 的 `selectAnswerDebounced` + `scheduleSync` / `flushScheduled`；切题前 flush，卸载前 flush |
| 列表返回保留筛选与页码 | 从详情返回恢复筛选与页码 | ✅ 已实现 | 列表页把筛选与页码写入路由 query，详情页返回时带回；覆盖 `question-bank`、`wrong-book`、`favorites`、`knowledge` 及管理端 `questions`、`sync-history`、`logs` 共 7 页，均含挂载前 `readQuery()` 恢复 + watch `syncQuery()` 写回 + 非法值回退默认值 |

### 尚未覆盖的规范项

- 无阻断项。§九-10 的 5 张高保真页面图稿已于 2026-12-11 全部产出（`docs/design/mockups/`）。
- §3.4 要求的 `Pagination` 每页条数 20/50/100 三档已在组件内实现并对齐规范，各列表页默认使用 20；档位切换入口为可选体验增强项（非阻断）。
