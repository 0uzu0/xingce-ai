/** Shared API contract types — mirror of backend/app/schemas.py payloads. */

/* ------------------------------------------------------------------ *
 * Auth / user
 * ------------------------------------------------------------------ */

export type UserRole = 'student' | 'admin'

export interface User {
  id: number
  email: string
  full_name?: string | null
  role: UserRole | string
  is_active: boolean
  created_at?: string | null
}

export interface TokenResponse {
  access_token: string
  token_type: string
  expires_in: number
}

export interface HealthInfo {
  status: string
  questions?: number | null
  papers?: number | null
  database?: string | null
  version?: string | null
}

/* ------------------------------------------------------------------ *
 * Question bank
 * ------------------------------------------------------------------ */

export interface Question {
  id: number
  qid: string
  question_type?: string | null
  subject?: string | null
  module?: string | null
  second_level?: string | null
  point?: string | null
  difficulty?: string | null
  stem: string
  options: Record<string, string>
  answer?: string | null
  explanation?: string | null
  source?: string | null
  status?: string
  material?: string | null
  images?: string[]
  question_version_id?: number | null
  version_no?: number | null
  created_at?: string | null
  updated_at?: string | null
}

export interface QuestionListResult {
  total: number
  items: Question[]
}

export interface SearchHit {
  question_id?: number
  id?: number
  qid?: string
  stem?: string
  score?: number
  module?: string | null
  second_level?: string | null
  [key: string]: unknown
}

export interface SearchResult {
  total: number
  items: SearchHit[]
}

/* ------------------------------------------------------------------ *
 * Practice sessions
 * ------------------------------------------------------------------ */

export type PracticeMode = 'sequential' | 'random' | 'point' | 'paper' | 'wrong' | 'favorite'

export interface SessionQuestion {
  id: number
  question_id: number
  qid?: string | null
  seq: number
  question_version_id?: number | null
  answer?: string | null
  is_correct?: boolean | null
  answered_at?: string | null
  answer_snapshot?: Record<string, unknown> | null
  marked?: boolean | null
  time_spent_seconds?: number | null
  question?: Question | null
  stem?: string | null
  options?: Record<string, string>
  explanation?: string | null
  correct_answer?: string | null
  point?: string | null
  difficulty?: string | null
  module?: string | null
  count?: number | null
}

export interface PracticeStartRequest {
  mode?: PracticeMode | string | null
  count?: number | null
  limit?: number | null
  point?: string | null
  module?: string | null
  second_level?: string | null
  difficulty?: string | null
  paper_id?: number | null
  question_ids?: number[] | null
  qid?: string | null
  qids?: string[] | null
  duration_seconds?: number | null
  requested_mode?: string | null
}

export interface AnswerRequest {
  answer?: unknown
  question_id?: number | null
  qid?: string | null
  seq?: number | null
  answer_version?: number | string | null
  time_spent_seconds?: number | null
  marked?: boolean | null
  idempotency_key?: string | null
}

export interface AnswerResult {
  session_id?: number
  session_question_id?: number
  question_id?: number
  qid?: string | null
  answer?: string | null
  correct?: boolean | null
  is_correct?: boolean | null
  correct_answer?: string | null
  explanation?: string | null
  marked?: boolean | null
  saved?: boolean
  answered?: number
  correct_count?: number
  answered_count?: number
  score_json?: Record<string, unknown> | null
  answer_version?: number | string | null
  time_spent_seconds?: number | null
}

export interface FinishRequest {
  finish_token?: string | null
  auto_submit?: boolean | null
  reason?: string | null
  force?: boolean | null
}

export interface PracticeSession {
  id: number
  session_id?: number
  user_id?: number | null
  paper_id?: number | null
  status?: string | null
  mode?: PracticeMode | string | null
  requested_mode?: string | null
  mode_source?: string | null
  server_now?: string | null
  started_at?: string | null
  finished_at?: string | null
  deadline_at?: string | null
  duration_seconds?: number | null
  remaining_seconds?: number | null
  total_questions?: number
  current_index?: number
  finish_token?: string | null
  finish_reason?: string | null
  auto_submitted?: boolean | null
  answer_sheet?: SessionQuestion[]
  marked?: number[]
  version?: number | null
  snapshot?: Record<string, unknown> | null
  questions?: SessionQuestion[]
  score_json?: Record<string, unknown> | null
  answered_count?: number | null
  correct_count?: number | null
}

