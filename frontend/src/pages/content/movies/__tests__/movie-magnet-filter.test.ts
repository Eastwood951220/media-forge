import { describe, expect, it } from 'vitest'
import { buildMovieFilterDefaultState, buildMovieFilterParams, type MovieFilterState } from '../utils/movieFilter'

describe('movie magnet type filter', () => {
  it('preserves an LTX filter default and passes it to the API', () => {
    const state = buildMovieFilterDefaultState({
      magnetType: { visible: true, order: 24, defaultValue: 'ltx' },
    })
    expect(state.magnetType).toBe('ltx')
  })
  it('passes the chosen type to the movie list API', () => {
    const state = {
      search: '', magnetType: 'both',
      selectedActors: [], selectedActorsNot: [], selectedTags: [], selectedTagsNot: [],
      selectedDirectors: [], selectedDirectorsNot: [], selectedMakers: [], selectedMakersNot: [],
      selectedSeries: [], selectedSeriesNot: [],
      releaseDateFrom: null, releaseDateTo: null, createdAtFrom: null, createdAtTo: null,
      jellyfinLastPlayedFrom: null, jellyfinLastPlayedTo: null,
    } as MovieFilterState
    expect(buildMovieFilterParams(state).magnet_type).toBe('both')
    expect(buildMovieFilterParams({ ...state, magnetType: 'ltx' }).magnet_type).toBe('ltx')
  })

  it('uses a configured default type', () => {
    const defaults = buildMovieFilterDefaultState({
      magnetType: { visible: true, order: 24, defaultValue: 'cracked' },
    })
    expect(defaults.magnetType).toBe('cracked')
  })
})
