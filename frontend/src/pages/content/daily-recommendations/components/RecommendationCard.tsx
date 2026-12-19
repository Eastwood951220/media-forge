import { useState } from 'react'
import { StarFilled } from '@ant-design/icons'
import { Button, Space, Tag, Tooltip } from 'antd'
import type {
  DailyRecommendation,
  DailyRecommendationKind,
} from '@/api/content/dailyRecommendations/types'
import {
  KIND_LABELS,
  recommendationTagColor,
} from '../constants'
import styles from '../DailyRecommendationPage.module.less'

type CardAction = 'save' | 'store'

interface RecommendationCardProps {
  row: DailyRecommendation
  busyAction: CardAction | null
  disabled?: boolean
  onSave: (row: DailyRecommendation) => void
  onStore: (row: DailyRecommendation) => void
}

export function RecommendationCard({
  row,
  busyAction,
  disabled = false,
  onSave,
  onStore,
}: RecommendationCardProps) {
  const [coverFailed, setCoverFailed] = useState(false)
  const badges = row.tags.length
    ? row.tags
    : row.labels.map((label: DailyRecommendationKind) => KIND_LABELS[label])

  return (
    <article className={styles.card} data-testid="recommendation-card">
      <a
        className={styles.coverLink}
        href={row.source_url}
        target="_blank"
        rel="noreferrer"
        aria-label={`查看封面：${row.code || row.title || '影片'}`}
      >
        {row.cover && !coverFailed ? (
          <img
            className={styles.cover}
            src={row.cover}
            alt={row.code || row.title}
            loading="lazy"
            referrerPolicy="no-referrer"
            onError={() => setCoverFailed(true)}
          />
        ) : (
          <span className={styles.coverFallback}>{row.code || '暂无封面'}</span>
        )}
      </a>
      <div className={styles.cardBody}>
        <a
          className={styles.title}
          href={row.source_url}
          target="_blank"
          rel="noreferrer"
          title={row.title}
        >
          {row.title || row.code || '未命名影片'}
        </a>

        <div className={styles.ratingRow}>
          <StarFilled className={styles.starIcon} />
          <span>{row.rating != null ? `${row.rating.toFixed(2)}分` : '暂无评分'}</span>
          {row.rating_count > 0 && (
            <span className={styles.ratingCount}>由{row.rating_count}人评价</span>
          )}
        </div>

        <div className={styles.metaRow}>
          <span>{row.release_date || '-'}</span>
          <Space size={4} wrap>
            {row.saved && <Tag color="success">已保存</Tag>}
            {row.storage_task_id && (
              <a className={styles.storageLink} href={`/storage/tasks/${row.storage_task_id}`}>
                已建存储任务
              </a>
            )}
          </Space>
        </div>

        <div className={styles.badges}>
          {badges.map((tag) => (
            <Tag key={tag} color={recommendationTagColor(tag)} className={styles.badge}>
              {tag}
            </Tag>
          ))}
        </div>

        <div className={styles.cardActions}>
          <Tooltip title="保存到电影列表">
            <Button
              size="small"
              loading={busyAction === 'save'}
              disabled={disabled || row.saved || (busyAction !== null && busyAction !== 'save')}
              onClick={() => onSave(row)}
            >
              {row.saved ? '已保存' : '一键保存'}
            </Button>
          </Tooltip>
          <Tooltip title="保存并创建存储任务">
            <Button
              size="small"
              type="primary"
              loading={busyAction === 'store'}
              disabled={disabled || (busyAction !== null && busyAction !== 'store')}
              onClick={() => onStore(row)}
            >
              一键保存并存储
            </Button>
          </Tooltip>
        </div>
      </div>
    </article>
  )
}
