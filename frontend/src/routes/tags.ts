export type RouteTagMeta = {
  title: string
  affix?: boolean
  activeMenu?: string
  singletonKey?: string
}

const ROUTE_TAGS: Array<{ pattern: RegExp; meta: RouteTagMeta }> = [
  { pattern: /^\/sehuatang\/topics$/, meta: { title: '板块浏览', activeMenu: '/sehuatang/topics' } },
  { pattern: /^\/sehuatang\/jobs$/, meta: { title: '采集任务', activeMenu: '/sehuatang/jobs' } },
  { pattern: /^\/sehuatang\/subscriptions$/, meta: { title: '订阅管理', activeMenu: '/sehuatang/subscriptions' } },
  {
    pattern: /^\/sehuatang\/history$/,
    meta: { title: '色花堂操作历史', activeMenu: '/sehuatang/history' },
  },
  {
    pattern: /^\/sehuatang\/config$/,
    meta: { title: '色花堂配置', activeMenu: '/sehuatang/config' },
  },
  { pattern: /^\/$/, meta: { title: '仪表盘', affix: true } },
  { pattern: /^\/crawler\/tasks$/, meta: { title: '任务列表' } },
  { pattern: /^\/crawler\/config$/, meta: { title: '爬虫配置' } },
  {
    pattern: /^\/crawler\/tasks\/new$/,
    meta: { title: '新建任务', activeMenu: '/crawler/tasks' },
  },
  {
    pattern: /^\/crawler\/tasks\/[^/]+\/edit$/,
    meta: {
      title: '编辑任务',
      activeMenu: '/crawler/tasks',
      singletonKey: '/crawler/tasks/:id/edit',
    },
  },
  {
    pattern: /^\/crawler\/runs$/,
    meta: { title: '运行记录', activeMenu: '/crawler/runs' },
  },
  {
    pattern: /^\/crawler\/runs\/[^/]+$/,
    meta: {
      title: '运行详情',
      activeMenu: '/crawler/runs',
      singletonKey: '/crawler/runs/:id',
    },
  },
  {
    pattern: /^\/crawler\/schedules$/,
    meta: { title: '定时任务', activeMenu: '/crawler/schedules' },
  },
  {
    pattern: /^\/content\/movies$/,
    meta: { title: '影片列表', singletonKey: '/content/movies' },
  },
  {
    pattern: /^\/content\/daily-recommendations$/,
    meta: { title: '每日推荐', singletonKey: '/content/daily-recommendations' },
  },
  {
    pattern: /^\/content\/actresses$/,
    meta: { title: '女优列表', singletonKey: '/content/actresses' },
  },
  {
    pattern: /^\/content\/actresses\/[^/]+$/,
    meta: {
      title: '女优详情',
      activeMenu: '/content/actresses',
      singletonKey: '/content/actresses/:id',
    },
  },
  { pattern: /^\/backup$/, meta: { title: '数据备份' } },
  { pattern: /^\/storage\/config(?:\/media)?$/, meta: { title: '存储配置' } },
  { pattern: /^\/storage\/tasks$/, meta: { title: '存储任务' } },
  {
    pattern: /^\/storage\/tasks\/[^/]+$/,
    meta: {
      title: '存储任务详情',
      activeMenu: '/storage/tasks',
      singletonKey: '/storage/tasks/:id',
    },
  },
  {
    pattern: /^\/storage\/tasks\/subtasks\/[^/]+$/,
    meta: {
      title: '子任务详情',
      activeMenu: '/storage/tasks',
      singletonKey: '/storage/tasks/subtasks/:id',
    },
  },
]

export function getRouteTagMeta(pathname: string): RouteTagMeta {
  return (
    ROUTE_TAGS.find((item) => item.pattern.test(pathname))?.meta ?? {
      title: pathname,
    }
  )
}

export function getFullPath(pathname: string, searchStr: string): string {
  return `${pathname}${searchStr || ''}`
}

export function getRouteViewKey(pathname: string, searchStr: string): string {
  return getRouteTagMeta(pathname).singletonKey ?? getFullPath(pathname, searchStr)
}
