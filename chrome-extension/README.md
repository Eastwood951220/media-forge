
### UI components

The popup and configuration page enhance existing controls with React + Ant Design.
The page-action task selector uses Ant Design Select with name search (case insensitive),
clear selection and empty-result feedback. Component styles and dropdowns are mounted
inside the page-action Shadow DOM. The dropdown is outside the scrolling dialog to
avoid clipping. Closing the dialog unmounts the selector and removes its popup container.

`pnpm build` builds popup/background entries first, then bundles `content.js` as a
self-contained IIFE: manifest content scripts cannot import shared React chunks.

All displayed timestamps (configuration status, popup status and diagnostic entries)
use local device time in `YYYY-MM-DD HH:mm:ss` format. Missing or invalid times
show `-`. Stored timestamps and copied diagnostic JSON retain their ISO format.

Password/Token fields in the extension configuration use a visibility toggle.
Saved and edited values remain available when switching visibility.

## NAS Chrome 论坛连接诊断

在 Chrome Agent 弹窗点击「论坛连接诊断」。可打开个人积分页；手工完成站点入口、登录和验证后，返回诊断页刷新标签列表，选择论坛标签并点击检测。结果区仅返回登录确认、当天金钱 +1 记录和当前主题回复表单是否可用，不读取/上传 Cookie、用户名、表单 token 或积分流水详情。未确认或遇到验证即停止；表单可用不代表实际回帖成功，不能作为写入验收。现阶段不连接后端排程，不自动发表内容。现有 JavDB Agent 配置和协议保持不变。

飞牛 NAS 安装：将构建产物 `dist` 目录复制到 Chrome 容器持久化目录 `/config` 下的自建子目录（如 `/config/media-forge-agent`）；在 NAS Chrome 打开 `chrome://extensions`，打开开发者模式并加载已解压的该目录。若旧 Agent 已加载，先检查是否可在其原目录更新并重新加载。Web 远程桌面应仅在可信局域网使用，且设置强密码。实际浏览器访问/登录/积分/回帖验证与本地 DOM fixture 测试分开记录。
