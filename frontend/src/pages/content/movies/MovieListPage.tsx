import { useJellyfinRefreshStore } from '@/stores/useJellyfinRefreshStore'
import { useEffect, useMemo, useRef } from 'react'
import { useRouterState } from '@tanstack/react-router'
import { Button, Dropdown, Space } from 'antd'
import { DatabaseOutlined, DownOutlined, SyncOutlined } from '@ant-design/icons'
import type { StorageIndexRefreshMode } from '@/api/storage/storageIndex'
import BaseListPage from '@/components/BaseListPage'
import type { FilterItemConfig } from '@/api/movie'
import type { Movie } from '@/api/movie/types'
import FilterConfigDrawer from './components/FilterConfigDrawer'
import MovieDetailDrawer from './components/MovieDetailDrawer'
import MovieFilterBar from './components/MovieFilterBar'
import StoragePushModal from './components/StoragePushModal'
import { createMovieColumns } from './components/MovieTable'
import { useMovieDetail } from './hooks/useMovieDetail'
import { useMovieFilterConfig } from './hooks/useMovieFilterConfig'
import { useMovieFilters } from './hooks/useMovieFilters'
import { useMovieList } from './hooks/useMovieList'
import { useMovieListActions } from './hooks/useMovieListActions'
import { useMovieListRealtime } from './hooks/useMovieListRealtime'
import { useMoviePageSortDefault } from './hooks/useMoviePageSortDefault'
import { useMovieScraping } from './hooks/useMovieScraping'
import { useMovieStorageIndexActions } from './hooks/useMovieStorageIndexActions'
import { useMovieUrlDetail } from './hooks/useMovieUrlDetail'
import { useMovieTaskUrlSync } from './hooks/useMovieTaskUrlSync'
import { useStoragePush } from './hooks/useStoragePush'
import styles from './MovieListPage.module.less'