export interface ExamGenerateRequest {
  paper_id?: number | null
  mode?: PracticeMode | string | null
  count?: number | null
  question_count?: number | null
  duration_seconds?: number | null
  modules?: string[] | null
  module?: string | null
  points?: string[] | null
  difficulty?: string | null
  title?: string | null
  shuffle?: boolean | null
  seed?: number | null
}

export interface ExamReportItem {
  seq: number
  question_id?: number | null
  qid?: string | null
  stem?: string | null
  answer?: string | null
  correct_answer?: string | null
  is_correct?: boolean | null
  explanation?: string | null
  answer_snapshot?: Record<string, unknown> | null
  module?: string | null
  second_level?: string | null
  difficulty?: string | null
  answered_at?: string | null
  time_spent_seconds?: number | null
  marked?: boolean | null
  question_version_id?: number | null
  version_no?: number | null
  options?: Record<string, string>
  images?: string[]
}

export interface ExamReport {
  session_id?: number | null
  paper_id?: number | null
  total: number
  answered: number
  correct: number
  accuracy: number
  has_score_rule?: boolean | null
  items: ExamReportItem[]
  score?: number | null
  score_json?: Record<string, unknown> | null
  mode?: string | null
  requested_mode?: string | null
  duration_seconds?: number | null
  deadline_at?: string | null
  finish_reason?: string | null
  auto_submitted?: boolean | null
}

/* ------------------------------------------------------------------ *
 * Wrong book / favorites
 * ------------------------------------------------------------------ */

export interface WrongQuestionReview {
  id?: number
  question_id?: number | null
  qid?: string | null
  wrong_count?: number | null
  last_wrong_at?: string | null
  reviewed_at?: string | null
  created_at?: string | null
  updated_at?: string | null
  note?: string | null
  reason?: string | null
  outcome?: string | null
  correct?: boolean | null
  wrong_again?: boolean | null
  mastered?: boolean | null
  status?: string | null
  question?: Question | null
}

export interface WrongQuestion {
  id: number
  question_id?: number | null
  question_version_id?: number | null
  qid?: string | null
  stem?: string | null
  module?: string | null
  second_level?: string | null
  point?: string | null
  difficulty?: string | null
  count?: number | null
  wrong_count: number
  correct_count?: number | null
  last_wrong_at?: string | null
  answered_at?: string | null
  last_reviewed_at?: string | null
  last_review_outcome?: string | null
  mastered_at?: string | null
  note?: string | null
  reason?: string | null
  ai_cause?: string | null
  answer?: string | null
  correct_answer?: string | null
  explanation?: string | null
  options?: Record<string, string>
  images?: string[]
  status?: string | null
  mastered?: boolean | null
  resolved?: boolean | null
  mastery_status?: string | null
  mastery_score?: number | null
  reviews?: WrongQuestionReview[]
  review_history?: WrongQuestionReview[]
  created_at?: string | null
  updated_at?: string | null
  question?: Question | null
}

export interface WrongReviewRequest {
  action?: string | null
  correct?: boolean | null
  wrong_again?: boolean | null
  reason?: string | null
  note?: string | null
  mastered?: boolean | null
  status?: string | null
}

export interface Favorite {
  id: number
  question_id?: number | null
  qid?: string | null
  stem?: string | null
  created_at?: string | null
  note?: string | null
  question?: Question | null
}

/* ------------------------------------------------------------------ *
 * Statistics / training
 * ------------------------------------------------------------------ */

export interface StatsDailyRow {
  date: string
  answered: number
  correct: number
  accuracy?: number | null
  seconds?: number | null
  minutes?: number | null
}

export interface StatsModuleRow {
  module: string
  accuracy: number
  answered: number
  correct?: number | null
  seconds?: number | null
}

export interface StatsWeakPoint {
  point?: string | null
  name?: string | null
  module?: string | null
  second_level?: string | null
  answered?: number | null
  count?: number | null
  correct?: number | null
  accuracy?: number | null
  wrong?: number | null
  avg_seconds?: number | null
}

export interface StatsRepeatedError {
  question_id?: number | null
  qid?: string | null
  wrong_count?: number | null
  stem?: string | null
}

