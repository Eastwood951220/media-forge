# 色花堂模块：自动签到与随机回帖设计

日期：2026-12-02
状态：用户已确认详细设计，并补充独立「色花堂」模块、当前能力放在「配置」中的要求。本文不是实现完成记录。

## 1. 目标与已确认范围

在 Media Forge 内增加 98堂/色花堂账号的自动签到与随机回帖，不依赖第三方托管签到服务器。

用户已明确：
- 支持用户名、密码、安全问题与答案，或者像 JavDB 一样导入 Cookie。
- 每天在随机时间签到。
- 回帖在当天随机时间执行，允许回复多个帖子，回复语句随机。
- 从指定的几个板块随机挑选帖子，基本只取各板块第一页。
- 采用“HTTP 为主，浏览器按需辅助”的集成方案。
- 新增独立「色花堂」模块；账号、签到及回帖选项放在该模块的「配置」中，后续功能在同一模块扩展，本次不预先添加。

以下未由用户逐项指定，属于本设计提出的默认值，可在确认设计时修改：
- 每个账号独立配置，登录方式二选一；允许同一用户维护多个账号，不提供批量注册或账号导入。
- 默认时区 Asia/Shanghai；签到窗口、回帖窗口默认均为 00:00–24:00，可分别缩小。
- 默认每天签到一次；自动回帖默认关闭，开启后默认每天回复 1 个不同帖子，可设置 1–5 条。
- 同账号任何两个自动操作至少相隔 5 分钟；随机计划无法满足间隔时减少回帖数量并显示原因。
- 签到与回帖独立启停，不预设必须签到成功才能回帖；若站点实际要求先回帖再签到，识别为具体前置条件，不凭空记成功。

非目标：通用多站点插件平台、自动升级用户组、内容采集入库、自动生成回复、自动绕过验证码、自动切换代理规避限制、邀请码或账号交易。现有 JavDB 行为保持不变。

## 2. 依据与现有代码

### 外部参考（仅作协议与流程参考，不证明现行站点可用）

- `xjasonlyu/98tang-daysign`，已检查提交 `1fb4b8b`：Cookie 会话、formhash、HTTP 回帖、签到响应分类可参考。回帖未充分校验业务结果；源码导入 `captcha` 模块但仓库未附该模块、requirements 未说明其来源，不能直接作为可运行依赖。
  - https://github.com/xjasonlyu/98tang-daysign
- `zcmrp/98tang-autosign`，已检查提交 `f2944e8`：浏览器账号密码、安全问题登录、登录错误及签到状态检测可参考。随机回复语句可参考；提交按钮点击成功不应等同回帖成功。
  - https://github.com/zcmrp/98tang-autosign
- 本地 `/Users/eastwood-mac/Downloads/98tang-master/` 是旧 Vue 前端，只有表单与远端托管接口调用，没有签到后端。不能复用其明文 HTTP 凭据提交或 localStorage 存密码方式。
- Downloads 中两个 ZIP SHA256 相同：`8fe187624b33ff52adb9619b5a4eba8a1d1078bf3b4d28108ff0d37e6e8592b4`；其 38 个文件与指定目录对应内容一致；`98tang-master 2` 除 `.DS_Store` 外一致。实际未发现三个不同本地实现。
- 两个远端项目声明 MIT；如复制代码，保留实际版权与许可。旧本地项目前端未确认适用许可证，不直接复制源码。

### Media Forge 接入基础

- `backend/app/modules/crawler/config/router.py` 与 `schemas.py`：已有 Cookie JSON 配置和检测 API。
- `shared/settings_cookies.py`、`shared/settings_store.py`：Cookie 存在数据库业务配置；`is_secret` 是分类标记，不是加密。
- `frontend/src/pages/crawler/config/components/CookieConfigDrawer.tsx`：可参考导入、测试交互，不扩大既有 JavDB Cookie 接口职责。
- `backend/app/modules/crawler/schedules/scheduler.py`：APScheduler 已提供后台调度，现有逻辑面向固定时刻爬虫任务。
- `backend/app/main.py`：已有调度器启动、关闭挂载点。
- 根 `Dockerfile` 已安装 Playwright Chromium，可复用浏览器运行依赖；不另外引入 Selenium/chromedriver。

