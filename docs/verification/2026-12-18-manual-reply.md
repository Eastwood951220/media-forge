# 手动回帖按钮验证

## 本次改动

- 按钮名称「回帖」，位于状态卡“访问”旁。需有效登录、账号/回帖启用、未暂停、密钥可用、已保存板块与回复池；二次确认后请求接口。
- `POST /api/sehuatang/accounts/{id}/reply` 先校验用户归属与服务端写入验收开关，使用原账号 lease 串行排队，不在 HTTP 请求中直接发帖。
- 手动允许休息日回帖；复用当天已有 pending 任务，或剩余额度内新建任务。manual pending / running 请求重复调用返回同一任务，unknown 先核实。保留每日次数、回帖窗口、300 秒间隔。
- `manual_requested` 明确持久化来源，默认 false。周计划不取消有效的手动请求，自动回帖仍休息；配置版本变化或关闭/暂停取消未执行手动回帖。已有 worker 再检测登录/窗口、随机选择板块首页帖子与回复池，沿用提交意图及不明结果不重发规则。
- `20261218_0001` 为新 Alembic head，先迁移再启动新后端；不修改服务器开关或凭据，不触发真实回帖。

## 实际测试结果

| 命令 / 输入 | 退出状态 | 结果 |
| --- | --- | --- |
| 初次 `python -m pytest backend/tests/test_sehuatang_manual_reply.py -q` | 1 | 10 failed；不存在新路由 |
| 初次 `pnpm exec vitest run src/pages/sehuatang/config/__tests__/ManualReply.test.tsx` | 1 | 2 failed；尚无新按钮 |
| 过期待执行手动任务回归（增加判断前） | 1 | 1 failed；已修复有效期判断，避免复用过期请求 |
| 最终 `python -m pytest backend/tests/test_sehuatang* -q` | 0 | 86 passed, 6 skipped；FastAPI/httpx 弃用警告 |
| 最终 `cd frontend && pnpm exec vitest run src/pages/sehuatang` | 0 | 5 files / 11 tests passed；部分已有 act/getComputedStyle 警告 |
| `cd frontend && pnpm build` | 0 | TypeScript 与 Vite 构建成功，>500 kB chunk 警告 |
| `cd backend && PYTHONPATH=.. python -m alembic heads` | 0 | 20261218_0001 (head) |
| `git diff --check` | 0 | 无空白问题 |

中间测试发现 Ant Design 中文按钮空格影响可访问名称，已用 aria-label 固定「回帖」；TypeScript 检查发现测试使用无效的 `exact` role 查询参数，已删除。Boolean SQL 默认表达式修改时的额外参数错误已修复，随后重新运行全模块测试通过。

覆盖：所有者/未登录权限、缺少登录/启用/板块/回复池、写入开关、重复请求、日次数上限、窗口结束、与其他待执行动作/上次操作的间隔、休息日规划后保持 pending、复用自动任务、配置重整保持请求、worker 只提交一次（Mock 返回 unknown）、过期任务不复用。

迁移测试在独立 SQLite 内存表执行 upgrade/downgrade/upgrade，验证已有成功记录及默认 false。六项隔离 PostgreSQL 条件集成测试跳过，不能将 SQLite 结果视为真实 PostgreSQL 验收。本次未重新执行前端全量测试；此前全量的无关页面基线失败参见每日访问验证记录。

## 产物与恢复

源码前后 SHA256 见 `2026-12-18-manual-reply-source-hashes.json`，原版指本次开始时的 Git HEAD，原工作区干净。差异保存在本次功能提交中。详细临时日志在 `/tmp/mf-manual-backend-final.log`、`/tmp/mf-manual-ui-final.log`、`/tmp/mf-manual-build.log`，不可当作永久备份。

仅本地修改与提交；服务器尚无该按钮，需重新构建/上传镜像后按备份流程更新。未进行真实发帖、登录修复或服务器迁移。

本地撤销可针对本次提交执行 git revert；若已部署迁移，须先暂停任务并确认数据库/迁移兼容及备份，再决定是否 downgrade。downgrade 会删除 manual_requested 标记；SQLite 往返测试不代表已执行生产恢复。禁止只回退代码并声称数据库已恢复。