export interface UserStats {
  user_id?: number | null
  range_days?: number
  activities?: number
  answered?: number
  correct?: number
  accuracy?: number
  open_wrong_questions?: number
  sessions?: number
  answered_session_questions?: number
  study_minutes?: number
  total_seconds?: number
  avg_seconds?: number
  by_day?: Record<string, number> | null
  by_module?: Record<string, number>
  by_module_detail?: StatsModuleRow[]
  daily?: StatsDailyRow[]
  time_spent?: Record<string, number> | StatsDailyRow[] | null
  weak_points?: StatsWeakPoint[]
  repeated_errors?: StatsRepeatedError[]
  streak_days?: number
  total_questions?: number
  total_answers?: number
  total_sessions?: number
  correct_rate?: number
  favorite_count?: number
  wrong_count?: number
  updated_at?: string | null
}

export interface TrainingRecommendation {
  stage?: string | null
  type?: string | null
  point?: string | null
  name?: string | null
  second_level?: string | null
  module?: string | null
  mode?: string | null
  reason?: string | null
  count?: number | null
  priority?: number | null
  wrong_count?: number | null
  recommended_count?: number | null
  question_ids?: number[]
  insufficient_sample?: boolean | null
  accuracy?: number | null
  avg_seconds?: number | null
}

export interface TrainingRecommendations {
  user_id?: number | null
  generated_at?: string | null
  based_on?: string | null
  message?: string | null
  sample?: number | null
  sample_size?: number | null
  min_sample?: number | null
  answer_count?: number | null
  insufficient_sample?: boolean | null
  insufficient_samples?: boolean | null
  enough_samples?: boolean | null
  sufficient_sample?: boolean | null
  sample_count?: number | null
  basis?: {
    accuracy?: number | null
    weak_points?: StatsWeakPoint[]
    avg_seconds?: number | null
    repeated_errors?: StatsRepeatedError[]
  } | null
  plan?: TrainingRecommendation[]
  recommendations?: TrainingRecommendation[]
  weak_points?: TrainingRecommendation[]
}

export interface TrainingValidation {
  valid?: boolean
  passed?: boolean
  ok?: boolean
  unique?: boolean | null
  uniqueness?: boolean | null
  uniqueness_check?: boolean | null
  unique_check?: boolean | null
  calculation_valid?: boolean | null
  calculation_checked?: boolean | null
  calculation_passed?: boolean | null
  calculation_check?: boolean | null
  checks?: Record<string, boolean> | null
  issues?: string[]
  errors?: string[]
  warnings?: string[]
  score?: number | null
  message?: string | null
  arithmetic_expected?: string | null
}

export interface GeneratedQuestion {
  id?: number
  qid?: string | null
  question_type?: string | null
  module?: string | null
  second_level?: string | null
  point?: string | null
  difficulty?: string | null
  stem?: string | null
  question?: string | null
  analysis?: string | null
  options?: Record<string, string>
  answer?: string | null
  explanation?: string | null
  reasoning?: string | null
  validation?: TrainingValidation | null
  is_ai_generated?: boolean | null
  source_model?: string | null
  source_type?: string | null
  content_hash?: string | null
  images?: string[]
  question_version_id?: number | null
}

export interface GenerateQuestionsPayload {
  point?: string | null
  module?: string | null
  second_level?: string | null
  question_type?: string | null
  difficulty?: string | null
  count?: number | null
  mode?: string | null
  model?: string | null
  use_ai?: boolean | null
  prompt?: string | null
  instructions?: string | null
  replace?: boolean | null
  extra?: Record<string, unknown> | null
}

export interface GenerateQuestionsResult {
  items?: GeneratedQuestion[]
  questions?: GeneratedQuestion[]
  count?: number | null
  generated_by_model?: string | null
  is_ai_generated?: boolean | null
  note?: string | null
  skipped?: string[]
  validation?: TrainingValidation | null
  errors?: string[]
  message?: string | null
}

/* ------------------------------------------------------------------ *
 * AI tutor
 * ------------------------------------------------------------------ */

export interface AnswerSource {
  id?: number | null
  source_kind?: string | null
  source_type?: string | null
  kind?: string | null
  type?: string | null
  qid?: string | null
  ref_id?: number | string | null
  content?: string | null
  question_id?: number | null
  card_id?: number | null
  point_id?: number | null
  label?: string | null
  name?: string | null
  title?: string | null
  url?: string | null
  href?: string | null
  score?: number | null
  snippet?: string | null
  source?: string | null
  [key: string]: unknown
}

