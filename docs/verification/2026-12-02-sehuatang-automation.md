# 色花堂自动化验证记录（2026-12-02）

## 范围

独立色花堂配置模块、账号/安全问题/Cookie、加密凭据、随机日计划、板块第一页选帖、随机语句、跨进程 lease 与提交意图、状态核实及 UI。无自动注册、升级或第三方托管接口。

## 已实际执行

- 新功能单元/接口测试：`python -m pytest backend/tests/test_sehuatang*.py -q`：36 passed，1 skipped（PostgreSQL 集成测试）。各功能新增测试均曾在对应实现前失败；含配置、URL/DNS、解析、普通表单签到、unknown 不重发、静态板块链接与人工验证立即暂停回归。
- 受影响既有后端回归：`test_crawler_schedules_api.py`、`test_settings_cookie_filter_adapters.py` 与论坛 API/scheduler 合计 22 passed。
- 前端聚焦：`pnpm exec vitest run src/pages/sehuatang/config tests/sehuatang-navigation.test.tsx --maxWorkers=2`：3 files、5 tests passed。
- `pnpm build`：通过（已有大于 500KB 的 chunk 提示，jsdom 测试仍有 getComputedStyle/第三方库提示，不宣称无警告）。
- 完整前端：`pnpm exec vitest run --maxWorkers=2`：69 files passed、7 failed；318 tests passed、29 failed，3 unhandled errors。
  在 `/tmp` 的 `git archive 6a4004b frontend` 只读基线副本复现相同 7 files、29 failures；未使用 Git worktree。
  失败文件：`tests/crawler-run-detail.ui.test.tsx`、`tests/movie-list.ui.test.tsx`、`src/pages/content/movies/__tests__/movie-list-page-column-settings.test.tsx`、`tests/route-keepalive.ui.test.tsx`、`tests/run-detail-realtime.ui.test.tsx`、`tests/storage-config.ui.test.tsx`、`src/components/ThemeModeToggle/ThemeModeToggle.test.tsx`。
- 完整后端首次在 collection 阶段失败：已有 `backend/tests/test_graphify_hotspots.py` 引用缺失的 `scripts.analyze_graphify_hotspots`。未删除或修改该测试。跳过该文件的扩展运行结果另行记录，不能将论坛聚焦通过等同全量通过。
- 已安装 Chromium 后执行真实本地 HTML 输入与下拉选择 smoke，通过；这不等于后端真实站点登录通过。

## 单独请求的登录检查

用户明确授权在 `https://www.sehuatang.org/index.php` 尝试正常登录。使用临时应用内浏览器，先点击普通入口 Continue，再填写账号密码及安全问题 ID 7，关闭长效自动登录，提交一次。

观察到「退出」链接、登录表单消失、Lv4 用户组，因此本次浏览器登录成功。观察到真实签到入口 `plugin.php?id=dd_sign:index`。未点击签到提交、未回帖，未导出或将真实凭据/Cookie写入任何项目文件、测试样本、截图或日志。

**这只证明该次 UI 登录成功，不能证明新后端适配器的端到端登录已通过。**

## 真实环境限制 / 待验证

- 本机 DNS 将目标解析为 `198.18.0.206`，受校验传输明确拒绝非公网 IP，后端真实网络路径尚未验证；不为了测试禁用安全校验。
- 初次验证时本机只有 libpq 客户端：`psql` 无可连接本地服务器；`initdb` 报同目录没有 postgres。临时 PostgreSQL 无法启动，当时 migration upgrade/downgrade/upgrade 与真实并发测试尚未执行；续作已补齐，见后文。
- PostgreSQL 并发集成测试使用显式 `SEHUATANG_TEST_DATABASE_URL` 指向额外测试库；不允许使用运行数据库。
- 真实签到与真实回帖均未验证；写入默认需要 `SEHUATANG_WRITES_VERIFIED=1` 才尝试普通表单路径；动态验证仍停止等待人工，不报告成功。
- 浏览器动态写入路径没有经过真实协议验证，明确返回 needs_attention；没有擅自引入验证码求解。
- 没有构建/部署 amd64 或 arm64 Docker 镜像，不能宣称对应平台已验收。
- 当前不支持代理传输；Fake-IP 环境需在部署层提供该站点真实公网解析。