function MovieListPage() {
  const pathname = useRouterState({ select: (state) => state.location.pathname })
  const isActive = pathname === '/content/movies'
  const wasActiveRef = useRef(isActive)
  const jellyfinRevision = useJellyfinRefreshStore((state) => state.revision)
  const lastActiveJellyfinRevision = useRef(jellyfinRevision)
  const configHook = useMovieFilterConfig()
  const filterConfig = useMemo(
    () => configHook.config as Record<string, FilterItemConfig>,
    [configHook.config],
  )
  const filters = useMovieFilters({
    enabled: configHook.loaded,
    filterConfig: configHook.config,
  })
  const listReady = configHook.loaded && filters.optionsLoaded
  const effectiveParams = useMemo(
    () => (listReady ? filters.requestParams : undefined),
    [listReady, filters.requestParams],
  )
  const list = useMovieList(effectiveParams)
  const { refreshStorageFields, reload } = list
  const detail = useMovieDetail()
  const push = useStoragePush(list.reload)
  const storageIndex = useMovieStorageIndexActions({ reload: list.reload })
  const { scrapeMovies } = useMovieScraping()

  const actions = useMovieListActions({
    config: configHook.config,
    detail,
    filters,
    list,
    push,
  })
  const { confirmDeleteMovies, refreshMagnetsForMovies } = actions

  useMoviePageSortDefault({
    loaded: configHook.loaded,
    config: configHook.config,
    resetSort: list.resetSort,
  })

  useMovieUrlDetail(detail.showDetail)
  useMovieTaskUrlSync({ active: isActive, selectedTask: filters.form.selectedTask })
  useMovieListRealtime(list.applyStorageUpdates, list.applyScrapingUpdates)

  useEffect(() => {
    if (isActive && !wasActiveRef.current && listReady) {
      if (lastActiveJellyfinRevision.current !== jellyfinRevision) void reload()
      else void refreshStorageFields()
    }
    if (isActive) lastActiveJellyfinRevision.current = jellyfinRevision
    wasActiveRef.current = isActive
  }, [isActive, listReady, refreshStorageFields, reload, jellyfinRevision])

  const columns = useMemo(
    () => createMovieColumns({
      onViewDetail: detail.showDetail,
      onPush: push.openSinglePush,
      onDelete: (movie) => confirmDeleteMovies([movie]),
      onCd2Sync: storageIndex.handleCd2Sync,
      onRefreshMagnets: (movie) => refreshMagnetsForMovies([movie]),
      onScrape: (movie) => void scrapeMovies([movie]),
      cd2SyncingId: storageIndex.cd2SyncingId,
    }),
    [detail.showDetail, push.openSinglePush, confirmDeleteMovies, storageIndex.handleCd2Sync, storageIndex.cd2SyncingId, refreshMagnetsForMovies, scrapeMovies],
  )

  const queryNode = configHook.loaded ? (
    <MovieFilterBar
      filters={filters}
      sort={{ sortBy: list.sortBy, sortOrder: list.sortOrder, onChange: list.handleSortChange }}
      filterConfig={filterConfig}
      onSearch={list.search}
      onReset={actions.handleResetFilters}
      onConfigClick={() => configHook.setDrawerOpen(true)}
    />
  ) : undefined

  return (
    <div className={styles.page}>
      <BaseListPage<Movie>
        rowKey="_id"
        columnSettingsKey="content.movies"
        columns={columns}
        dataSource={list.data.items}
        loading={configHook.loading || filters.filtersLoading || list.loading}
        rowSelection={{
          selectedRowKeys: list.selectedRowKeys,
          onChange: list.setSelectedRowKeys,
        }}
        pagination={{
          current: list.page,
          total: list.data.total,
          pageSize: list.pageSize,
          showSizeChanger: true,
          pageSizeOptions: ['20', '50', '100', '200', '300'],
          showTotal: (count) => `共 ${count} 条`,
        }}
        queryNode={queryNode}
        toolbarLeft={(
          <Space>
            {list.selectedRowKeys.length > 0 && (
              <Button
                type="primary"
                size="small"
                onClick={() => void scrapeMovies(
                  list.data.items.filter((movie) => list.selectedRowKeys.includes(movie._id)),
                )}
              >
                批量刮削
              </Button>
            )}
            {list.selectedRowKeys.length > 0 && (
              <Button type="primary" size="small" onClick={actions.handleBulkPush}>
                批量推送
              </Button>
            )}
            {list.selectedRowKeys.length > 0 && (
              <Button danger size="small" onClick={actions.handleBatchDelete}>
                批量删除
              </Button>
            )}
            {list.selectedRowKeys.length > 0 && (
              <Button danger size="small" onClick={() => confirmDeleteMovies(list.data.items.filter((movie) => list.selectedRowKeys.includes(movie._id) && movie.jellyfin_watch_status === 'played'))} disabled={!list.data.items.some((movie) => list.selectedRowKeys.includes(movie._id) && movie.jellyfin_watch_status === 'played')}>
                批量删除已观看
              </Button>
            )}
            {list.selectedRowKeys.length > 0 && (
              <Button size="small" icon={<SyncOutlined />} onClick={actions.handleBulkRefreshMagnets}>
                批量更新磁力
              </Button>
            )}
            <Dropdown
              menu={{
                items: [
                  { key: 'full', label: '全量索引', icon: <DatabaseOutlined /> },
                  { key: 'incremental', label: '增量索引', icon: <SyncOutlined /> },
                ],
                onClick: ({ key }) => void storageIndex.handleRefreshStorageIndex(key as StorageIndexRefreshMode),
              }}
            >
              <Button size="small" loading={storageIndex.indexRefreshing !== null}>
                存储索引 <DownOutlined />
              </Button>
            </Dropdown>
            <Button
              size="small"
              icon={<SyncOutlined />}
              loading={list.syncingStorage}
              onClick={() => void list.syncStorageStatus()}
            >
              索引同步
            </Button>
          </Space>
        )}
        onRefresh={listReady ? list.reload : undefined}
        tableProps={{
          onChange: (pagination) => {
            const newPage = pagination.current ?? 1
            const newPageSize = pagination.pageSize ?? 20
            if (newPage !== list.page || newPageSize !== list.pageSize) {
              list.handlePageChange(newPage, newPageSize)
            }
          },
        }}
      />

      <MovieDetailDrawer
        open={detail.open}
        detail={detail.detail}
        onClose={detail.closeDetail}
        onFilterClick={actions.handleDetailFilterClick}
      />

      <FilterConfigDrawer
        open={configHook.drawerOpen}
        onClose={() => configHook.setDrawerOpen(false)}
        config={filterConfig}
        onSave={(cfg) => configHook.setConfig(cfg as typeof configHook.config)}
      />

      <StoragePushModal
        open={push.modalOpen}
        mode={push.pushMode}
        movies={push.pushMovies}
        selectedRowKeys={push.selectedKeys}
        loading={push.submitting}
        defaultAlias={push.defaultAlias}
        onCancel={push.closeModal}
        onSubmit={push.submitPush}
      />
    </div>
  )
}

export default MovieListPage
