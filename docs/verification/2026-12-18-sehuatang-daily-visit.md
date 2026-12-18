# 每日访问与默认回复池验证

## 范围与行为

- 原实现 GET 签到插件并尝试 POST 签到表单；新实现 GET `/forum.php` 和 `/home.php?mod=spacecp&ac=credit&showcredit=1`，不提交签到表单。
- 确认登录后，仅将北京时间当天同一积分表格行的「积分规则 / 金钱 +1」作为奖励证据；其他操作、积分类型、日期、负数、+10、非法时间、普通段落不计。
- 访问跨日记 unknown，登录失效/人工验证记 needs_attention，无记录记 unknown；不会仅因 HTTP 成功判定到账。记录只能证明站点当日规则奖励，不能证明由本次请求新产生。
- 访问每天执行；回帖保留稳定周休息计划。旧休息日取消且未提交的访问任务可恢复，pending 不重复随机，已完成/unknown 不重发。自动任务仍要求账号启用、未暂停、访问开关开启且窗口可用。
- 新建配置预填六条中性短句，原有回复（包括空列表）不被覆盖；手动「添加默认回复」去重追加，需保存后生效，不自动启用回帖。默认池为共享 JSON，Docker 构建阶段显式复制。
- API 与数据库保留 signin 名称，无新数据库迁移。旧历史原始说明不改写，动作筛选/标签显示访问。

## 实际命令与结果

| 命令/输入 | 退出状态 | 原始结果摘要 |
| --- | --- | --- |
| 原版 `python -m pytest backend/tests/test_sehuatang_http.py backend/tests/test_sehuatang_weekly.py -q` | 0 | 15 passed |
| 新测试首次 `python -m pytest backend/tests/test_sehuatang_visit.py backend/tests/test_sehuatang_http.py backend/tests/test_sehuatang_weekly.py -q` | 1 | 13 failed, 15 passed；尚无积分解析/default pool，旧逻辑仍签到及整日休息 |
| 最终 `python -m pytest backend/tests/test_sehuatang* -q` | 0 | 70 passed, 6 skipped；1 条 FastAPI/httpx 弃用警告 |
| 最终 `cd frontend && pnpm exec vitest run src/pages/sehuatang` | 0 | 4 files / 9 tests passed；部分已有 act 警告 |
| 最终 `cd frontend && pnpm build` | 0 | tsc 与 Vite build 成功；>500 kB chunk 警告 |
| 最终 `cd frontend && pnpm exec vitest run` | 1 | 7 files failed / 73 passed；29 tests failed / 326 passed；6 errors |
| 修改前 HEAD 的独立 `git archive` 副本复测同一组 7 文件（共享 node_modules） | 1 | 7 files failed；29 failed / 7 passed；3 errors；29 个具名失败测试与当前分支一致 |
| 检查构建 JS 包含默认池首句 | 0 | built pool present: True |
| `pnpm exec prettier --write ...` | 254 | prettier not found，未执行格式化；后续手工处理并重新 build |

本次 API 测试使用 SQLite/HTTP Mock；六项 PostgreSQL 条件集成测试跳过，不能作为真实 PostgreSQL 并发或恢复证明。积分页 HTML fixture 根据用户截图构造，未进行真实站点到账验收，未触发真实回帖。本次未修改服务器或部署镜像。

## 源码与恢复

修改前后 SHA256 见同目录 `2026-12-18-daily-visit-source-hashes.json`，original 指修改前 Git HEAD 内容；修改前工作区为空。差异保存在本分支 Git 提交中，可 `git show <commit>` 检查。

回退前先暂停论坛自动任务；以本次功能提交执行 `git revert <commit>`（如两个提交，先回退后一个），重新测试/构建原版本，再按现有部署备份流程发布。无数据库迁移，不需删除新增/既有表，也不需要改动现有凭据密钥。未执行回退或服务器恢复演练，不提供未经验证的自动恢复脚本。

## 全量测试边界

全量前端并非全绿。失败文件为 `tests/route-keepalive.ui.test.tsx`、`src/components/ThemeModeToggle/ThemeModeToggle.test.tsx`、`src/pages/content/movies/__tests__/movie-list-page-column-settings.test.tsx`、`tests/movie-list.ui.test.tsx`、`tests/crawler-run-detail.ui.test.tsx`、`tests/storage-config.ui.test.tsx`、`tests/run-detail-realtime.ui.test.tsx`。使用修改前 HEAD 的普通归档副本（非 Git worktree）在 `/tmp/media-forge-baseline.*` 单独复测这七个文件，原有 29 项具名失败一致。全量运行另报告 6 项 teardown/未捕获错误，基线七文件复测为 3 项，未声称两种运行范围的未捕获错误数相同。本次没有扩展修复无关页面。

本机详细原始日志：`/tmp/mf-backend-final.log`、`/tmp/mf-frontend-final.log`、`/tmp/mf-build-final.log`、`/tmp/mf-frontend-broad-final.log`、`/tmp/mf-frontend-baseline.log`；它们是临时文件，非持久交付。持久结论保存在本记录中。
