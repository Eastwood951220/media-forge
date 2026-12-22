import { StarFilled } from '@ant-design/icons'
import { Button, Checkbox, Tag, Tooltip } from 'antd'
import type {
  DailyRecommendation,
  DailyRecommendationLabel,
} from '@/api/content/dailyRecommendations/types'
import { BlurredImage } from '@/components/BlurredImage'
import {
  KIND_LABELS,
  recommendationTagColor,
} from '../constants'
import styles from '../DailyRecommendationPage.module.less'

type CardAction = 'save' | 'store'

interface RecommendationCardProps {
  row: DailyRecommendation
  busyAction: CardAction | null
  selected: boolean
  disabled?: boolean
  onSelect: (id: string, selected: boolean) => void
  onSave: (row: DailyRecommendation) => void
  onStore: (row: DailyRecommendation) => void
}

export function RecommendationCard({
  row,
  busyAction,
  selected,
  disabled = false,
  onSelect,
  onSave,
  onStore,
}: RecommendationCardProps) {
  const badges = row.tags.length
    ? row.tags
    : row.labels.map((label: DailyRecommendationLabel) => KIND_LABELS[label])

  return (
    <article className={styles.card} data-testid="recommendation-card">
      <div className={styles.coverWrap}>
        <a
          className={styles.coverLink}
          href={row.source_url}
          target="_blank"
          rel="noreferrer"
          aria-label={`查看封面：${row.code || row.title || '影片'}`}
        >
          <BlurredImage
            src={row.cover}
            alt={row.code || row.title}
            className={styles.cover}
            imageClassName={styles.coverImage}
            preview={false}
            stopPropagation={false}
            referrerPolicy="no-referrer"
            fallback={<span className={styles.coverFallback}>{row.code || '暂无封面'}</span>}
          />
        </a>
        <Checkbox
          className={styles.imageCheckbox}
          checked={selected}
          aria-label={`选择 ${row.code || row.title}`}
          onClick={(event) => event.stopPropagation()}
          onChange={(event) => onSelect(row.id, event.target.checked)}
        />
        {typeof row.rank === 'number' && row.rank > 0 && (
          <span className={styles.rankBadge} aria-label={`榜单第 ${row.rank} 名`}>
            #{row.rank}
          </span>
        )}
      </div>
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
          {row.release_date && <span className={styles.ratingCount}>{row.release_date}</span>}
        </div>

        {row.storage_task_id && (
          <a className={styles.storageLink} href={`/storage/tasks/${row.storage_task_id}`}>
            已建存储任务
          </a>
        )}

        <div className={styles.badges}>
          {badges.map((tag) => (
            <Tag key={tag} color={recommendationTagColor(tag)} className={styles.badge}>
              {tag}
            </Tag>
          ))}
        </div>

        <div className={styles.cardActions}>
          <Tooltip title={row.saved ? '创建磁力更新运行记录' : '保存到电影列表'}>
            <Button
              size="small"
              autoInsertSpace={false}
              loading={busyAction === 'save'}
              disabled={
                disabled
                || (busyAction !== null && busyAction !== 'save')
              }
              onClick={() => onSave(row)}
            >
              {row.saved ? '更新' : '保存'}
            </Button>
          </Tooltip>
          <Tooltip title="保存并创建存储任务">
            <Button
              size="small"
              type="primary"
              autoInsertSpace={false}
              loading={busyAction === 'store'}
              disabled={disabled || (busyAction !== null && busyAction !== 'store')}
              onClick={() => onStore(row)}
            >
              {row.saved ? '存储' : '保存并存储'}
            </Button>
          </Tooltip>
        </div>
      </div>
    </article>
  )
}