以上为本轮源码观察。未使用真实账号，也未对真实论坛进行登录、签到或发布测试。

## 3. 方案选择

| 方案 | 优点 | 代价与不足 |
| --- | --- | --- |
| 纯 HTTP | 轻量、便于测试 | 当前账号登录、验证流程尚未实测，不能保证全部覆盖 |
| 纯浏览器 | 能参考现有表单交互 | 开销更大；页面结构变化仍会失效 |
| HTTP 为主、浏览器辅助（用户选定） | 常规请求轻量，必要时有浏览器登录路径，复用已有 Chromium | 需统一会话及结果模型，明确何时允许切换 |

浏览器辅助仅用于正常登录和必要的动态页面交互。检测到验证码、人工验证、锁定、限流或访问拒绝时暂停，不启动替代通道绕过限制。HTTP 到浏览器的切换仅允许在确认尚未发出写请求时发生；写请求结果不确定时先核实，不能跨通道再次提交。

## 4. 模块边界与页面

建议增加独立 `backend/app/modules/sehuatang/`，内部按 accounts、automation、scheduler、adapters 分职责；ORM 模型放 `backend/app/models/`，迁移放 `backend/alembic/`。

论坛适配代码只实现本站，提供登录/检测会话、签到状态/提交、读取板块首页、检查帖子/提交回复/核实结果等方法。不把签到或回帖塞入 CrawlRun 和电影入库流程。

新增 `frontend/src/pages/sehuatang/`，沿用现有路由、API、TanStack Query、CSS modules 约定。侧边栏新增独立「色花堂」分组，首版仅有「配置」子菜单 `/sehuatang/config`；`/sehuatang` 重定向至配置。配置页负责账号、签到及回帖规则，运行记录以账号记录抽屉查看，不增加独立日志菜单或仪表盘。目录采用 `frontend/src/pages/sehuatang/config/`，为以后实际新增功能保留模块边界，但本次不创建占位页面或通用插件系统。更新路由标签及 frontend/README.md。

页面包含：
- 账号列表：名称、登录方式、启用状态、会话状态、下次签到/回帖时间、最近结果。
- 账号编辑：站点、登录凭据或 Cookie JSON、安全问题与答案、签到窗口、回帖窗口、板块列表、每日条数、回复语句池。
- 操作：检测登录状态、手动签到、暂停/恢复、查看记录。回帖仅按启用后的每日计划执行，首版不额外提供绕过配额的“立即回帖”。
- 记录：计划时间、实际时间、动作、板块/帖子、实际发送语句、确认结果、错误原因。敏感凭据不进入记录。

## 5. 登录与凭据

### 账号密码模式

保存 username、password、question_id、answer；问题 ID 0 表示无安全问题，1–7 采用站点对应选项，必须验证实际表单值。答案按原文保存，不做破坏性 trim。配置问题时必须提供答案；不配置问题时不提交答案。

优先检测已保存会话，失效后尝试一次正常登录；先验证 HTTP 登录是否适用，不适用时使用隔离的 Playwright context 完成正常表单登录。确认登录成功后保存 Cookie，再供后续 HTTP 操作复用。需要的 UA 随会话一致保存；不能假设浏览器 Cookie 可以无条件跨出口或跨客户端复用。

### Cookie 模式

仅接受结构化 Cookie JSON 数组，支持标准浏览器导出字段；保留 domain、path、secure、httpOnly、sameSite、expirationDate 等语义。拒绝执行导入的 fetch/cURL/Python/JavaScript。先校验域名和过期时间，再检测站点登录态。Cookie 过期时等待用户更新，不暗中使用其他账号凭据。

