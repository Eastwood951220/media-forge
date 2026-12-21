import { request } from '@/request'

export interface AccountCreate {
  name: string
  base_url?: string
  auth_mode: 'password' | 'cookie' | 'browser'
  username?: string
  password?: string
  question_id?: number
  answer?: string
  cookies?: Record<string, unknown>[]
  enabled?: boolean
  signin_enabled?: boolean
  reply_enabled?: boolean
  signin_window_start?: number
  signin_window_end?: number
  reply_window_start?: number
  reply_window_end?: number
  reply_count?: number
  board_ids?: string[]
  reply_messages?: string[]
}
export type AccountUpdate = Partial<AccountCreate> & {
  clear_password?: boolean
  clear_answer?: boolean
  clear_cookies?: boolean
}
export interface AccountResponse extends Omit<AccountCreate, 'password' | 'answer' | 'cookies'> {
  id: string
  config_version?: number
  chrome_account_bound?: boolean
  has_password: boolean
  has_answer: boolean
  has_cookies: boolean
  session_status: string
  paused: boolean
  pause_reason?: string
  next_signin_at?: string
  next_reply_at?: string
  weekly_rest_days?: string[]
  planning_note?: string
}
export interface ActionResponse {
  account_id?: string | null
  account_name_snapshot?: string
  local_date?: string
  started_at?: string
  submitted_at?: string
  confirmed_at?: string
  id: string
  kind: string
  status: string
  scheduled_at: string
  expires_at: string
  tid?: string
  board_id?: string
  message_snapshot?: string
  safe_message?: string
  remote_url?: string
}
export interface ActionPage {
  items: ActionResponse[]
  total: number
  page: number
  size: number
}
const BASE = '/api/sehuatang/accounts'
// QueryClient already deduplicates inside the login scope; never share transport promises across users.
const PRIVATE_READ = { repeatStrategy: 'none' as const, cache: false }
export const fetchAccounts = () =>
  request.get<{ items: AccountResponse[]; credential_key_ready: boolean; chrome_configured?: boolean; writes_verified?: boolean }>(
    BASE,
    undefined,
    PRIVATE_READ,
  )
export const createAccount = (body: AccountCreate) =>
  request.post<AccountResponse>(BASE, body, { isRepeatSubmit: false })
export const updateAccount = (id: string, body: AccountUpdate) =>
  request<AccountResponse>({
    url: `${BASE}/${id}`,
    method: 'patch',
    data: body,
  })
export const deleteAccount = (id: string) => request.delete(`${BASE}/${id}`)
export const testSession = (id: string) =>
  request.post<{ state: string; reason: string }>(`${BASE}/${id}/test-session`, undefined, {
    timeout: 120000,
  })
export const signin = (id: string) => request.post<{ message: string }>(`${BASE}/${id}/signin`)
export const reply = (id: string) =>
  request.post<{ action_id: string; status: string; scheduled_at: string; message: string }>(
    `${BASE}/${id}/reply`,
  )
export const pauseAccount = (id: string) => request.post(`${BASE}/${id}/pause`)
export const resumeAccount = (id: string) => request.post(`${BASE}/${id}/resume`)
export const fetchActions = (id: string, params: Record<string, unknown>) =>
  request.get<ActionPage>(`${BASE}/${id}/actions`, params, PRIVATE_READ)
export const verifyAction = (id: string, actionId: string) =>
  request.post<{ state: string; reason: string }>(
    `${BASE}/${id}/actions/${actionId}/verify`,
    undefined,
    { timeout: 60000 },
  )

export const fetchDailyActions = (params: Record<string, unknown>) =>
  request.get<ActionPage>('/api/sehuatang/actions', params, PRIVATE_READ)
