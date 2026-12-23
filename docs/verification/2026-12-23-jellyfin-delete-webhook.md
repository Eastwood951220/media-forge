# Jellyfin 删除云存储联动

## NAS 部署后的配置步骤

1. 发布新镜像并迁移数据库至 `20261223_0001`（本次仅本地实现，不直接升级 NAS）。
2. Jellyfin 安装官方 [Webhook 插件](https://github.com/jellyfin/jellyfin-plugin-webhook/releases)，支持 Item Deleted 的版本（v16 起，选择与服务版本兼容的版本）。
3. Media Forge「刮削配置 → Jellyfin」配置好原有 API Key 和刮削目录、生成并保存独立 Webhook 密钥，打开删除联动。
4. Jellyfin 媒体目录与云端媒体根目录不一致时，在 Jellyfin 媒体根目录字段填写其内部的相应挂载目录。例如映射云端 `/cloud` 到 Jellyfin 的 `/media`，则填写 `/media`；项目用完整相对路径匹配，不能用目录名或番号猜测。
5. 点击「同步观看状态」，确认提示中的删除联动精确绑定数量符合预期。仅在启用状态下，同步时实际可读的 STRM 才建立删除绑定。
6. Jellyfin Webhook 添加 Generic Destination：
   - Webhook URL（必须是 Jellyfin 可访问地址）：`http://192.168.0.36:18642/api/jellyfin/webhook`
   - Notification Type：Item Deleted
   - Item Type：Movie
   - Send All Properties：开启（不必自定义模板）
   - 请求头 `Content-Type: application/json`
   - 请求头 `X-Jellyfin-Webhook-Secret: <Media Forge 中保存的密钥>`
   - 其他事件不要勾选。密钥不要写入 URL 或日志；尽可能使用受控内网或 HTTPS。
7. 安全验收使用可丢弃的独立测试影片，不使用真实库存。确保同级目录另有一部已记录且可读的 STRM（用于确认挂载正常），再同步并从 Jellyfin 删除测试影片。验证项目 API 日志、云端目录和对应影片状态均一致。
8. 停用方法：关闭并保存 Media Forge 删除联动，以及禁用 Jellyfin Webhook。这不会影响观看状态同步。已成功删除的云端数据不能通过关闭功能恢复。

## 接口与限制

- `POST /api/jellyfin/webhook`，使用独立请求头鉴权。识别官方 Send All Properties 中的 `NotificationType`、`ItemType`、`ServerId`、`ItemId`、`UtcTimestamp`，不使用 Webhook 中任何路径进行删除。
- 只有唯一、精确的已有 ItemId/STRM 绑定且云端已记录目录与绑定的云端映射目录完全一致，才可能删；保留其他版本的云端位置、电影记录和磁力链接。
- 还需确认配置未变化、当前 Jellyfin 服务正确且 Item 已不存在、STRM 实际消失、NAS 同级其他已记录 STRM 可读、云端父目录可访问、目标不是根目录/共享目录、没有活跃存储任务。
- 每 60 秒最多一次云端删除尝试（数据库持久化），重复及不满足条件的事件返回 HTTP 200 + status=skipped 和 reason，不进行自动重试；云端调用失败返回 HTTP 502，影片状态不标记已删除。成功/跳过/失败记入后端应用日志。
- 插件 ItemDeleted 不能证明是用户主动删除；可能由扫描、重命名或文件系统变化触发。以上保护不是绝对保证；默认关闭。挂载异常、同级只有一部影片、同步早于 Webhook 清理绑定、批量删除等情况可能保守跳过，需在 Media Forge 手动处理剩余云端文件。真实 Jellyfin 插件版本、回调和实际云端删除未联调。
- 数据库新版新增两个可空列及索引；回退代码时可使用原镜像/数据库备份，删除功能应先关闭。Alembic downgrade 只移除绑定列和索引，不恢复已经删除的文件。

## 本地验证记录

- 原版红测：`python -m pytest backend/tests/test_jellyfin_delete_webhook.py -q --maxfail=1`，失败于不存在的精确绑定字段；另验证媒体挂载根映射和本地文件缺失红测。
- 最终聚焦后端：`python -m pytest backend/tests/test_jellyfin_delete_webhook.py backend/tests/test_jellyfin_sync.py backend/tests/test_jellyfin_client.py backend/tests/test_jellyfin_config_api.py backend/tests/test_jellyfin_schedule.py backend/tests/test_scraping_config_service.py backend/tests/test_movie_delete_service.py backend/tests/test_movie_nas_delete.py backend/tests/test_config_secret_reveal.py -q --maxfail=2`：84 passed，5 条框架弃用警告，exit 0。Webhook 使用 SQLite、临时 NAS 文件目录、假 CloudDrive 与 Jellyfin 服务，未删除实际云端数据。
- 最终前端：`cd frontend && pnpm exec vitest run src/pages/scraping/config/__tests__/ScrapingConfigPage.test.tsx`：11 passed，exit 0；`pnpm build` exit 0（Vite 提示既有大 chunk）。
- 中间前端红测误执行了全套 Vitest，共 358 passed/31 failed、7 errors 含尚未实现的新增测试以及其他页面的失败；非最终版本，未将其声明为通过。
- Alembic：`cd backend && PYTHONPATH=.. python -m alembic heads` 输出 `20261223_0001 (head)`；`PYTHONPATH=.. python -m alembic upgrade 20261220_0004:20261223_0001 --sql` 生成 PostgreSQL 的两列及索引 DDL（exit 0），仅离线 SQL 校验，未执行数据库迁移。
- `git diff --check` 无空白错误。未部署、未发送真实 Jellyfin Webhook，真实删除待独立测试影片验证。