export interface AnswerSection {
  index: number
  title: string
  content: string
  key?: string | null
  label?: string | null
  heading?: string | null
  text?: string | null
  body?: string | null
  kind?: string | null
  local?: boolean | null
  source?: string | null
  sources?: AnswerSource[]
}

export interface TutorCitation {
  id?: number | null
  qid?: string | null
  ref_id?: number | string | null
  question_id?: number | null
  card_id?: number | null
  point_id?: number | null
  label?: string | null
  name?: string | null
  title?: string | null
  snippet?: string | null
  content?: string | null
  source_kind?: string | null
  source_type?: string | null
  source?: string | null
  kind?: string | null
  type?: string | null
  url?: string | null
  href?: string | null
  score?: number | null
  [key: string]: unknown
}

export interface TutorReply {
  answer?: string | null
  mode?: string | null
  intent?: string | null
  local?: boolean | null
  source?: string | null
  sources?: AnswerSource[]
  retrieved?: AnswerSource[]
  citations?: TutorCitation[]
  sections?: AnswerSection[]
  model?: string | null
  card_version?: number | null
  card?: KnowledgeCard | null
  question_id?: number | null
  question_version_id?: number | null
  session_id?: number | null
  created_at?: string | null
  elapsed_ms?: number | null
  tokens?: number | null
}

/* ------------------------------------------------------------------ *
 * Knowledge base
 * ------------------------------------------------------------------ */

export interface KnowledgePoint {
  id: number
  name: string
  level: number
  depth?: number | null
  subject?: string | null
  module?: string | null
  description?: string | null
  parent_id?: number | null
  parent_name?: string | null
  children?: KnowledgePoint[]
  question_count?: number | null
  count?: number | null
  created_at?: string | null
  updated_at?: string | null
}

export interface KnowledgeRelation {
  id: number
  relation_type: string
  weight: number | null
  from_point_id?: number | null
  to_point_id?: number | null
  from_question_id?: number | null
  to_question_id?: number | null
  source_id?: number | null
  target_id?: number | null
  from_name?: string | null
  to_name?: string | null
  note?: string | null
  created_at?: string | null
}

export interface KnowledgeCard {
  id: number
  point_id?: number | null
  title: string
  content: string
  status: string
  version?: number | string | null
  model?: string | null
  source?: string | null
  tags?: string[]
  created_at?: string | null
  updated_at?: string | null
  published_at?: string | null
  relation_count?: number | null
  question_count?: number | null
  summary?: string | null
  relations?: KnowledgeRelation[]
}

/**
 * One row of `GET /admin/knowledge/pending` and of the review response.
 * Field names follow the backend contract exactly (see docs/task05-frontend-fix-report.md).
 */
export interface PendingKnowledge {
  version_id: number | string
  card_id?: number | null
  point_name?: string | null
  card_title?: string | null
  version_no?: number | string | null
  status?: string | null
  source_qid?: string | null
  model?: string | null
  prompt_version?: string | null
  created_at?: string | null
  content_preview?: string | null
  /* legacy / optional aliases kept so older payloads still render */
  qid?: string | null
  question_id?: number | null
  question_version_id?: number | null
  title?: string | null
  updated_at?: string | null
  content?: string | null
  answer?: string | null
  explanation?: string | null
  card?: KnowledgeCard | null
  question?: Question | null
}

/* ------------------------------------------------------------------ *
 * Admin: dashboard / distillation / updates
 * ------------------------------------------------------------------ */

export interface AdminStats {
  questions: number
  papers: number
  users: number
  sessions: number
  answers: number
  repositories: number
  distill_pending: number
  logs: number
  exams?: number
  occurrences?: number
  total_questions?: number | null
  total_papers?: number | null
  total_users?: number | null
  total_sessions?: number | null
  knowledge_points?: number | null
  knowledge_cards?: number | null
  pending_knowledge?: number | null
  publish_batches?: number | null
  generated_questions?: number | null
  today_answers?: number | null
  accuracy?: number | null
}

export interface AdminTask {
  id: number
  task_id?: number | string | null
  task_type?: string | null
  qid?: string | null
  question_id?: number | null
  question_version_id?: number | null
  question_version_no?: number | null
  status: string
  model_name?: string | null
  model?: string | null
  prompt?: string | null
  prompt_version_name?: string | null
  retry_count?: number | null
  retries?: number | null
  error?: string | null
  error_message?: string | null
  created_at?: string | null
  updated_at?: string | null
  completed_at?: string | null
  started_at?: string | null
  finished_at?: string | null
  duration_ms?: number | null
  progress?: number | null
  total?: number | null
  done?: number | null
}

