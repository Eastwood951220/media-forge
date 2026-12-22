import { request } from '@/request'
import type {
  RankingRecommendationListParams,
  RankingRecommendationListResponse,
  RankingRecommendationRefreshParams,
  RankingRecommendationRefreshResponse,
} from './types'

export type {
  RankingCategory,
  RankingPeriod,
  RankingRecommendation,
  RankingRecommendationListParams,
  RankingRecommendationListResponse,
  RankingRecommendationRefreshParams,
  RankingRecommendationRefreshResponse,
  RankingTab,
} from './types'

const RANKINGS_URL = '/api/content/daily-recommendations/rankings'
const RANKING_REQUEST_CONFIG = { timeout: 120_000 }

export function fetchRankingRecommendations(
  params: RankingRecommendationListParams,
): Promise<RankingRecommendationListResponse> {
  return request.get<RankingRecommendationListResponse>(
    RANKINGS_URL,
    params,
    RANKING_REQUEST_CONFIG,
  )
}

export function refreshRankingRecommendations(
  params: RankingRecommendationRefreshParams,
): Promise<RankingRecommendationRefreshResponse> {
  return request.post<RankingRecommendationRefreshResponse>(
    `${RANKINGS_URL}/refresh`,
    params,
    RANKING_REQUEST_CONFIG,
  )
}
