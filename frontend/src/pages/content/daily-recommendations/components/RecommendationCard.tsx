import { StarFilled } from '@ant-design/icons'
import { Button, Checkbox, Space, Tag, Tooltip } from 'antd'
import type {
  DailyRecommendation,
  DailyRecommendationLabel,
} from '@/api/content/dailyRecommendations/types'
import { BlurredImage } from '@/components/BlurredImage'
import {
  KIND_LABELS,
  isMagnetUpdateRecommendation,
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
  const updateMagnets = isMagnetUpdateRecommendation(row)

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
          <Tooltip title={updateMagnets ? '从 JavDB 详情更新磁链' : '保存到电影列表'}>
            <Button
              size="small"
              autoInsertSpace={false}
              loading={busyAction === 'save'}
              disabled={
                disabled
                || (row.saved && !updateMagnets)
                || (busyAction !== null && busyAction !== 'save')
              }
              onClick={() => onSave(row)}
            >
              {updateMagnets ? '更新磁链' : row.saved ? '已保存' : '保存'}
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
              保存并存储
            </Button>
          </Tooltip>
        </div>
      </div>
    </article>
  )
}
