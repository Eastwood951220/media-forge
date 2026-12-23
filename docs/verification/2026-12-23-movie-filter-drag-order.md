# 电影列表筛选条件拖拽排序

## 改动
- 配置抽屉以 dnd-kit 拖拽手柄代替上移、下移按钮，支持鼠标/触摸及键盘拖拽。排序字段仍固定末尾，保存沿用原有筛选配置接口，保留显隐与默认值。
- 电影列表和配置抽屉共用同一份筛选字段顺序。默认的存储状态、刮削状态、Jellyfin 观看状态连续排列；已有自定义 order 保持优先。
- 修改未配置字段的默认值/显隐时不再将其自动移至列表开头。

## 验证
- 原版聚焦测试（先添加新断言）：3 failures/3 passed，证实旧箭头及默认顺序不满足需求。
- `cd frontend && pnpm exec vitest run src/pages/content/movies`：64 passed，1 failed。新增筛选配置测试 7 项全部通过，含模拟 DOM 几何下的实际 dnd-kit 指针跨行拖拽、键盘拖拽、保存及默认状态排列。
- 唯一失败为 `movie-list-page-column-settings.test.tsx` 缺少 TanStack Router 上下文（`useRouterState` 读取 null 的 isServer）。将修改前 HEAD `faf6476` 的前端源码归档至临时目录、复用现有 node_modules 单独执行该测试，得到相同失败；未改动该无关测试。
- `cd frontend && pnpm build`：成功；Vite 提示存在大 chunk。
- 未部署，未修改服务器上的已保存查询配置。代码回退可 revert 本功能提交，已保存配置沿用原数据格式。
