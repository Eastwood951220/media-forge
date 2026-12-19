import type {
  DailyRecommendationCounts,
  DailyRecommendation,
  DailyRecommendationKind,
  DailyRecommendationLabel,
} from '@/api/content/dailyRecommendations/types'

export const DAILY_RECOMMENDATION_KINDS: DailyRecommendationKind[] = [
  'today_new',
  'today_first',
  'yesterday_new',
  'yesterday_first',
  'day_before_yesterday',
]

export const KIND_LABELS: Record<DailyRecommendationLabel, string> = {
  today_new: '今日新种',
  today_first: '今日首种',
  yesterday_new: '昨日新种',
  yesterday_first: '昨日首种',
  day_before_yesterday: '前日推荐',
  day_before_yesterday_new: '前日新种',
  day_before_yesterday_first: '前日首种',
}

export const EMPTY_COUNTS: DailyRecommendationCounts = {
  today_new: 0,
  today_first: 0,
  yesterday_new: 0,
  yesterday_first: 0,
  day_before_yesterday: 0,
}

export function recommendationTagColor(tag: string): string {
  if (tag.includes('中字')) return 'gold'
  if (tag.includes('含磁链')) return 'green'
  if (tag === '今日新种') return 'blue'
  if (tag === '今日首种') return 'geekblue'
  if (tag === '昨日新种') return 'cyan'
  if (tag === '昨日首种') return 'purple'
  if (tag === '前日新种') return 'geekblue'
  if (tag === '前日首种') return 'volcano'
  if (tag === '可播放') return 'default'
  return 'default'
}

export function formatRefreshTime(value: string | null | undefined): string {
  if (!value) return '尚未刷新'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(date)
}

export function isMagnetUpdateRecommendation(
  row: Pick<DailyRecommendation, 'saved' | 'labels'>,
): boolean {
  return row.saved && row.labels.some(
    (label) => label === 'today_new' || label === 'yesterday_new' || label === 'day_before_yesterday_new',
  )
}
