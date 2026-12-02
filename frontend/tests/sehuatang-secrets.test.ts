import { beforeEach, expect, it } from 'vitest'
import { service } from '../src/request/instance'
import { createAccount } from '../src/api/sehuatang/accounts'

beforeEach(() => {
  sessionStorage.clear()
})
it('does not persist credential-bearing creation payload in duplicate-submit storage', async () => {
  const old = service.defaults.adapter
  service.defaults.adapter = async (config) => ({
    config,
    data: { code: 200, data: { id: 'test' } },
    status: 200,
    statusText: 'OK',
    headers: {},
    request: { responseType: '' },
  })
  try {
    await createAccount({
      name: 'test',
      auth_mode: 'password',
      username: 'sample',
      password: 'SECRET_SAMPLE_ONLY',
      question_id: 7,
      answer: 'FAKE_ANSWER',
    })
    expect(sessionStorage.getItem('sessionObj') ?? '').not.toContain('SECRET_SAMPLE_ONLY')
    expect(sessionStorage.getItem('sessionObj') ?? '').not.toContain('FAKE_ANSWER')
  } finally {
    service.defaults.adapter = old
  }
})