### 安全边界

- account 绑定 owner_id，所有 API、计划、日志按 owner 校验；禁止跨用户读取凭据或触发任务。
- 密码、答案和 Cookie 使用专用密钥进行认证加密（建议 Fernet），密钥从 `FORUM_CREDENTIAL_KEY` 环境变量读取，不复用 JWT secret、不入数据库/仓库、不提供自动降级明文。
- 未配置密钥时只有论坛模块不可启用，不能阻止现有应用正常运行；密钥丢失后要求重新配置账号，密钥需由部署者独立备份。
- 普通读取只返回 has_password、has_answer、has_cookies 等状态，不回显秘密；更新时未提供字段表示保留，清空采用明确操作。
- 不在 localStorage、URL、异常、截图、HTML 调试文件和 SSE 中保存凭据；失败截图默认不保存。
- 站点只能选受支持的 HTTPS 公开域名；站点维护的允许域名清单与站点标识匹配，重定向逐跳检查。禁止用户任意自定义内网/localhost/其他站点 URL，避免凭据泄露和 SSRF。板块输入归一为 fid，帖子归一为 tid，不接受跳往未知域名的链接。
- Cookie 配置与 JavDB 完全隔离，不修改现有全局 Cookie 格式。

## 6. 数据模型

### SehuatangAccount

id、owner_id、name、site_key、base_url、auth_mode、username、question_id、encrypted_credentials、encrypted_session、session_ua、session_status、enabled、signin_enabled、reply_enabled、timezone、signin_window_start/end、reply_window_start/end、reply_count、board_ids、reply_messages、config_version、created_at、updated_at。

账号登录秘密与运行会话分开更新。board_ids 去重；回复池去除空项，保留文本内容。允许关闭回帖时不填板块与语句池，启用时严格校验。账号配置可编辑；计划中已完成的事实不因修改而改变。

### SehuatangDailyPlan

id、account_id、local_date、timezone_snapshot、config_version、planned_reply_count、planning_note、created_at；唯一键 `(account_id, local_date)`。当天存在计划后禁止因重启重新抽取整天时间。

### SehuatangAction

id、plan_id、account_id、kind（signin/reply）、slot_index、scheduled_at、expires_at、status、attempt_count、next_attempt_at、lease_owner、lease_expires_at、board_id、tid、message_snapshot、submitted_at、confirmed_at、remote_post_id/url、error_code、safe_message、created_at、updated_at。

- 唯一 `(plan_id, kind, slot_index)`；签到 slot_index 固定为 0。
- 回复目标选定后保存在动作中，同账号同日同 tid 唯一；并发选中冲突时重新选择未使用候选。
- 时间戳以 UTC 存储，local_date 用配置时区计算；首版时区固定 Asia/Shanghai，字段保留快照便于解释历史，不先建设任意时区界面。
- 执行状态至少包含 pending、running、succeeded、already_done、skipped、failed、needs_attention、unknown、cancelled。
- 不承诺远端写入严格 exactly-once；对外部提交不确定的情况优先避免重复发布。

## 7. 每日随机计划

1. 后台周期检查，在本地日期开始及应用启动/账号启用时，为没有当天计划的启用账号创建计划，数据库唯一键防止重复。
2. 分别在签到、回帖窗口抽取时刻；回帖数量为每日配置总数，不是每个板块各回复该数量。
3. 全天以半开区间 `[00:00, 次日00:00)` 表示，界面 24:00 仅可作为结束；首版窗口不跨日，开始必须早于结束。
4. 若当天中途启用，在窗口剩余部分抽取；窗口已结束则今天跳过相应动作，明天正常计划。
5. 先放置签到，再为回帖在合法剩余时段抽样，排除最小间隔；使用有界算法，不无限重试。容纳不下时保留签到、减少回复条数，写明原因。
6. 具体时刻立即入库，不用长时间 sleep、不依赖 cron jitter 代替整天随机。
7. 待执行动作若因宕机错过，但仍在当天对应窗口内，按账号限速依次恢复；窗口结束或跨日则标记 skipped，不把昨天的回帖堆到今天。
8. 禁用立即取消未执行动作。编辑配置时保留已提交/完成/结果不明动作；取消未执行动作，按剩余窗口重新安排尚未完成的配额。每天计划数不增加，若用户调低数量，仅取消多余未执行项；调高数量只补差额。时区首版不允许修改。
9. 手动签到与自动签到共用当天同一动作和账号锁，成功后当天不再签到。自动总开关关闭时不执行手动签到；暂停回帖不影响签到开关。

