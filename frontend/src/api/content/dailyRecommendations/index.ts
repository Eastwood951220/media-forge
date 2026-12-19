import { request } from '@/request'
import type { CrawlRun } from '@/api/crawler/crawlerRun/types'
import type {
  DailyRecommendationListParams,
  DailyRecommendationListResponse,
  DailyRecommendationRefreshResponse,
  DailyRecommendationSaveAndStoreResponse,
  DailyRecommendationSaveResponse,
} from './types'

export type {
  DailyRecommendation,
  DailyRecommendationCounts,
  DailyRecommendationKind,
  DailyRecommendationLabel,
  DailyRecommendationListParams,
  DailyRecommendationListResponse,
  DailyRecommendationRefreshResponse,
  DailyRecommendationSaveAndStoreResponse,
  DailyRecommendationSaveResponse,
  DailyRecommendationStorageTask,
} from './types'

const BASE_URL = '/api/content/daily-recommendations'

export function fetchDailyRecommendations(
  params: DailyRecommendationListParams,
): Promise<DailyRecommendationListResponse> {
  return request.get<DailyRecommendationListResponse>(BASE_URL, params)
}

export function refreshDailyRecommendations(): Promise<DailyRecommendationRefreshResponse> {
  return request.post<DailyRecommendationRefreshResponse>(`${BASE_URL}/refresh`)
}

export function saveDailyRecommendations(ids: string[]): Promise<DailyRecommendationSaveResponse> {
  return request.post<DailyRecommendationSaveResponse>(`${BASE_URL}/save`, { ids })
}

export function saveAndStoreDailyRecommendations(
  ids: string[],
): Promise<DailyRecommendationSaveAndStoreResponse> {
  return request.post<DailyRecommendationSaveAndStoreResponse>(`${BASE_URL}/save-and-store`, { ids })
}


export function refreshDailyRecommendationMagnets(ids: string[]): Promise<CrawlRun> {
  return request.post<CrawlRun>(`${BASE_URL}/magnet-refresh`, { ids })
}
