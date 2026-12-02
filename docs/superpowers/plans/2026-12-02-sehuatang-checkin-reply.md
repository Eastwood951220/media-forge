# 色花堂配置、自动签到与随机回帖 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 新增独立「色花堂 → 配置」，支持两种登录方式、持久化每日随机签到、多板块首页随机回帖和可靠结果记录。

**Architecture:** 后端新增站点专属 sehuatang 模块，配置、计划和动作独立于爬虫任务。数据库保存随机计划与提交意图，APScheduler 周期驱动认领；HTTP 为主，Playwright 正常登录/动态交互辅助。前端仅增加配置子页面，账号记录使用抽屉，不预建其他功能。

**Tech Stack:** FastAPI、SQLAlchemy、Alembic、PostgreSQL、APScheduler 3、httpx、Playwright Chromium、Fernet；React、TanStack Router/Query、Ant Design、Vitest、pytest。

**Spec:** `docs/superpowers/specs/2026-12-02-forum-checkin-reply-design.md`（已按用户补充更新模块命名与导航）。

## Global Constraints

- 在 `/Users/eastwood-mac/Code/PycharmProjects/media-forge` 当前 checkout 工作，不使用 worktree；有隔离需要时用普通 `codex/` 分支。
- 独立「色花堂」模块，当前能力放在「配置」中，后续功能不提前实现。
- 默认时区 Asia/Shanghai；签到窗口、回帖窗口默认均为 00:00–24:00，可分别缩小。
- 默认每天签到一次；自动回帖默认关闭，开启后默认每天回复 1 个不同帖子，可设置 1–5 条。
- 同账号任何两个自动操作至少相隔 5 分钟；随机计划无法满足间隔时减少回帖数量并显示原因。
- 各配置板块仅请求 `page=1`；每日数量是所有板块总数，候选不足少回，不翻页凑数。
- 秘密使用 `FORUM_CREDENTIAL_KEY` 专用密钥加密；不改变 JavDB Cookie 配置；普通读取不回显秘密。
- 遇到验证码/访问限制暂停；任何可能已发出的写请求不自动重发，不能用浏览器切换重复提交。
- 各功能使用先失败后通过的测试；每次提交明确列出文件，提交前执行 `git diff --cached --name-only`，禁止 broad git add。
- 本计划中的新文件、接口和测试均为待实现，不是已经存在或通过的结果。没有真实站点验收时明确标注。

## Review Focus

1. 中午启用、23:59 重启和窗口无法容纳计划：不跨日补发、不无限抽样（任务 5）。
2. 发出 POST 后断连/崩溃、租约过期和配置修改并发：不产生重复回复（任务 6）。
3. Cookie/重定向导向未知域名、IPv6 私网、恶意板块链接：拒绝请求并不泄露凭据（任务 2、3）。
4. 登录页返回 200、回帖按钮可点但服务器拒绝：不误报登录或发布成功（任务 3、6）。
5. 切换登录方式、清空答案、关闭回帖后再启用：字段不误清空、不泄露，残留无效规则不能启用（任务 2、8）。

---

## 文件与接口地图

新后端包 `backend/app/modules/sehuatang/`：
- `types.py`：AccountAuth、SessionData、Topic、OperationResult 等值类型与状态枚举。
- `schemas.py`、`credentials.py`、`accounts.py`、`router.py`：表单契约、秘密加密、账号 CRUD 与用户隔离。
- `adapters/urls.py`、`parsers.py`、`http_client.py`、`browser.py`、`site.py`：本站 URL 校验、纯解析、正常会话、统一适配器。
- `planner.py`：无网络随机时刻算法；`planning_service.py`：日计划入库与配置变更重排。
- `repository.py`：动作认领、账号 lease 与状态转换；`executor.py`：读写执行与核实；`scheduler.py`：短周期到期动作驱动。

新模型 `backend/app/models/sehuatang.py`：SehuatangAccount、SehuatangDailyPlan、SehuatangAction、SehuatangAccountLease；表名以 `sehuatang_` 开头。增加模型注册和迁移。

前端：`frontend/src/api/sehuatang/accounts.ts`、`frontend/src/pages/sehuatang/config/ConfigPage.tsx`、`components/AccountFormDrawer.tsx`、`components/ActionHistoryDrawer.tsx`、`hooks/useSehuatangAccounts.ts`、`utils/configValidation.ts`、`ConfigPage.module.less`。页面局部类型可用 API 模块导出类型，不创建无用途公共抽象。

