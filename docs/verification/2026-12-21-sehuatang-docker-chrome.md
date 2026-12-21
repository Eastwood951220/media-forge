# 色花堂 Docker Chrome CDP 验证

## 代码与边界

- 登录检测、每日访问、板块读取、回帖及只读结果核实的生产入口使用 `DockerChromeSite`；复用同一个远端持久浏览器上下文，不启动本地浏览器、不将 Chrome 的 Cookie 导出到服务端 HTTP 客户端。
- 仅支持原站点白名单，浏览器手动登录、验证；无 CDP 配置或账号绑定不符时停止。存量账号需要在页面切换登录方式为 Docker Chrome。回帖仍受独立写入验收开关、锁、窗口和原有结果核实约束。
- 没有数据库迁移。没有执行真实登录、每日奖励核实或回帖，也没有打开写入开关。
- 工作目录原本存在其他日推荐相关修改；本次仅提交色花堂和 CDP 配置相关文件。未构建/部署新的 Media Forge 镜像，也未修改数据库账号模式。

## NAS 实际变更

- Chrome 服务：`/vol1/1000/docker/chrome`，原有 `https://192.168.0.36:13001/` Web 界面、代理、认证及原 profile 保留。
- 原 profile `config/.config/google-chrome` 停止 Chrome 后复制到 `config/.config/google-chrome-cdp`，使用新目录作为非默认持久 profile。是否仍具有已登录站点会话未检查。
- 原 Chrome Compose 备份：`backups/cdp-20261221-205033/docker-compose.yml`（SHA256 `5618092d85aa52e6175ba31dee795094190e4b648e62360043161817e2b2b381`）；中间配置另有 `docker-compose-with-loopback-cdp.yml`。
- Chrome 自身 CDP 在 `127.0.0.1:9222`，实际测试该地址 HTTP 200，容器 IP 直连 9222 不通。增加 `chrome-cdp-relay` 服务，共享 Chrome 网络命名空间，只绑定专用内部 Docker 网络上的固定 IP `192.168.48.2:9223`。未发布至 NAS 端口。
- 创建内部外部网络 `media-forge-chrome-cdp`；实际只连接两个容器：Chrome、Media Forge。当前 Media Forge 容器在线加入网络，未重启。
- 在 Media Forge 的实际 Compose 中增加内部网络、CDP 地址、现有账号 UUID 绑定及 NO_PROXY 例外，`docker compose config -q` 通过。原配置备份：`/vol1/1000/docker/media-forge/backups/chrome-cdp-20261221-205211/docker-compose.yml`（原 SHA256 `305ff2ac9ae87dc1b99594026bfa3ba597f5832f50415a452e15ff0d158c002c`；修改后 `fb1ecfb76ef14aa181e0ba14631127a000a58c2cfa91235fb64880f9ad96ee60`）。应用环境将在下次正常更新/重建容器时生效。
- 真实验证：在现有 Media Forge 容器内以 CDP 地址加入 NO_PROXY，`GET /json/version` → HTTP 200，Chrome 159.0.8154.112；Playwright `connect_over_cdp(..., timeout=10000)` → `connected: True contexts: 1 tabs: 1`。断开连接不关闭 Chrome。没有访问真实论坛。
- 从 Mac 测试 NAS 的 9222、9223 均 connection refused；Web UI 13001 可连接，未认证 HTTP 401；应用 18642 可连接，`/api/init/config` HTTP 200，容器保持 healthy。
- Chrome 后续可由用户在 Web UI 登录、完成验证；新应用镜像部署后，在账号配置页切换登录方式并检测登录。

## 本地测试

- 增加的 CDP 测试最初失败（模块不存在，退出 2）。实现后 4 个测试通过；再加入浏览器模式 API 测试后 5 个通过（退出 0）。
- `python -m pytest backend/tests/test_sehuatang*.py -q`：106 passed、6 skipped，退出 0（加入最后一个 API 测试之前）。
- `pnpm --dir frontend exec vitest run src/pages/sehuatang/config/__tests__/configValidation.test.ts`：3 passed，退出 0。
- `pnpm --dir frontend build`：退出 0，Vite chunk 大小警告。全量前端测试：355 passed、30 failed、7 errors（79 文件通过、8 文件失败），涉及主题、路由、爬虫等；不认定全量通过。

## 回退

不恢复数据库（无数据库变更）。如确需撤销本次远端配置，先确认备份之后没有其他 Compose 修改，保留新 profile 不删除：
1. 在 Chrome 目录运行 `docker compose stop chrome-cdp-relay chrome`，移除 relay 容器；将上述原 Chrome Compose 备份恢复到该目录的 `docker-compose.yml`，运行 `docker compose up -d --remove-orphans`，确认原 Web UI 可连接。
2. 在 Media Forge 目录恢复本次原 Compose 备份。如果修改后的应用尚未部署，无须重启 Media Forge；若已部署，按正常版本回退流程处理。
3. 执行 `docker network disconnect media-forge-chrome-cdp media-forge` 后，确认只剩空网络再移除该网络。原 profile、CDP profile 和备份均保留，勿删除后续产生的会话信息。
