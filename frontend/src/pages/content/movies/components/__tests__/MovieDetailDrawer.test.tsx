import { App } from 'antd'
import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import MovieDetailDrawer from '../MovieDetailDrawer'

vi.mock('../MovieCoverImage', () => ({
  MovieCoverImage: () => <div data-testid="movie-detail-cover" />,
}))

describe('MovieDetailDrawer', () => {
  it('shows task attribution including the hidden daily recommendation task', () => {
    render(
      <App>
        <MovieDetailDrawer
          open
          detail={{
            id: 'movie-1',
            code: 'ROE-589',
            source_name: '测试影片',
            duration: 130,
            rating: 4.4,
            actors: [],
            tags: [],
            magnets: [],
            source_url: 'https://javdb.com/v/z4mQdJ',
            source_tasks: [
              { id: 'task-1', name: 'Madonna', is_system: false },
              { id: 'task-2', name: '每日推荐', is_system: true },
            ],
          }}
          onClose={() => undefined}
        />
      </App>,
    )

    expect(screen.getByText('任务归属')).toBeInTheDocument()
    expect(screen.getByText('Madonna')).toBeInTheDocument()
    expect(screen.getByText('每日推荐')).toBeInTheDocument()
  })
})