调度器复用 APScheduler 的基础依赖和生命周期模式，但以数据库到期动作为事实源，周期认领，不为每个账号创建长期驻留浏览器或睡眠线程。

## 8. 首页候选与随机回帖

- 各配置板块仅请求 `page=1`，解析普通主题列表，排除置顶、公告、非主题链接、关闭或无权限主题；不跟随下一页。
- 由于首页会变化，在每条回复到期时读取当前首页候选，而不是午夜固定帖子列表。该动作第一次选定 tid 与语句后立即持久化，恢复时不重新随机覆盖。
- 合并所有成功读取板块的候选，按 tid 去重，从尚未被当天该账号占用的候选中均匀随机选一个；这是对帖子均匀抽样，不承诺每个板块都有回复。
- 某个板块读取失败不影响其他板块；全部暂时失败可有限重试。首页没有足够合格帖子时少回复，不翻页、不反复回复同一帖子。
- 语句从用户配置池中随机选择；同日尽可能不重复语句，语句数量不足时允许复用。无内置成人话术，不生成新内容。
- 提交前再次读取主题，核对 fid/tid、权限、关闭状态和 formhash，并在可观察到时排除账号已回复的主题。无法证明历史从未回复过时，不声称具备全历史去重；本系统当日记录必须去重。
- 主题失效但尚未提交时，允许在本次首页候选中有限次替换（最多 3 个）；无可用候选则 skipped。更新目标时保留不含凭据的替换原因。
- 已向远端提交或提交结果不明后，不换目标再发布。

## 9. 执行、核实与失败处理

- 到期动作通过数据库事务认领，按账号加跨进程锁；锁覆盖配置修改、手动签到和自动执行。续租与 lease 过期恢复要能区分“未提交”与“可能已提交”。
- 账号同一时间只执行一个动作，浏览器辅助在锁内按需创建并关闭，context 不共享用户会话。
- 执行顺序：检查账号/窗口/取消状态 → 验证会话 → 读当前状态/候选 → 保存目标及意图 → 提交 → 核实。
- 签到读取服务器明确“今日已签到”状态可记 already_done；提交后重新读取签到状态才能记 succeeded。HTTP 200、按钮点击、接口无异常均不等于成功。
- 回帖优先从响应获取新 pid/定位链接，再读取帖子确认作者及内容；只看到相同文本不够确认是本次发布。如果不能可靠归因则 unknown，不计成功、不自动重发。
- 在写请求发出前持久化 submitted_at/提交意图：若进程在记录意图后崩溃，即使可能尚未发送，也转入核实流程，不直接重放。
- 纯读取的瞬时网络错误最多 3 次尝试（首次加 2 次退避），且不超过窗口；只对确认未提交的动作重试。用 next_attempt_at 调度，不占住线程长时间等待。
- 超时、断连、服务端 5xx 如发生在写请求阶段，一律视为可能提交，进入核实而非盲重试。
- 验证码、安全验证、账号锁定、限流、会话无法恢复：needs_attention，暂停该账号后续自动动作，显示具体原因；用户更新凭据并通过检测后显式恢复。
- unknown 允许执行只读复核；复核仍不确定则保留 unknown，阻止同日同帖再次发布，不提供“强制重发”捷径。
- 论坛限制导致签到需要先回复时，记录明确原因；首版不静默更改用户的随机计划或增加回复数量。