修改现有 `backend/app/main.py`、`backend/tests/conftest.py`、`backend/requirements.txt`、`frontend/src/routes/index.tsx`、`frontend/src/routes/tags.ts`、`frontend/src/layout/Sidebar/index.tsx`、`frontend/src/api/queryKeys.ts`、`frontend/README.md`；部署配置与根 README 在任务 9 明确更新。`__init__.py` 随对应后端任务补齐。

所有下述 Python 类型与函数都在本计划任务内定义；时间参数均为 aware UTC datetime，日期采用 Shanghai 本地 date。

### Task 1: 模型、迁移与持久化不变量

**Files:** Create `backend/app/models/sehuatang.py`、`backend/alembic/versions/20261202_0001_sehuatang_automation.py`、`backend/tests/test_sehuatang_models.py`；Modify `backend/app/models/__init__.py`。

**Interfaces:** 产生设计第 6 节的三个模型和 SehuatangAccountLease(account_id PK/FK、token UUID、expires_at UTC)。动作增加 owner_id、account_name_snapshot、local_date，支持删账号后历史访问隔离与去重索引；account_id 可空。计划与动作历史外键删除策略采用 SET NULL，不能依赖账号 join 判断历史归属。

- [ ] 写模型测试：同账号同日只有一个计划、同计划同 slot 唯一、同账号同日同 tid 唯一、删除账号保留脱敏历史及 owner_id；断言每个约束触发 IntegrityError。
- [ ] 运行 `python -m pytest backend/tests/test_sehuatang_models.py -v`，确认因模型尚不存在失败。
- [ ] 实现模型与索引、状态字段和 lease；固定表字段映射遵循设计。迁移父版本在执行时用 Alembic heads 复核，当前观察是 `20261112_0002`，如果漂移不得产生第二个 head。
- [ ] 重跑同一测试，预期通过；在额外测试 PostgreSQL 数据库执行 upgrade → downgrade → upgrade，验证索引与外键；禁止拿用户运行数据库做回滚试验。
- [ ] 明确暂存本任务四个文件，检查 cached 文件名和 diff check 后提交 `feat: add sehuatang automation models`。

### Task 2: 账号配置契约与加密存储

**Files:** Create `backend/app/modules/sehuatang/{types,schemas,credentials,accounts}.py`、`backend/tests/test_sehuatang_accounts.py`、`backend/tests/test_sehuatang_credentials.py`；Modify `backend/requirements.txt`。

**Interfaces:**
- types：`AccountAuth(mode: Literal['password','cookie'], username: str|None, password: str|None, question_id: int, answer: str|None, cookies: list[dict])`；`SessionData(cookies: list[dict], user_agent: str)`。
- schemas：AccountCreate、AccountUpdate、AccountResponse，字段按设计；window 用分钟 0–1440，end 才可为1440，question_id 0–7；reply_count 1–5。
- `CredentialCipher.from_environment() -> CredentialCipher`、`.encrypt(payload: dict) -> str`、`.decrypt(token: str) -> dict`；缺密钥用可映射 503 的 CredentialUnavailable，不能在模块 import 阶段抛出。
- `AccountService(db: Session, cipher: CredentialCipher)` 的 `create(owner_id, body) -> SehuatangAccount`、`update(owner_id, account_id, body) -> SehuatangAccount`、`get_owned(owner_id, account_id) -> SehuatangAccount`。更新用字段是否提供区分保留；`clear_password/clear_answer/clear_cookies` 为显式操作，不允许清空后保留不能工作的启用态。

- [ ] 写测试并断言：加密往返相等、密文无明文、错误密钥拒绝；响应不存在 password/answer/cookies；他人账号返回 404；答案前后空格保留；同名账号在同 owner 下拒绝；回帖未启用时板块和语句可空，启用时不可空。
- [ ] 增加登录方式切换测试：cookie → password 必须补齐账号凭据；切换后旧会话失效、非活动秘密清除；未传字段不覆盖原秘密。
- [ ] 运行上述两个测试，确认失败后实现最小 schema、加密、账号服务；将 cryptography 声明为直接依赖，采用仓库兼容版本范围，不依赖间接安装假设。
- [ ] 重跑上述测试预期通过。测试日志和 HTTP 响应递归断言不包含秘密样例。
- [ ] 明确暂存本任务文件并检查 cached 文件后提交 `feat: secure sehuatang account configuration`。

### Task 3: URL 限制、首页解析与正常 HTTP 适配

