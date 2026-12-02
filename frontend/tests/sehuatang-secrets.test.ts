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

it('does not reuse a previous login pending account request', async () => {
  const { fetchAccounts } = await import('../src/api/sehuatang/accounts')
  const { useAuthStore } = await import('../src/stores/useAuthStore')
  const old = service.defaults.adapter
  const inflight: Array<{ token: string; finish: () => void }> = []
  let firstReady: () => void = () => {}
  const firstSeen = new Promise<void>((resolve) => {
    firstReady = resolve
  })
  service.defaults.adapter = (config) =>
    new Promise((resolve) => {
      const token = String(config.headers.get('Authorization'))
      inflight.push({
        token,
        finish: () =>
          resolve({
            config,
            data: {
              code: 200,
              data: {
                items: [{ name: token.endsWith('A') ? 'fake-A' : 'fake-B' }],
                credential_key_ready: true,
              },
            },
            status: 200,
            statusText: 'OK',
            headers: {},
            request: { responseType: '' },
          }),
      })
      firstReady()
    })
  let a: ReturnType<typeof fetchAccounts> | undefined,
    b: ReturnType<typeof fetchAccounts> | undefined
  try {
    useAuthStore.getState().setLoginState('SYNTHETIC_A')
    a = fetchAccounts()
    await firstSeen
    useAuthStore.getState().setLoginState('SYNTHETIC_B')
    b = fetchAccounts()
    await new Promise((resolve) => setTimeout(resolve, 0))
    expect(inflight.map((r) => r.token)).toEqual(['Bearer SYNTHETIC_A', 'Bearer SYNTHETIC_B'])
    inflight.forEach((r) => r.finish())
    expect((await b).items[0].name).toBe('fake-B')
  } finally {
    inflight.forEach((r) => r.finish())
    await Promise.allSettled([a, b])
    service.defaults.adapter = old
    useAuthStore.getState().logout()
  }
})
