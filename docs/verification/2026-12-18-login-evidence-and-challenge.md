# 登录识别增强及服务器验证页排查

## 用户目标与本地改动

账号密码＋安全问题登录。检测优先 GET `/home.php?mod=spacecp&ac=credit&showcredit=1`，只有明确个人积分页上下文才使用主内容金钱/积分余额判断登录；0/负数/千位格式可识别。未知结构回退首页；任意页面 #um / #hd .um 的个人空间 UID、积分数字和用户组组合也可证明登录。保留原退出链接判断及人工验证优先级，已知 UID 不因页面未提供 UID 而清空。

积分记录表格、帖子正文、脚本或不带个人页面上下文的余额文字不能成为新增登录证据。每日 +1 核验仍独立依赖当天交易记录，没有因为余额存在就标记到账。

## 本地验证

- 新增 `backend/tests/test_sehuatang_login_evidence.py`。首次 focused pytest：退出 1 / 16 failed（缺少 credit_page 参数及新识别逻辑）。实现后：退出 0 / 16 passed。
- `python -m pytest backend/tests/test_sehuatang* -q`：退出 0 / 102 passed, 6 skipped，FastAPI/httpx 弃用警告。六项 PostgreSQL 条件集成测试仍跳过。
- 未改前端；未运行前端构建。fixture 根据用户截图构造，不是真实生产 DOM。
- 修改前后 SHA256 见同目录 `2026-12-18-login-evidence-source-hashes.json`；本次开始前工作区干净。

## 服务器只读排查：确认 Cloudflare 验证拦截

使用现有 SSH 认证，容器内只读数据库字段及加密凭据存在性，不输出密码/答案/Cookie。确认：账号模式 password，question_id=7，已保存密码及答案，没有已保存 session，session_status=needs_attention，paused=true。

未提交账号密码。匿名只读 GET 的实际结果：

| 路径 | 实际结果 |
| --- | --- |
| /index.php | HTTPStatusError / HTTP 403 |
| /home.php?mod=spacecp&ac=credit&showcredit=1 | HTTPStatusError / HTTP 403 |
| /index.php（二次检查响应） | server=cloudflare；cf-mitigated=challenge；title=Just a moment...；5137 bytes；没有 password 输入框 |
| /member.php?mod=logging&action=login | HTTP 403；server=cloudflare；cf-mitigated=challenge；title=Just a moment...；5270 bytes；没有 password 输入框 |

两页包含 challenge-platform / cloudflare / just a moment 特征。远程诊断命令退出 0；未输出账户名、密码、答案、Cookie、密钥或原始私有网页。

结论：服务器出口目前收到 Cloudflare challenge，尚未显示正常密码表单，不能认定密码或安全问题错误。截图中的通用“会话或站点访问失败”不是具体错误证据，以上响应才是拦截证据。账户没有有效持久化 session，不能跳过登录直接靠积分页证明成功。更换登录识别逻辑不解决此次 challenge；服务器没有部署本次本地识别增强。

## 边界与恢复

未修改服务器配置或数据库、未解暂停、未触发回帖、未自动提交验证码。现有浏览器登录没有人工接管入口；后续若选择交互式登录流程，须人工完成验证并实测会话能否在后端复用，不保证本机浏览器通过等于服务器通过。

本地增强无新数据库迁移；撤销可用本次提交的 git revert。未执行服务器回退，无恢复成功声明。