**Files:** Create `backend/app/modules/sehuatang/adapters/{urls,parsers,http_client,site}.py`、`backend/tests/test_sehuatang_parsers.py`、`backend/tests/test_sehuatang_http.py`、`backend/tests/fixtures/sehuatang/` 下的脱敏 HTML/XML/JSON 样本。

**Interfaces:**
- types 补充 `Topic(tid: str, fid: str, url: str, title: str)`；`OperationResult(state: Literal['succeeded','already_done','not_submitted','needs_attention','unknown','failed'], reason: str, remote_post_id: str|None = None, remote_url: str|None = None)`。
- `normalize_board(value: str, base_url: str) -> str`、`validate_target(url: str, base_url: str) -> str`；tid/fid 只接受正整数标识。
- `parse_topics(html: str, fid: str, base_url: str) -> list[Topic]`、`parse_login_state(html: str) -> Literal['authenticated','anonymous','blocked','unknown']`、`parse_signin_state(html: str) -> Literal['signed','unsigned','blocked','unknown']`。
- `SehuatangSite(base_url: str, transport=None)`：`test_session(session: SessionData) -> OperationResult`、`login(auth: AccountAuth) -> SessionData`、`list_topics(session: SessionData, fids: list[str]) -> list[Topic]`、`check_topic(session, topic) -> OperationResult`、`signin(session) -> OperationResult`、`reply(session, topic, message: str) -> OperationResult`、`verify(session, kind: str, tid: str|None, message: str|None, remote_post_id: str|None) -> OperationResult`。未证明提交前失败的异常必须返回 unknown，不由调用方猜测。

- [ ] 写脱敏解析测试：同 tid 去重、置顶/公告/关闭主题排除；登录页 200 不算 authenticated，异常 XML 不算成功；缺 formhash 拒绝提交。样本来自参考源码推导时明确标记 synthetic，不能假称真实站点抓取。
- [ ] 写 MockTransport 测试：所有板块请求强制 page=1；只跟随受支持 HTTPS 域名；拒绝其他 host/端口/userinfo、localhost、私网 IPv4/IPv6、未知重定向和越域 Cookie；确保拒绝发生在带凭据发送前。DNS 校验与连接使用同一已检查地址或等效 pinning，不能只校验后重新解析。
- [ ] 运行 `python -m pytest backend/tests/test_sehuatang_parsers.py backend/tests/test_sehuatang_http.py -v`，确认失败。
- [ ] 实现仅本站所需解析和 HTTP 请求，显式 timeout、逐跳验证、业务结果校验；受支持域名来自已核验的部署配置白名单，不开放任意 URL；没有真实样本的写接口默认 report unsupported/needs_attention，不能靠猜测启用发帖。
- [ ] 重跑测试通过；记录哪些路径已由样本证明、哪些仍待真实账号验证，记录在任务 9 的 verification 文件。
- [ ] 明确暂存适配器、类型增量与测试样本，检查后提交 `feat: add sehuatang http adapter and parsers`。

### Task 4: Playwright 正常登录与会话桥接

**Files:** Create `backend/app/modules/sehuatang/adapters/browser.py`、`backend/tests/test_sehuatang_browser.py`；Modify `adapters/site.py`。

**Interfaces:** `BrowserSessionProvider.login(auth: AccountAuth, base_url: str) -> SessionData`；`BrowserSessionProvider.test_session(session: SessionData, base_url: str) -> OperationResult`；`BrowserSessionProvider.execute(kind: str, session: SessionData, base_url: str, topic: Topic|None, message: str|None) -> OperationResult`，与 HTTP 一样区分未提交与结果不明。

- [ ] 写 Fake Playwright 测试：question_id 精确选 value，答案保持原文；每个账号独立 context 且成功失败均关闭；保存 Cookie 完整属性和 UA；缺浏览器返回明确配置错误。
- [ ] 增加验证码/锁定不走替代通道、HTTP 写请求 unknown 不调用浏览器 execute 的断言；仅在明确未提交且页面需正常 JS 时允许辅助。
- [ ] 运行 `python -m pytest backend/tests/test_sehuatang_browser.py -v` 确认失败。
- [ ] 实现 browser provider 与站点 facade 的切换；同步 Python API 与现有同步 worker 保持一致，不新引入 Selenium，不让无效登录截图持久化。
- [ ] 重跑通过；用本地测试 HTML 做实际 Chromium smoke（不能将其描述为站点登录成功），执行成功后关闭 context/process。
- [ ] 明确暂存本任务文件，检查后提交 `feat: add sehuatang browser session assistance`。

