# 色花堂登录成功但仍暂停；登录说明 Tooltip

## 远端排查（只读）

- NAS 当前 Media Forge 容器 healthy，镜像中有 Docker Chrome 适配器，scheduler 使用 DockerChromeSite，CDP 地址和账号绑定存在。
- 在当前 Media Forge 容器内通过实际 CDP 地址连接 Chrome，读取已经打开的站点标签页（未导航、未发送回帖）：`current forum tab login state: authenticated has account identity: True`，`CDP connected: True`。
- 数据库账号为 browser 模式、已启用访问和回帖、session_status=authenticated，但 paused=true，原因仍是「会话或站点访问失败，请检测登录状态」。现有操作历史显示 2026-12-18 的访问曾失败重试三次；无今日操作记录。登录成功不等于解除先前的暂停。
- 当前运行环境没有设置 `SEHUATANG_WRITES_VERIFIED`。因此回帖写入不应启用；旧版执行器可能在未验收回帖后将整个账号再次暂停。
- 本次未修改 NAS 数据库、未解除暂停、未开启写入验收，未访问或回帖。新代码尚未部署。

## 本地变更

- 登录检测成功后明确提示需点击「恢复自动任务」；原系统错误不再冒充当前登录失败。显式用户暂停保持原意，不自动恢复。
- 未验收的回帖任务会在浏览器连接及提交意图之前标记跳过，不影响访问，也不消耗提交次数；写入验收状态通过 API 返回，界面明确禁用回帖。
- 状态卡区分登录确认、任务暂停、回帖验收；检测成功才允许恢复任务。历史任务证据仍保留。
- 配置表单两个 Docker Chrome 登录说明合并到「登录方式」表单标签 Tooltip，不再使用占据布局的 Alert。

## 验证

- 回归测试初次运行：11 项中 3 失败（原行为未给出恢复提示，未验收回复未跳过）；修复后 11 passed。
- Tooltip 测试先失败（原 Alert 仍在页面）；改用 Form.Item tooltip 后通过真实 hover 测试。
- `python -m pytest backend/tests/test_sehuatang*.py -q`：110 passed、6 skipped，退出 0。
- `pnpm --dir frontend exec vitest run src/pages/sehuatang/config/__tests__`：12 passed，退出 0。
- `pnpm --dir frontend build`：退出 0（有原 chunk 大小告警）。