export interface DistillTask {
  id: number
  task_id?: number | string | null
  status: string
  priority?: number | null
  review_status?: string | null
  qid?: string | null
  question_id?: number | null
  question_version_id?: number | null
  prompt?: string | null
  model_name?: string | null
  total?: number | null
  done?: number | null
  pending?: number | null
  running?: number | null
  failed?: number | null
  success?: number | null
  created_at?: string | null
  updated_at?: string | null
  finished_at?: string | null
  message?: string | null
  error?: string | null
}

export interface UpdateReport {
  id: number | string
  report_no?: string | number | null
  repository?: string | number | null
  update_type?: string | null
  type?: string | null
  status?: string | null
  base_commit?: string | null
  head_commit?: string | null
  started_at?: string | null
  finished_at?: string | null
  created_at?: string | null
  questions_updated?: number | null
  questions_added?: number | null
  cards_generated?: number | null
  cards_updated?: number | null
  duration_seconds?: number | null
  counts?: Record<string, unknown> | null
  distill?: Record<string, unknown> | null
  timing?: Record<string, unknown> | null
  impact?: unknown
  exceptions?: unknown
  message?: string | null
  error?: string | null
  summary?: string | Record<string, unknown> | null
}

/* ------------------------------------------------------------------ *
 * Admin: publish batches
 * ------------------------------------------------------------------ */

export interface PublishValidationCheck {
  key?: string | null
  label?: string | null
  name?: string | null
  ok?: boolean | null
  passed?: boolean | null
  valid?: boolean | null
  level?: string | null
  message?: string | null
  detail?: string | null
}

export interface PublishValidation {
  valid?: boolean
  passed?: boolean
  ok?: boolean
  status?: string | null
  errors?: string[]
  warnings?: string[]
  checks?: PublishValidationCheck[] | Record<string, boolean | string> | null
  items?: PublishValidationCheck[] | null
  batch_id?: number | string | null
  batch_no?: string | number | null
  question_count?: number | null
  item_count?: number | null
  published_cards?: number | null
  checked_at?: string | null
  message?: string | null
}

/** Result of `POST /admin/publish/{batch_id}/publish`. */
export interface PublishResult {
  ok?: boolean
  batch_id?: number | string | null
  status?: string | null
  published_cards?: number | null
  errors?: string[]
  message?: string | null
}

export interface PublishBatch {
  id: number | string
  batch_no?: string | number | null
  name?: string | null
  note?: string | null
  status?: string | null
  validation?: PublishValidation | string | null
  item_count?: number | null
  question_count?: number | null
  version_id?: number | null
  created_at?: string | null
  built_at?: string | null
  published_at?: string | null
  created_by?: number | null
}

/* ------------------------------------------------------------------ *
 * Admin: repositories / sync
 * ------------------------------------------------------------------ */

export interface SourceInfo {
  id: number
  name: string
  full_name?: string | null
  url?: string | null
  repo_url?: string | null
  role?: string | null
  is_fork?: boolean | null
  enabled?: boolean | null
  is_enabled?: boolean | null
  upstream?: string | null
  fork_of?: string | null
  branch?: string | null
  base_commit?: string | null
  priority?: number | null
  last_sync_commit?: string | null
  last_synced_at?: string | null
  created_at?: string | null
}

export interface RepoInfo {
  id: number
  name: string
  full_name?: string | null
  url: string
  repo_url?: string | null
  branch?: string | null
  role?: string | null
  is_fork?: boolean | null
  enabled?: boolean | null
  is_enabled?: boolean | null
  upstream?: string | null
  fork_of?: string | null
  base_commit?: string | null
  last_sync_commit?: string | null
  last_sync_at?: string | null
  last_synced_at?: string | null
  head_commit?: string | null
  priority?: number | null
  /** Data-source lineage (Task-05): fork → parent repository row. */
  parent_repository_id?: number | null
  /** Owner/name of the upstream even when it is not registered locally. */
  upstream_full_name?: string | null
  /** Per-repository scheduled sync. */
  auto_sync_enabled?: boolean | null
  sync_interval_minutes?: number | null
  last_auto_sync_at?: string | null
  /** Soft-delete markers: archived rows are hidden unless include_archived=true. */
  is_archived?: boolean | null
  archived_at?: string | null
  deleted_at?: string | null
}