### Task 5: 随机时间算法与每日计划

**Files:** Create `backend/app/modules/sehuatang/{planner,planning_service}.py`、`backend/tests/test_sehuatang_planner.py`、`backend/tests/test_sehuatang_planning_service.py`。

**Interfaces:** types 增加 `PlannedSlot(kind: str, slot_index: int, scheduled_at: datetime, expires_at: datetime)`；`build_daily_slots(account: SehuatangAccount, now: datetime, rng: random.Random) -> tuple[list[PlannedSlot], str|None]`；`ensure_daily_plan(db, account, now, rng) -> SehuatangDailyPlan`；`reconcile_remaining_plan(db, account, now, rng) -> SehuatangDailyPlan`。

- [ ] 写可注入时钟/rng 测试：时刻在各自半开窗口内、最小间隔 >=300 秒、最多一个签到和配置条数回复、同 seed 可复现；不够容纳时有界终止并优先保留签到。
- [ ] 写中午新启用仅抽未来、23:59 已过窗口跳过、跨日旧动作不补发、同日重启计划不变、修改数量只增减差额且保留 succeeded/unknown 动作的测试。
- [ ] 运行 `python -m pytest backend/tests/test_sehuatang_planner.py backend/tests/test_sehuatang_planning_service.py -v` 确认失败。
- [ ] 实现随机计划与配置快照，使用唯一键 get-or-create；配置重排时在账号锁内，已存在动作 slot_index 永不重新使用、取消动作也保留历史。尚未确认的回帖占用当日配额，不能因为 unknown 再补一条。
- [ ] 重跑测试通过；并发 get-or-create 的真实 PostgreSQL 测试列入任务 6，SQLite 结果不作为跨进程证明。
- [ ] 明确暂存对应文件并检查，提交 `feat: persist randomized sehuatang daily plans`。

### Task 6: 认领、执行与无重复提交恢复

**Files:** Create `backend/app/modules/sehuatang/{repository,executor}.py`、`backend/tests/test_sehuatang_executor.py`、`backend/tests/test_sehuatang_concurrency.py`。

**Interfaces:**
- `AccountLeaseStore.acquire(db, account_id, now, ttl_seconds: int = 120) -> str|None`、`renew(db, account_id, token, now) -> bool`、`release(db, account_id, token) -> None`，token 参与所有写入 fencing；执行时每 30 秒续租，失租不得再发送写请求。
- `ActionRepository.claim_due(db, now, worker_id: str, limit: int) -> list[UUID]`、`mark_submission_intent(db, action_id, token, now) -> None`、`finish(db, action_id, token, result: OperationResult, now) -> None`。
- `execute_action(action_id: UUID, *, session_factory, site_factory, cipher, clock, rng) -> None`；`verify_action(owner_id: UUID, action_id: UUID, *, session_factory, site_factory, cipher, clock) -> OperationResult`。

- [ ] 写 FakeSite 测试：多个板块合并后 tid 均匀随机、当日不重复、候选不足少回、语句随机且落库；部分板块失败仍可执行；无候选跳过、提交前关闭帖最多替换 3 个。
- [ ] 写执行失败测试：HTTP 200 业务拒绝不算成功；发出写请求超时、记录提交意图后崩溃都转 unknown/只读核实，恢复不得第二次 reply；锁定与验证码暂停账号；读取最多首次加两次重试且不超窗口。
- [ ] 写 PostgreSQL 并发测试（独立测试 DB）：两个 worker 只能各动作认领一次，同账号不同动作不能重叠、续租失效 fencing 生效；同日建计划唯一；配置更新/手动签到与定时执行竞争不重复提交。
- [ ] 运行 `python -m pytest backend/tests/test_sehuatang_executor.py backend/tests/test_sehuatang_concurrency.py -v`，确认测试覆盖的缺失行为确实失败。
- [ ] 实现短事务认领，不能持有 DB transaction 跨网络。写入前保存提交意图，写入结束后复核；账号 lease 丢失先退出，不把 lease 过期动作当未提交重新发布。写请求/浏览器操作必须有短于 lease TTL 的硬超时，所有重新认领且曾标记提交意图的动作只允许 verify，避免陈旧 worker 与新 worker 双写。
- [ ] 重跑离线与真实 PostgreSQL 测试通过；没有测试 DB 时明确标记并发验证缺项，不在任务记录写成通过。
- [ ] 明确暂存本任务文件并检查，提交 `feat: safely execute sehuatang scheduled actions`。

### Task 7: API、后台生命周期与手动操作

