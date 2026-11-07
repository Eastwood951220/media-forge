import { render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { fetchJavbusMovieCover, fetchScrapedMovieCover } from '@/api/movie'
import { MovieCoverImage } from '../MovieCoverImage'

vi.mock('@/api/movie', () => ({ fetchScrapedMovieCover: vi.fn(), fetchJavbusMovieCover: vi.fn() }))

const movie = {
  id: 'movie-1',
  code: 'AAA-001',
  cover: 'https://example.test/original.jpg',
  scraping_status: 'scraped' as const,
  scraping_folder: '/media/AAA-001',
  scraping_checked_at: '2026-10-30T00:00:00Z',
}

describe('MovieCoverImage', () => {
  beforeEach(() => {
    Object.defineProperty(URL, 'createObjectURL', { configurable: true, value: vi.fn(() => 'blob:scraped-cover') })
    Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, value: vi.fn() })
  })

  afterEach(() => vi.clearAllMocks())

  it('uses the scraped cover when available', async () => {
    vi.mocked(fetchScrapedMovieCover).mockResolvedValue(new Blob(['image'], { type: 'image/jpeg' }))

    render(<MovieCoverImage movie={movie} className="cover" />)

    expect(await screen.findByAltText('AAA-001')).toHaveAttribute('src', 'blob:scraped-cover')
    expect(fetchScrapedMovieCover).toHaveBeenCalledWith('movie-1', expect.any(AbortSignal), movie.scraping_checked_at)
  })

  it('falls back to the original cover when the local image is missing', async () => {
    vi.mocked(fetchScrapedMovieCover).mockRejectedValue(new Error('missing'))

    render(<MovieCoverImage movie={movie} className="cover" />)

    expect(await screen.findByAltText('AAA-001')).toHaveAttribute('src', movie.cover)
  })

  it('uses the original cover without a local request for an unscraped movie', () => {
    render(<MovieCoverImage movie={{ ...movie, scraping_status: 'not_scraped' }} className="cover" />)

    expect(screen.getByAltText('AAA-001')).toHaveAttribute('src', movie.cover)
    expect(fetchScrapedMovieCover).not.toHaveBeenCalled()
  })

  it('loads an unscraped JavBus cover through the authenticated API', async () => {
    vi.mocked(fetchJavbusMovieCover).mockResolvedValue(new Blob(['image'], { type: 'image/jpeg' }))
    render(<MovieCoverImage movie={{ ...movie, cover: 'https://www.javbus.com/pics/cover/test_b.jpg', scraping_status: 'not_scraped' }} className="cover" />)

    await waitFor(() => expect(screen.getByAltText('AAA-001')).toHaveAttribute('src', 'blob:scraped-cover'))
    expect(fetchJavbusMovieCover).toHaveBeenCalledWith('movie-1', expect.any(AbortSignal), 'https://www.javbus.com/pics/cover/test_b.jpg')
  })

  it('uses the JavBus cover when a scraped local cover is missing', async () => {
    vi.mocked(fetchScrapedMovieCover).mockRejectedValue(new Error('missing'))
    vi.mocked(fetchJavbusMovieCover).mockResolvedValue(new Blob(['image'], { type: 'image/jpeg' }))
    render(<MovieCoverImage movie={{ ...movie, cover: 'https://www.javbus.com/pics/cover/test_b.jpg' }} className="cover" />)

    await waitFor(() => expect(screen.getByAltText('AAA-001')).toHaveAttribute('src', 'blob:scraped-cover'))
    expect(fetchJavbusMovieCover).toHaveBeenCalledWith('movie-1', expect.any(AbortSignal), 'https://www.javbus.com/pics/cover/test_b.jpg')
  })

  it('shows a placeholder when the JavBus proxy cannot fetch the cover', async () => {
    vi.mocked(fetchJavbusMovieCover).mockRejectedValue(new Error('unavailable'))
    render(<MovieCoverImage movie={{ ...movie, cover: 'https://www.javbus.com/pics/cover/test_b.jpg', scraping_status: 'not_scraped' }} className="cover" />)

    await waitFor(() => expect(fetchJavbusMovieCover).toHaveBeenCalled())
    await waitFor(() => expect(screen.queryByAltText('AAA-001')).not.toBeInTheDocument())
    expect(screen.getByText('-')).toBeInTheDocument()
  })
})
