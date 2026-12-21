import type { AccountCreate, AccountUpdate } from '@/api/sehuatang/accounts'

export function parseCookieJson(text: string): Record<string, unknown>[] {
  const value: unknown = JSON.parse(text)
  if (!Array.isArray(value) || !value.length) throw new Error('请输入非空 Cookie JSON 数组')
  for (const row of value) {
    if (
      !row ||
      typeof row !== 'object' ||
      !row.name ||
      typeof row.value !== 'string' ||
      !['sehuatang.org', 'www.sehuatang.org', 'sehuatang.net', 'www.sehuatang.net'].includes(
        String(row.domain).replace(/^\./, ''),
      )
    )
      throw new Error('Cookie 缺少字段或不属于本站')
  }
  return value as Record<string, unknown>[]
}
export const parseBoards = (text: string) =>
  Array.from(
    new Set(
      text
        .split(/[\n,，]+/)
        .map((s) => s.trim())
        .filter(Boolean),
    ),
  )
export const parseMessages = (text: string) =>
  Array.from(new Set(text.split('\n').filter((s) => s.trim())))
export const validWindow = (start: number, end: number) =>
  Number.isInteger(start) && Number.isInteger(end) && start >= 0 && start < end && end <= 1440
export const formatMinutes = (n: number) =>
  `${String(Math.floor(n / 60)).padStart(2, '0')}:${String(n % 60).padStart(2, '0')}`
export interface FormValues extends Omit<
  AccountCreate,
  'cookies' | 'board_ids' | 'reply_messages'
> {
  cookie_json?: string
  board_text?: string
  message_text?: string
  clear_password?: boolean
  clear_answer?: boolean
  clear_cookies?: boolean
}
export function buildPayload(values: FormValues, editing: boolean): AccountUpdate {
  const { cookie_json, board_text, message_text, ...body } = values
  const payload: AccountUpdate = { ...body }
  if (board_text !== undefined) payload.board_ids = parseBoards(board_text)
  if (message_text !== undefined) payload.reply_messages = parseMessages(message_text)
  if (payload.auth_mode === 'browser') {
    delete payload.password
    delete payload.answer
    delete payload.username
    payload.question_id = 0
  } else if (cookie_json?.trim()) payload.cookies = parseCookieJson(cookie_json)
  if (editing) {
    if (!payload.password) delete payload.password
    if (!payload.answer) delete payload.answer
  }
  if (payload.question_id === 0) payload.clear_answer = true
  if (!editing) {
    delete payload.clear_password
    delete payload.clear_answer
    delete payload.clear_cookies
  }
  return payload
}