**Files:** Create `backend/app/modules/sehuatang/{router,scheduler}.py`、`backend/tests/test_sehuatang_api.py`、`backend/tests/test_sehuatang_scheduler.py`；Modify `backend/app/main.py`、`backend/tests/conftest.py`、`accounts.py`。

**Interfaces:** `SehuatangScheduler.start() -> None`、`.shutdown() -> None`、`.tick() -> None`，单例 `sehuatang_scheduler`；每 30 秒扫描并用最多 2 个线程执行，不能无限堆队列；先创建当天计划再认领到期动作。API 完整使用 `/api/sehuatang`，路径按设计第10节。

- [ ] API 测试断言全部端点鉴权/owner 校验、分页历史过滤、秘密不回显；缺密钥论坛写接口 503 但 app 健康接口正常；test-session 不能签到/回帖；signin 复用当天签到动作并遵守账号启用/锁及最小间隔（必要时返回已排队）。
- [ ] 测试 pause 取消未执行项、resume 要求会话检测通过、delete 运行中返回 409 并保留历史；暂停不清空用户配置的 signin/reply 偏好。
- [ ] 生命周期测试断言只在 DB 就绪后 start、关闭 shutdown、没密钥不会启动自动执行；更新 conftest patch，防止现有测试启动真实调度线程。
- [ ] 运行 `python -m pytest backend/tests/test_sehuatang_api.py backend/tests/test_sehuatang_scheduler.py -v` 确认失败。
- [ ] 实现 API 与启动挂载；账号 create/update/test/pause/resume/delete 和 executor 共用 AccountLeaseStore。配置响应返回安全状态、当日计划与下次动作摘要，不查询秘密到前端。
- [ ] 重跑以上测试及 `backend/tests/test_crawler_schedules_api.py`、`backend/tests/test_settings_cookie_filter_adapters.py`，确认既有功能未受影响。
- [ ] 明确暂存对应文件并检查，提交 `feat: expose sehuatang automation api and scheduler`。

### Task 8: 色花堂模块与配置页面

**Files:** Create 文件地图列出的前端文件及同目录 `__tests__/ConfigPage.test.tsx`、`__tests__/configValidation.test.ts`；Create `frontend/tests/sehuatang-navigation.test.tsx`；Modify `frontend/src/routes/index.tsx`、`tags.ts`、`frontend/src/layout/Sidebar/index.tsx`、`frontend/src/api/queryKeys.ts`、`frontend/README.md`。

**Interfaces:** API 导出 AccountResponse、AccountCreate、AccountUpdate、ActionResponse；`fetchAccounts()`、`createAccount(body)`、`updateAccount(id, body)`、`deleteAccount(id)`、`testSession(id)`、`signin(id)`、`pauseAccount(id)`、`resumeAccount(id)`、`fetchActions(id, params)`、`verifyAction(id, actionId)`；全部通过现有 request 层调用，不导入 Axios。`queryKeys.sehuatang.accounts()`、`.actions(id, filters)`、`.status(id)`。

- [ ] 导航测试断言：侧边栏顶级「色花堂」，唯一首版子项「配置」链接 `/sehuatang/config`；`/sehuatang` 重定向；标签标题「色花堂配置」，activeMenu 正确。使用当前手写 createRoute 注册，不创建文件路由占位文件。
- [ ] 表单测试：password/cookie 模式切换、question_id=0 清理问题依赖、原答案空格保留、未改秘密不提交、显式清空确认、空 Cookie JSON 和非数组拒绝；回帖启用必须有板块/语句、条数1–5、窗口校验24:00仅结束合法。
- [ ] 页面测试：账号摘要、测试状态、签到反馈、暂停恢复、分页记录抽屉、unknown 与 needs_attention 明确展示；不出现“立即回帖”或未来功能占位菜单。
- [ ] 从 frontend 运行 `pnpm test -- --run src/pages/sehuatang/config tests/sehuatang-navigation.test.tsx`，确认失败。
- [ ] 实现 ConfigPage 及局部组件、query hook、命名空间失效；仅对可见页做适度轮询（如15秒），切页停止，不新增 SSE 协议。复用 Ant Design 现有视觉规范，更新 README 模块结构与路由。
- [ ] 重跑聚焦测试、`pnpm build`，再运行 `pnpm test -- --run`（路由/布局有修改），预期全通过；实际失败按输出修复，不以安装成功等同测试通过。
- [ ] 明确暂存这些前端文件并检查，提交 `feat: add sehuatang configuration module`。