## 恢复

先停用论坛账号自动任务，或者移除 FORUM_CREDENTIAL_KEY 并重启后端，然后回到原代码版本。保留新增表可保留历史和加密凭据；不要对已有数据执行破坏性 downgrade。备份需要完整 PostgreSQL 数据库和单独保管的密钥，现有业务归档不包含新表。续作已在额外 PostgreSQL 测试库中完成假数据备份恢复演练，未触碰运行数据库；不把测试库演练等同生产恢复验收。


## 追加功能与独立审查修复

- 用户追加每日独立历史页面及每周随机休息1–2天，均有先失败后通过的新增测试；新增 started_at 与 weekly plan，尚未部署的新迁移已同步。
- 独立整体审查指出2项Critical及8项Important，已统一修复并补回归：敏感POST禁用sessionStorage重复提交缓存；浏览器通过受控、逐跳验证的出口获取资源并禁止POST重定向，禁用Service Worker；提交意图CAS+租约行锁；真正POST前（TLS连接后）复核窗口与锁；昨日签到不拿今日状态充当证据；仅可信归属回执产生pid且unknown保留定位；新密码账号正常登录；未改变的凭据不抹会话；按config_version自愈中断重排；运行时丢弃过期Cookie并校验账号host。
- 所有已报告问题补了RED→GREEN回归（前端秘密测试初始假adapter缺少XHR request字段，修正测试双后临时撤回开关确认确实捕捉sessionStorage秘密，再恢复开关通过）。
- 扩展后端运行（跳过缺失scripts模块测试）在226.87秒后中断：144 passed、4 failed、1 skipped；失败为 `TestAuthLogin::test_login_success`（断言旧响应结构）、`TestHealth::test_health_check`、`test_list_sub_files_passes_force_refresh_to_grpc_request`、`test_gateway_list_files_forwards_force_refresh`。未把中断运行称为全量通过；不修改这些无关测试。


## 新增范围审查修复与最终聚焦结果

- 新历史页增量审查发现两项 Important：跨登录复用 QueryClient 缓存、一次编辑递归重排两次。均已补先失败回归并修复：使用不含 token、且不持久化的登录 sessionScope 分区所有论坛查询；重排显式取当前计划，不再递归重复生成。
- 新版记录的 submitted_at 是「提交意图时间」，不是远端成功时间；真正成功必须有 confirmed_at 和明确证据。
- 用户账号真实密码、答案未写入源码、文档、测试、配置或截图；所有开发回归用假凭据。


最终聚焦后端：`python -m pytest backend/tests/test_sehuatang*.py backend/tests/test_crawler_schedules_api.py backend/tests/test_settings_cookie_filter_adapters.py -q`：71 passed、1 skipped（独立PostgreSQL）。
最终聚焦前端：新增配置、历史、跨登录隔离、秘密不缓存、导航测试均通过；另验证已有 auth-invalid-token 测试。局部 ESLint 无错误。
真实 Chromium 本地页面 smoke 使用完全拦截的假 API：配置页、账号抽屉、本周休息日期、独立历史页均可见；不访问真实论坛、不发送真实凭据，截图仅有演示账号。
新 0001 未在本任务应用或部署；如果有人独立应用了本分支中间版本的 0001，应重建其额外测试库再验证最终 schema，不能将中间测试库当正式已升级实例。

最终全量前端重跑：71 files passed、7 failed；321 tests passed、29 failed，4 unhandled errors。失败仍为上述基线复现的7个既有文件。最终聚焦前端含既有 auth-invalid-token：6 files、9 tests passed；局部 ESLint 0 errors/0 warnings，pnpm build通过（原有大chunk提示保留）。
补充跨午夜只读签到证据回归：先失败，再使 finish 阶段拒绝将次日状态归属前一日，确保 record 与返回状态均保留 unknown。


