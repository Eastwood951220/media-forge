# 本地 master 分支合并验证（2026-12-22）

## 合并

- 原 master：`230637f`。远程通过 `git ls-remote --heads origin` 确认只有 master（`e549d89`，属于当前 master 的祖先）。
- 三个本地开发分支均已包含在 `codex/sehuatang-daily-visit` 的历史中；将工作区尚未提交的排行榜、刷新计划代码和测试统一纳入 `f85e2e8`，恢复缺失的 Graphify 分析脚本 `c973c31`，然后在 master 执行 `git merge --ff-only codex/sehuatang-daily-visit`，无冲突。
- 验证 `git branch --no-merged master` 无输出。保留原分支引用，未删除分支、未 push、未更新 NAS 或数据库。
- Alembic 检查结果：单一 head `20261220_0004`；未执行迁移。

## 修复与验证

- 初次全量后端收集因现存 `test_graphify_hotspots.py` 引用缺失脚本失败。恢复历史版本脚本后对应测试 2 passed。
- 榜单新增 API 测试曾错误连接配置中的 Redis，修复为隔离队列替身，仍验证实际创建存储任务、数据库关联以及入队 ID。榜单、刷新配置、解析和调度聚焦测试 21 passed。
- JavDB 回调单测使用默认运行配置时可能连接应用 DB；增加文件内隔离 fixture，保留各测试对配置的覆盖。
- 合并后后端聚焦测试（榜单、定时刷新、Graphify、色花堂）133 passed、6 skipped。
- 完整 scraper 测试 98 passed。
- 推荐和色花堂前端聚焦测试 31 passed；前端生产构建通过（Vite chunk 大小提示）。
- 完整前端测试发现历史非聚焦页面失败：359 passed、29 failed、9 errors（7 个测试文件失败），涉及缺失 Router/QueryClient 测试上下文、存储配置 mock、主题动画断言、路由缓存等。未宣称全量绿灯，也未删除这些测试。
- 完整后端重跑因访问配置中的 PostgreSQL/Redis 超时被停止，以免依赖真实环境反复连接；未获得全量通过结果。