### Task 9: 部署说明、联调与最终交付

**Files:** Modify `docker-compose.yml`、`README.md`；Create `docs/verification/2026-12-02-sehuatang-automation.md`；仅在实际复用 MIT 代码时更新仓库相应第三方许可文件（执行时检查已有约定）。

**Interfaces:** Compose 显式透传 `${FORUM_CREDENTIAL_KEY:-}`；README 给出离线生成 Fernet key 命令与独立备份/恢复方法，绝不写入真实 key。缺 key 不破坏现有服务。

- [ ] 写验证记录的待验收清单，对齐设计第11节，标注离线样本、mock、真实 PostgreSQL、真实 Chromium、真实站点各自证据，不相互替代。
- [ ] 更新部署配置与说明，核实没有真实 Cookie/密码/答案进 git diff 或日志；检查项目备份能力是否会遗漏新表，并在说明明确本功能需数据库全备与独立密钥备份，不偷偷扩大已有业务归档格式。
- [ ] 运行 `python -m pytest backend/tests/test_sehuatang*.py -v`、既有受影响回归、前端 build 与完整非watch测试，保存命令、退出码、关键输出；运行 `git diff --check`。
- [ ] 在额外测试数据库验证迁移恢复；执行真实 Chromium smoke。amd64/arm64 Docker 构建仅按实际执行结果记录，未构建不能报告支持已验证；不自动部署。
- [ ] 取得用户提供的自有账号/Cookie、板块和语句后，先做登录/首页只读验证；在明确允许的一次签到/一次回帖范围内做真实验收，保持其他自动回帖关闭。若暂未取得凭据，保留该项未验证并禁用未知写路径，不阻塞其他离线交付。
- [ ] 明确暂存对应部署/文档/许可文件并检查，提交 `docs: document sehuatang deployment and verification`。
- [ ] 完成后做整个改动的代码审查、重跑修复影响的测试；交付各提交、验证结果、密钥配置步骤、未验收项与恢复方式。不得把本实施计划或设计提交称为功能已经实现。

## 自检与实施顺序

严格依次执行1→9：任务2的值类型供3/4使用，3/4统一适配器供6使用，5提供日计划，6统一锁/状态机供7使用，7 API供8使用；不并行改这些共享接口。任务2/5需要最终接入的锁调用在6/7完成，未接入前不得启动调度或声称并发安全。

覆盖映射：设计1–4→任务3/4/8；设计5→任务2/3/4；设计6→任务1；设计7→任务5/6/7；设计8→任务3/6；设计9→任务4/6；设计10→任务7/8；设计11–13→任务9与各任务测试。Review Focus 五项分别有明确测试归属。

执行方式待用户选择；本轮只提交已批准设计的补充及实施计划，不开始业务实现。


### Task 10: 用户追加每日操作历史与每周休息

用户在实施中明确追加，无需预建其他功能。新增 `frontend/src/pages/sehuatang/history/HistoryPage.tsx`、HistoryPage.module.less、其页面测试；新增后端 weekly.py、SehuatangWeeklyPlan、GET /api/sehuatang/actions 和 started_at 字段。

- [x] 先写每日历史 owner 隔离、已删除账号、日期过滤测试，确认404失败；实现后通过。
- [x] 先写独立历史页面测试，确认模块不存在失败；实现日期/账号/动作/状态筛选、记录列表与只读核实，测试通过。
- [x] 先写每周休息持久化、跨周、新休息日无签到回帖且记录 skipped 测试，确认模型缺失失败；实现 weekly.py 与日计划集成后通过。
- [x] 更新导航、类型、配置页休息日期和历史筛选；更新尚未部署的 feature migration，不修改旧迁移。
- [x] 最终整合验证、文档、提交（以实际记录为准，不据此宣称真实站点写入已验收）。


### Task 11: 单账号配置修正（用户追加）

- [x] 单账号服务/数据库约束测试先失败，再实现 owner 唯一与迁移0002；遗留多账号保护通过真实PostgreSQL验证，不删数据。
- [x] 移除配置页账号表格和新增入口，将账号编辑抽屉重构为直接显示的 AccountSettingsForm；右侧状态卡片参考爬虫配置布局。
- [x] 对背景刷新不覆盖草稿、会话切换、敏感字段保存行为补回归。审查发现已有 GET Promise 跨登录复用，按论坛私有读取单独禁用并做延迟响应 RED→GREEN 测试。
- [x] 保留每日历史、每周休息与菜单位置；本次不实现未来爬虫功能。
