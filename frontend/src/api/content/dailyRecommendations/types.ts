export type DailyRecommendationKind =
  | 'today_new'
  | 'today_first'
  | 'yesterday_new'
  | 'yesterday_first'
  | 'day_before_yesterday'

export type DailyRecommendationLabel = DailyRecommendationKind
  | 'day_before_yesterday_new'
  | 'day_before_yesterday_first'

export interface DailyRecommendation {
  id: string
  source_key: string
  source_url: string
  code: string
  title: string
  cover: string
  rating: number | null
  rating_count: number
  release_date: string | null
  tags: string[]
  labels: DailyRecommendationLabel[]
  label_texts: string[]
  event_date: string
  fetched_date: string
  page_number: number
  position: number
  saved: boolean
  movie_id: string | null
  saved_at: string | null
  storage_task_id: string | null
  created_at: string | null
  updated_at: string | null
  rank?: number
  tab?: RankingTab
}

export interface DailyRecommendationListParams {
  kind?: DailyRecommendationKind
  keyword?: string
  has_chinese_sub?: boolean
  page: number
  limit: number
}

export type DailyRecommendationCounts = Record<DailyRecommendationKind, number>

export interface DailyRecommendationPageData {
  rows: DailyRecommendation[]
  total: number
  all_total?: number
  page: number
  limit: number
  counts: DailyRecommendationCounts
  last_refreshed_at: string | null
}

export interface DailyRecommendationListResponse extends DailyRecommendationPageData {
  subtitle_view?: DailyRecommendationPageData
}

export interface DailyRecommendationRefreshResponse {
  count: number
  pages_fetched: number
  today_count: number
  yesterday_count: number
  last_refreshed_at: string
}

export interface DailyRecommendationSaveResponse {
  rows: DailyRecommendation[]
  movie_ids: string[]
}

export interface DailyRecommendationStorageTask {
  id: string
  status?: string
  [key: string]: unknown
}

export interface DailyRecommendationSaveAndStoreResponse
  extends DailyRecommendationSaveResponse {
  storage_task: DailyRecommendationStorageTask | null
}

export type RankingTab = 'playback' | 'top250' | 'ranking'

export type RankingPeriod = 'daily' | 'weekly' | 'monthly'

export type RankingCategory = 'censored' | 'uncensored' | 'western' | 'fc2'

export interface RankingRecommendation extends DailyRecommendation {
  rank: number
  tab: RankingTab
}

export interface RankingRecommendationListParams {
  tab: RankingTab
  period?: RankingPeriod
  category?: RankingCategory
  year?: number
  keyword?: string
  page: number
  limit: number
}

export interface RankingRecommendationListResponse {
  rows: RankingRecommendation[]
  total: number
  all_total?: number
  page: number
  limit: number
  last_refreshed_at: string | null
  tab: RankingTab
}

export interface RankingRecommendationRefreshParams {
  tab: RankingTab
  period?: RankingPeriod
  category?: RankingCategory
  year?: number
}

export interface RankingRecommendationRefreshResponse {
  count: number
  pages_fetched: number
  last_refreshed_at: string
  tab: RankingTab
}
