export const statusLabels: Record<string, string> = {
  pending: '待执行',
  running: '执行中',
  succeeded: '已核实成功',
  already_done: '今日已完成',
  skipped: '已跳过',
  failed: '失败',
  needs_attention: '需要人工处理',
  unknown: '结果不明，禁止重发',
  cancelled: '已取消',
}
export const showTime = (value?: string) =>
  value
    ? new Date(
        value.endsWith('Z') || /[+-]\d\d:\d\d$/.test(value) ? value : value + 'Z',
      ).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' })
    : '—'
