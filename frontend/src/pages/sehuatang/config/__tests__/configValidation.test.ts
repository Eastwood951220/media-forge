import { describe, it, expect } from 'vitest'
import {
  parseCookieJson,
  parseBoards,
  parseMessages,
  validWindow,
  buildPayload,
} from '../utils/configValidation'

describe('sehuatang config', () => {
  it('rejects code, non-array cookies, and foreign domains', () => {
    expect(() => parseCookieJson('fetch("x")')).toThrow()
    expect(() => parseCookieJson('{}')).toThrow()
    expect(() => parseCookieJson('[{"name":"a","value":"b","domain":"evil.test"}]')).toThrow()
    expect(
      parseCookieJson('[{"name":"auth","value":"test","domain":".sehuatang.org"}]'),
    ).toHaveLength(1)
  })
  it('normalizes board ids and keeps nonblank message content', () => {
    expect(parseBoards('103\n104\n103')).toEqual(['103', '104'])
    expect(parseMessages(' hello \n\nworld')).toEqual([' hello ', 'world'])
    expect(validWindow(0, 1440)).toBe(true)
    expect(validWindow(1440, 1440)).toBe(false)
  })
  it('does not submit unchanged secrets or trim security answer', () => {
    const payload = buildPayload(
      {
        name: 'x',
        auth_mode: 'password',
        username: 'u',
        password: '',
        answer: ' answer ',
        question_id: 1,
        reply_enabled: false,
      },
      true,
    )
    expect(payload).not.toHaveProperty('password')
    expect(payload.answer).toBe(' answer ')
  })
})
