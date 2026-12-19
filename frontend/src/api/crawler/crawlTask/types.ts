export interface TaskUrlEntry {
  id?: string
  position?: number
  url: string
  url_type: string
  has_magnet?: boolean
  has_chinese_sub?: boolean
  sort_type?: number
  source?: string
  final_url?: string
  url_name?: string | null
}

export interface TaskLibraryMembership {
  id: string
  name: string
}

export interface CrawlTask {
  id: string
  _id?: string
  name: string
  storage_location: string
  jellyfin_libraries?: TaskLibraryMembership[]
  urls: TaskUrlEntry[]
  is_skip: boolean
  status: string
  task_id: string | null
  error_message: string | null
  total_found: number
  total_qualified: number
  owner_id: string
  created_at: string
  updated_at: string | null
  last_run_at: string | null
  last_run_status: string | null
  last_run_total?: number | null
  last_run_failed?: number | null
}

export interface PaginatedResponse<T> {
  rows: T[]
  total: number
  page?: number
  page_size?: number
  code?: number
  msg?: string
}

export interface CountResponse {
  total: number
}

export interface CrawlTaskCreateParams {
  name: string
  storage_location: string
  urls: TaskUrlEntry[]
  is_skip?: boolean
}

export interface BatchCrawlTaskCreateParams {
  urls: string[]
  has_magnet?: boolean
  has_chinese_sub?: boolean
  sort_type?: number
  is_skip?: boolean
}

export interface BatchCrawlTaskCreatedItem {
  url: string
  task: CrawlTask
}

export interface BatchCrawlTaskFailedItem {
  url: string
  reason: string
}

export interface BatchCrawlTaskCreateResult {
  created: BatchCrawlTaskCreatedItem[]
  failed: BatchCrawlTaskFailedItem[]
  created_count: number
  failed_count: number
}

export interface BatchCrawlTaskRunParams {
  task_ids: string[]
  crawl_mode: 'incremental' | 'full'
}

export interface BatchCrawlTaskRunAcceptedItem {
  task_id: string
  run_id: string
}

export interface BatchCrawlTaskRunFailedItem {
  task_id: string
  reason: string
}

export interface BatchCrawlTaskRunResult {
  accepted: BatchCrawlTaskRunAcceptedItem[]
  failed: BatchCrawlTaskRunFailedItem[]
  accepted_count: number
  failed_count: number
}

export interface CrawlTaskUpdateParams {
  name?: string
  urls?: TaskUrlEntry[]
  is_skip?: boolean
}

export interface CrawlTaskStats {
  total: number
  enabled: number
  disabled: number
}

export type DeleteMode = 'task_only' | 'task_and_movies' | 'task_movies_and_cloud'

export interface DeleteTaskResult {
  deleted_task: boolean
  deleted_runs: number
  deleted_detail_tasks: number
  updated_movies: number
  deleted_movies: number
  deleted_magnets: number
  cloud_delete: string
  cloud_deleted_folders: string[]
  cloud_missing_folders: string[]
  cloud_failed_folders: Array<Record<string, unknown>>
}

export interface TaskDictItem {
  id: string
  name: string
}

export type TaskRuntimeStatus = 'idle' | 'queued' | 'running' | 'stopped'

export interface CrawlTaskRuntimeSnapshot {
  task_id: string
  runtime_status: TaskRuntimeStatus
  latest_run_id: string | null
  state_updated_at: string
  last_run_at: string | null
}

export interface CrawlTaskRuntimeStats {
  total: number
  idle: number
  running: number
  queued: number
  stopped: number
}

export interface CrawlTaskRuntimeStatusResponse {
  tasks: CrawlTaskRuntimeSnapshot[]
  stats: CrawlTaskRuntimeStats
}

export interface TemporaryCrawlRunCreateParams {
  task_id: string
  detail_urls: string[]
}

export interface TaskUrlRunCreateParams {
  url_ids: string[]
  crawl_mode: 'incremental' | 'full'
}

export type TaskUrlRunFormValues = TaskUrlRunCreateParams

/** Response payload of run-start endpoints (normal run, URL subset run). */
export interface RunActionAcceptedResponse {
  accepted: boolean
  run_id: string
}

/** Lightweight URL entry for the task list view (no created_at/updated_at). */
export interface TaskUrlListItem {
  id: string
  position: number
  url: string
  url_type: string
  has_magnet: boolean
  has_chinese_sub: boolean
  url_name: string | null
}

/** Task row for the paginated list view (runtime fields are optional latest-run summary). */
export interface CrawlTaskListItem {
  id: string
  name: string
  storage_location: string
  jellyfin_libraries?: TaskLibraryMembership[]
  is_skip: boolean
  urls: TaskUrlListItem[]
  last_run_status?: string | null
  last_run_at?: string | null
  last_run_total?: number | null
  last_run_failed?: number | null
}

/** Standard paginated list wrapper. */
export interface PagedListResponse<T> {
  rows: T[]
  total: number
  page: number
  size: number
}

export interface CrawlTaskListResponse extends PagedListResponse<CrawlTaskListItem> {
  jellyfin_library_options?: TaskLibraryMembership[]
}
