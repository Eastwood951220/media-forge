import { render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { SideMenu } from '../src/layout/Sidebar'
vi.mock('@tanstack/react-router', () => ({
  useNavigate: () => vi.fn(),
  useRouterState: () => '/sehuatang/config',
}))
it('places sehuatang immediately before content management without moving dashboard', () => {
  render(<SideMenu collapsed={false} />)
  const module = screen.getByText('色花堂', { exact: true }).closest('li')
  expect(module?.nextElementSibling?.textContent).toContain('内容管理')
  const menu = screen.getAllByRole('menu')[0]
  expect(menu.querySelector(':scope > li')?.textContent).toContain('仪表盘')
})