/** One row of GET /admin/sync/schedule. */
export interface SyncScheduleEntry {
  repository_id: number
  full_name: string
  branch?: string | null
  role?: string | null
  auto_sync_enabled: boolean
  sync_interval_minutes: number
  last_auto_sync_at?: string | null
  next_due_at?: string | null
  is_due: boolean
}

/** One row of POST /admin/sync/run-due results. */
export interface SyncRunDueResult {
  repository_id: number
  status: 'success' | 'failed'
  report?: SyncReport | null
  error?: string | null
}

export interface SyncRunDueResponse {
  checked: number
  synced: number
  failed: number
  results: SyncRunDueResult[]
}

/** GET /admin/knowledge/impact response. */
export interface KnowledgeImpactReport {
  changed_question_ids: number[]
  question_ids: number[]
  qids: string[]
  affected_question_count: number
  items: Array<{
    question_id: number
    qid: string
    point_ids: number[]
    card_ids: number[]
    relation_ids: number[]
  }>
  point_ids: number[]
  card_ids: number[]
  relation_ids: number[]
  rebuild_required: boolean
  markdown: string
}

export interface SyncDiffFile {
  path: string
  change_type?: string | null
  file_hash?: string | null
  new_hash?: string | null
  old_hash?: string | null
}

export interface SyncDiffItem {
  qid?: string | null
  change_type?: string | null
  fields?: string[]
  from_path?: string | null
  to_path?: string | null
  answer?: boolean | string | null
  explanation?: boolean | string | null
  image?: boolean | string | null
  images?: boolean | string[] | null
  dir_moved?: boolean | string | null
}

export interface SyncDiffReport {
  repository_id?: number | null
  base_commit?: string | null
  head_commit?: string | null
  generated_at?: string | null
  files?: SyncDiffFile[]
  questions?: SyncDiffItem[]
  counts?: Record<string, number> | null
  summary?: string | Record<string, unknown> | null
  report?: unknown
  total?: number | null
}

export interface SyncChange {
  qid?: string | null
  type?: string | null
  change_type?: string | null
  module?: string | null
  note?: string | null
  reason?: string | null
  detail?: string | null
  path?: string | null
}

export interface SyncReport {
  id?: number | null
  repository_id?: number | null
  repository?: Record<string, unknown> | null
  history?: Record<string, unknown> | null
  report?: Record<string, unknown> | null
  repository_name?: string | null
  status?: string | null
  branch?: string | null
  commit?: string | null
  commit_sha?: string | null
  started_at?: string | null
  finished_at?: string | null
  base_commit?: string | null
  head_commit?: string | null
  dry_run?: boolean | null
  applied?: boolean | null
  protected?: boolean | null
  blocked?: boolean | null
  reason?: string | null
  official_overwritten?: boolean | null
  checks?: Record<string, unknown> | null
  added?: number | null
  modified?: number | null
  unchanged?: number | null
  archived?: number | null
  files_added?: number | null
  files_modified?: number | null
  files_deleted?: number | null
  questions_added?: number | null
  questions_updated?: number | null
  questions_deleted?: number | null
  questions_skipped?: number | null
  duration_seconds?: number | null
  changes?: SyncChange[]
  errors?: string[]
  summary?: Record<string, unknown> | null
  error?: string | null
  message?: string | null
}

export interface SyncHistory {
  id: number
  repository_id: number
  status: string
  started_at: string
  finished_at?: string | null
  commit_sha?: string | null
  trigger?: string | null
  dry_run?: boolean | null
  duration_seconds?: number | null
  summary?: Record<string, unknown> | null
  error?: string | null
  message?: string | null
}

/** Result of `POST /admin/sync/apply`. */
export interface SyncApplyResult {
  stats?: {
    added?: number
    modified?: number
    deleted?: number
    unchanged?: number
    enqueued?: number
    [key: string]: number | undefined
  } | null
  changed_question_ids?: number[]
  impact?: Record<string, unknown> | null
  sync_history_id?: number | null
  batch_id?: number | null
  message?: string | null
  error?: string | null
}

/* ------------------------------------------------------------------ *
 * Shared: paginated envelope
 * ------------------------------------------------------------------ */

/**
 * Backend `PageOut` envelope: `{items, total, page, page_size}`.
 * The frontend never trusts the shape blindly — `unwrapPage()` in
 * `@/api/admin` normalises both `{items: []}` and bare arrays into this.
 */
export interface PageOut<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}
