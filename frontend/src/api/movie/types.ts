export type MovieStorageStatus = 'not_stored' | 'storing' | 'stored'
export type JellyfinWatchStatus = 'played' | 'unplayed' | 'in_progress' | 'not_in_library'

export type MovieDeleteMode = 'database_only' | 'cloud_only' | 'database_and_cloud'

export interface MovieDeleteResult {
  deleted_movies: number
  deleted_magnets: number
  updated_movies: number
  cloud_deleted_folders: string[]
  cloud_missing_folders: string[]
  cloud_failed_folders: Array<Record<string, unknown>>
  nas_deleted_folders: string[]
  nas_missing_folders: string[]
  nas_failed_folders: Array<Record<string, unknown>>
}

export interface MovieMagnet {
  _id: string
  id: string
  movie_id?: string
  magnet?: string
  magnet_url: string
  name: string
  title?: string
  size?: string | number
  size_mb?: number
  size_text: string
  file_count?: number | null
  file_text?: string
  tags?: string[]
  has_chinese_sub: boolean
  date: string
  dedupe_key?: string
  weight?: number
  selected: boolean
}

export interface StorageLocation {
  path: string
  target_folder: string
  exists?: boolean
}

export interface MovieSourceTask {
  id: string
  name: string
  is_system: boolean
}

export interface Movie {
  _id: string
  id: string
  code: string
  source_url: string
  source_name: string
  cover: string
  release_date: string | null
  duration: number
  director: string
  maker: string
  series: string
  rating: number | null
  actors: string[]
  tags: string[]
  source_task_ids?: string[]
  source_task_url_ids?: string[]
  source_task_name?: string
  source_task_names: string[]
  source_tasks?: MovieSourceTask[]
  storage_locations?: string[]
  marked: boolean
  storage_status: MovieStorageStatus
  scraping_status?: 'scraped' | 'not_scraped' | null
  scraping_folder?: string
  scraping_checked_at?: string | null
  jellyfin_item_id?: string | null
  jellyfin_library_id?: string | null
  jellyfin_library_name?: string | null
  jellyfin_watch_status?: JellyfinWatchStatus | null
  jellyfin_playback_position_ticks?: number | null
  jellyfin_last_played_at?: string | null
  jellyfin_play_count?: number | null
  storage_summary: {
    last_status?: MovieStorageStatus
    storage_status?: MovieStorageStatus
    locations?: StorageLocation[]
    synced_at?: string
    [key: string]: unknown
  }
  // Detail-only: the list endpoint omits raw_detail to keep list responses small.
  raw_detail?: Record<string, unknown>
  magnets?: MovieMagnet[]
  selected_magnet_dedupe_key?: string | null
  has_chinese_sub?: boolean
  size?: number | string
  magnet?: string
  created_at: string | null
  updated_at: string | null
}

export interface MovieListResponse {
  items: Movie[]
  total: number
  page: number
  limit: number
  total_pages: number
}

export interface SelectOption<T = string> {
  value: T
  label: string
}

export type MovieFilterField =
  | 'actors' | 'tags' | 'director' | 'maker' | 'series'
  | 'actorsNot' | 'tagsNot' | 'directorNot' | 'makerNot' | 'seriesNot'
  | 'storageStatus' | 'scrapingStatus' | 'jellyfinWatchStatus' | 'jellyfinLibraryId' | 'magnetType' | 'ratingMin' | 'ratingMax'
  | 'actorsCountMin' | 'actorsCountMax'
  | 'releaseDateFrom' | 'releaseDateTo'
  | 'createdAtFrom' | 'createdAtTo'
  | 'jellyfinLastPlayedFrom' | 'jellyfinLastPlayedTo' | 'sortBy'

export interface MovieFilterConfigValue {
  visible: boolean
  order: number
  defaultValue?: unknown
}

export type MovieFilterConfig = Partial<Record<MovieFilterField, MovieFilterConfigValue>>

import type { CrawlRun } from '@/api/crawler/crawlerRun/types'

export interface MovieMagnetRefreshPayload {
  movie_ids: string[]
}

export type MovieMagnetRefreshResponse = CrawlRun