## 续作：真实 PostgreSQL 与菜单顺序（2026-12-02）

- 按用户要求将「色花堂」移到「内容管理」正上方，其他菜单顺序不变。新增实际 DOM 顺序回归：旧位置失败、新位置通过；不是只检查源码字符串。
- 使用本机已经缓存的 `postgres:18.4` 镜像启动独立、临时的 `media-forge-sehuatang-verification` 容器，仅绑定 `127.0.0.1:55439`，不挂载运行数据，不修改现有 `postgres18`/`redis8` 容器。
- 新测试通过 `SEHUATANG_TEST_DATABASE_URL` 显式选中额外测试库；各测试使用随机 schema，结束删除自己的 schema。Alembic 测试临时屏蔽 runtime_config 读取，避免误连运行数据库。
- `test_sehuatang_postgres_migration.py` 与 `test_sehuatang_concurrency.py`：**5 passed**。
  1. 以前置 users 表模拟功能升级的已有依赖，stamp 前版 `20261112_0002` 后，真实执行 feature upgrade → downgrade → upgrade，五张表与 started_at 均正确，原 users 数据保留。
  2. 四个独立 OS 进程通过 barrier 同时申请同一账号 lease，四个不同 PID，仅一个获锁。
  3. 两个数据库连接并发记录同一提交意图，只有一个事务成功，另一个被 CAS 拒绝。
  4. 原多线程 lease 测试通过。
  5. 使用 pg_dump/pg_restore 恢复到额外的随机命名数据库，核对假账号加密凭据可解密、unknown 历史和每周休息日期均保留；测试后删除恢复副本。未备份或读取真实账号凭据。
- 曾尝试安装 Homebrew PostgreSQL 17 用作临时验证依赖，但 initdb 缺少 postgres.bki，未启动该服务；最终改用上述已有 Docker 镜像完成验证。安装日志位于本机临时目录，不修改应用部署配置。
- 仍未运行正式迁移或部署应用，也未提交真实签到/回帖。后端域名解析仍为 Fake-IP 时会拒绝连接，不关闭校验来换取测试通过。

续作合并验证结果：显式使用独立 PostgreSQL 测试库运行论坛全部测试及受影响后端回归，**76 passed、0 skipped**；前端聚焦 **10 passed**，`pnpm build` 通过。其余全量测试的既有失败仍按前文保留，不能将这些聚焦通过称为整个仓库全绿。验证完成后仅停止并删除临时验证容器，原 `postgres18`、`redis8` 保持运行。


## 单账号配置修正

用户要求配置只保留一个账号并仿照爬虫配置。已改为内联分区表单与右侧状态，后台刷新不冲掉草稿；首次保存创建、之后更新同一份配置。保持原 owner 隔离，每owner一份配置；新增唯一约束迁移0002。旧数据库多账号时明确中止升级并保留所有记录，已在独立 PostgreSQL 验证。未新增后续色花堂爬虫。

单账号服务与唯一约束 RED→GREEN；组件不显示新增/账号列表，编辑草稿经重新请求仍保留。新审查未发现新逻辑阻断，但发现旧的传输层 GET 去重可在切换登录时复用前一用户的延迟响应，已为论坛私有读取禁用传输复用，并用真实Axios拦截器+假身份做先失败后通过测试。无真实凭据参与。

真实本地 Chromium 使用合成 API 验证直接显示的单账号表单、周休息和历史页，通过。部署须运行 `alembic upgrade head` 到 `20261202_0002`；没有对运行数据库执行迁移。

本次单账号修正最终验证：独立 PostgreSQL 环境下论坛及受影响后端 **79 passed**；前端聚焦 **12 passed**，构建通过，局部 ESLint 无错误。单账号内联布局和后台刷新草稿已通过真实 Chromium（合成 API）与组件测试；真实站点写入仍未启用。
