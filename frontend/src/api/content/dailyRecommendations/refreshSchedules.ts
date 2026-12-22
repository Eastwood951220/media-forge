import { request } from '@/request'

export type RecommendationRefreshScheduleTab = 'daily' | 'playback' | 'top250' | 'ranking'

export type RecommendationRefreshScheduleType = 'daily' | 'weekly'

export interface RecommendationRefreshSchedule {
  tab: RecommendationRefreshScheduleTab
  label: string
  enabled: boolean
  schedule_type: RecommendationRefreshScheduleType
  time_of_day: string
  weekdays: number[]
  next_run_at: string | null
  last_run_at: string | null
  last_status: string | null
  last_message: string | null
}

export interface RecommendationRefreshSchedulePayload {
  tab: RecommendationRefreshScheduleTab
  enabled: boolean
  schedule_type: RecommendationRefreshScheduleType
  time_of_day: string
  weekdays: number[]
}

const REFRESH_SCHEDULES_URL = '/api/content/daily-recommendations/refresh-schedules'

export function fetchRecommendationRefreshSchedules(): Promise<RecommendationRefreshSchedule[]> {
  return request.get<RecommendationRefreshSchedule[]>(REFRESH_SCHEDULES_URL)
}

export function updateRecommendationRefreshSchedules(
  schedules: RecommendationRefreshSchedulePayload[],
): Promise<RecommendationRefreshSchedule[]> {
  return request.put<RecommendationRefreshSchedule[]>(REFRESH_SCHEDULES_URL, { schedules })
}