## 10. API 与配置契约

建议前缀 `/api/sehuatang`，复用 CurrentUser、数据库依赖及 success 响应格式：
- GET/POST `/accounts`；GET/PATCH/DELETE `/accounts/{id}`。
- POST `/accounts/{id}/test-session`（不发帖、不签到）；POST `/accounts/{id}/signin`（复用当天动作）。
- POST `/accounts/{id}/pause`、`/resume`。
- GET `/accounts/{id}/actions`，支持日期、动作、状态筛选与分页；POST `/accounts/{id}/actions/{action_id}/verify` 仅只读复核。

test-session 在账号模式可正常登录并更新会话；不得把访问成功误报为登录成功。检测必须有已登录身份标志，无证据时返回 unknown。

删除账号前取消未执行动作并等待账号锁，移除凭据；历史动作保留脱敏结果与账号名称快照，account_id 可置空。禁止运行中的提交被删除操作截断；返回冲突让用户稍后重试。

## 11. 实施验证与验收

实施时先做不发布的协议探测和脱敏样本采集，确认当前站点域名、登录字段、首页结构、签到流程、回帖成功证据，再写适配器。没有账号时完成离线测试，但必须标注真实站点未验证，不能宣称自动签到已成功。

测试覆盖：
- 窗口边界、半夜跨日、首次中途启用、随机时间范围、操作间隔、窗口不足、停机恢复、配置修改；使用可注入时钟与随机源。
- 双调度器并发建计划、抢动作、同账号互斥、唯一目标冲突、lease 失效、手动/自动签到竞争。
- 两种登录模式、安全问题 ID/答案、Cookie 域与过期校验、加密密钥缺失、秘密字段不回显、owner 隔离与重定向限制。
- 多板块第一页、跨板块重复 tid、置顶/公告/关闭帖排除、候选不足、部分板块失败、语句池为空及随机选择。
- HTTP 200 返回登录页/错误 XML、点击按钮但无成功、写入超时、进程崩溃、unknown 不重发、验证码暂停。
- 前端编辑与状态展示，重点 Vitest 和 pnpm build；后端 focused pytest，再按影响范围扩展。
- Chromium 路径至少进行本地浏览器 smoke；amd64/arm64 镜像只有实际构建验证后才报告支持，不以已有 Dockerfile 等同本功能已验证。

真实站点验收须由用户提供自有账号/Cookie、指定板块和语句池，在明确允许的一次签到/一次回帖范围内进行；先验证登录和只读选帖，再执行有外部副作用的动作。不在开发过程中自动启用随机发帖任务。

## 12. 风险与交付边界

- 站点流程会变，第三方代码只能提供线索；当前不能保证无人值守签到成功。
- Cookie 可能绑定浏览器/网络；HTTP 不适用时可停留在正常浏览器通道，不通过反复切换出口规避风控。
- 随机时间不是规避站点规则的保证，回帖数量受站点规则约束，用户应仅在允许自动化的范围内启用。
- DB 与论坛写入不能原子提交，通过 unknown 状态和只读复核避免无依据的重复发布。
- 密钥与数据库备份须配套；恢复数据库但没有密钥无法恢复会话。

## 13. 交给实施者的选择

不改变上述行为的前提下，实施者可决定具体文件拆分、表字段类型、查询索引、锁采用事务行锁还是 advisory lock、轮询周期、API schema 命名、UI 表单布局、HTTP 客户端与 Playwright 包装方式。锁方案必须支持跨进程互斥与崩溃恢复，不得仅靠 APScheduler max_instances。

本文确认后再编写分步实施计划；遵循仓库要求在当前 checkout 工作，不使用 worktree，按功能提交且仅暂存预期文件。
