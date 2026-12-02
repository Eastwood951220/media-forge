import { expect, it } from 'vitest'
import { getRouteTagMeta } from '../src/routes/tags'
import { router } from '../src/routes'

it('registers standalone sehuatang config with meaningful tag', () => {
  expect(Object.values(router.routesById).some((r) => r.fullPath === '/sehuatang/history')).toBe(
    true,
  )
  expect(getRouteTagMeta('/sehuatang/history').title).toBe('色花堂操作历史')
  expect(getRouteTagMeta('/sehuatang/config').title).toBe('色花堂配置')
  expect(Object.values(router.routesById).some((r) => r.fullPath === '/sehuatang/config')).toBe(
    true,
  )
})
