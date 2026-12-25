import { expect, it } from 'vitest'
import { router } from '@/routes'

it('keeps media settings without registering the retired task pages', () => {
  const paths = Object.keys(router.routesByPath)
  expect(paths).toContain('/storage/config/media')
  expect(paths.some(path => path.startsWith('/scraping/tasks'))).toBe(false)
})
