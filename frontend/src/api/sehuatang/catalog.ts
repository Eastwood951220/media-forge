import { request } from '@/request'
export type Section = 'topics' | 'jobs' | 'subscriptions'
export interface CatalogRow {
  id: number
  fid: string
  title?: string
  author?: string
  url?: string
  status?: string
  page?: number
  last_page?: number
  next_run?: string
  interval_hours?: number
  added?: number
  discovered?: string
  events?: { at: string; page: number; message: string }[]
  note?: string
  keyword?: string
}
const base = (id: string) => `/api/sehuatang/accounts/${id}/catalog`
export const listCatalog = (
  id: string,
  section: Section,
  params: Record<string, unknown>,
) =>
  request.get<{ items: CatalogRow[]; total: number }>(
    `${base(id)}/${section}`,
    params,
    { cache: false, repeatStrategy: 'none' },
  )
export const addCollection = (
  id: string,
  data: {
    fid: string
    page: number
    last_page: number
    interval_hours?: number
  },
) => request.post(`${base(id)}/jobs`, data)
export const addSubscription = (
  id: string,
  data: { fid: string; keyword: string; author: string },
) => request.post(`${base(id)}/subscriptions`, data)
export const removeSubscription = (id: string, sid: number) =>
  request.delete(`${base(id)}/subscriptions/${sid}`)

export const retryCollection = (id: string, jid: number) =>
  request.post(`${base(id)}/jobs/${jid}/retry`)

export const cancelCollection = (id: string, jid: number) =>
  request.post(`${base(id)}/jobs/${jid}/cancel`)
