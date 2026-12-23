# Media Forge Frontend

React single-page application for Media Forge. It provides initialization,
authentication, dashboard, crawler, content, and storage management views for
the FastAPI backend.

## Stack

- React 19 + TypeScript 6
- Vite 8
- Ant Design 6
- Tailwind CSS 4 through `@tailwindcss/vite`
- TanStack Router 1.x for routing
- TanStack Query 5.x for server state
- Zustand 5 for client state
- Axios for HTTP requests
- Vitest + React Testing Library for tests

## Quick Start

Run commands from `frontend/`:

```bash
npm install
npm run dev
```

The Vite dev server uses port `18643` and proxies `/api` to
`http://localhost:18642`.

Common scripts:

```bash
npm run dev
npm run build
npm run preview
npm run lint
npm test
npm run test:ui
npm run test:coverage
```

## Source Layout

```text
src/
  api/          Backend API modules and DTO types
  assets/       Static assets imported by the app
  components/   Shared UI components
  enums/        Shared enums
  hooks/        Shared React hooks
  layout/       Main shell, sidebar, header, tags view, route cache
  lib/          Shared library setup such as TanStack Query client
  pages/        Route pages grouped by business module
  realtime/     Server-sent event client and realtime event types
  request/      Axios instance, interceptors, transform, cache, cancel helpers
  routes/       TanStack Router route tree, guards, route tag metadata
  stores/       Zustand stores
  styles/       Global styles and view transition styles
  types/        Generated and global type declarations
  utils/        Shared utilities
```

Use `@/` for imports from `src/`; the alias is configured in
`vite.config.ts`.

## Application Shell

`src/App.tsx` wires global styles, the TanStack Query client, and the router.
It also synchronizes theme variables to `<html>` and checks initialization
status before rendering unauthenticated routes.

Authenticated pages render inside `src/layout/`:

- `Sidebar/` defines the main navigation groups: 仪表盘, 爬虫, 存储, 刮削, 内容管理.
- `Header/` shows the current route title, theme toggle, user identity, and logout.
- `TagsView/` tracks visited route tabs and tab actions.
- `routeCache.tsx` wraps routed pages with `keepalive-for-react`. `/login`,
  `/init`, and the task list pages `/crawler/runs`, `/storage/tasks`, and
  `/scraping/tasks` are excluded (`ROUTE_CACHE_EXCLUDE_PATHS` in
  `routeCacheControl.ts`) so those lists refresh on entry; detail routes stay
  cached.

## Routes And Pages

Routes are declared manually in `src/routes/index.tsx`. Route titles and cache
keys are centralized in `src/routes/tags.ts`.

Current route modules:

| Route | Page | Purpose |
| --- | --- | --- |
| `/init` | `pages/init/InitPage.tsx` | First-run PostgreSQL and Redis configuration |
| `/login` | `pages/login/LoginPage.tsx` | Authentication |
| `/` | `pages/dashboard/DashboardPage.tsx` | Dashboard overview |
| `/crawler/tasks` | `pages/crawler/tasks/TaskListPage.tsx` | Crawler task list and runtime actions |
| `/crawler/tasks/new` | `pages/crawler/tasks/TaskFormPage.tsx` | Create crawler task |
| `/crawler/tasks/$id/edit` | `pages/crawler/tasks/TaskFormPage.tsx` | Edit crawler task |
| `/crawler/runs` | `pages/crawler/runs/RunListPage.tsx` | Crawler run history |
| `/crawler/runs/$id` | `pages/crawler/runs/RunDetailPage.tsx` | Run logs, task summary, retry actions |
| `/crawler/config` | `pages/crawler/config/ConfigPage.tsx` | Crawler and cookie configuration |
| `/crawler/schedules` | `pages/crawler/schedules/ScheduleListPage.tsx` | Crawler schedule list, create/edit, and trigger history |
| `/content/movies` | `pages/content/movies/MovieListPage.tsx` | Movie list, filters, storage sync, push actions |
| `/content/daily-recommendations` | `pages/content/daily-recommendations/DailyRecommendationPage.tsx` | Daily JavDB recommendations plus 热播 / TOP250 / 排行 tabs with save/storage actions and per-tab refresh schedules |
| `/backup` | `pages/backup/BackupPage.tsx` | Manual/automatic backup and restore |
| `/storage/config` | `pages/storage/config/StorageConfigPage.tsx` | CloudDrive2/storage target configuration |
| `/scraping/tasks` | `pages/scraping/tasks/TaskListPage.tsx` | Scraping task list, progress, cancel/retry |
| `/scraping/tasks/$id` | `pages/scraping/tasks/TaskDetailPage.tsx` | Scraping task detail, item results, cancel/retry |
| `/scraping/config` | `pages/scraping/config/ScrapingConfigPage.tsx` | Scraping service config, folder picker, directory scan, and STRM generation trigger |
| `/storage/tasks` | `pages/storage/tasks/StorageTaskListPage.tsx` | Storage main task list |
| `/storage/tasks/$id` | `pages/storage/tasks/StorageTaskDetailPage.tsx` | Storage task detail and subtasks |
| `/storage/tasks/subtasks/$id` | `pages/storage/tasks/StorageSubTaskDetailPage.tsx` | Storage subtask detail, files, logs, timeline |

`src/routes/-guards.ts` owns initialization and authentication guards. Layout
routes require both initialization and authentication.

Route pages are registered with `lazyRouteComponent(() => import(...))` so each
page builds into its own chunk and is fetched only when its route is opened
(preloading on hover/focus via `defaultPreload: 'intent'`). `src/layout` stays
eagerly imported because every authenticated route renders it. Keep new route
pages lazy, and give route components any extra time they need in tests, since
their chunk loads asynchronously.

## API Modules

API modules live under `src/api/` and should export typed functions rather than
calling Axios directly from pages.

Current API groups:

- `init/`: initialization config and connection tests.
- `login/`: login and logout.
- `dashboard/`: dashboard overview.
- `crawlTask/`: crawler task CRUD, one static paginated task-list API, and run submission actions.
- `crawlerRun/`: one static paginated run-list API, run detail/log/subtask APIs, and stop/restart/retry actions.
- `crawler/crawlerConfig/`: crawler config and cookies config.
- `crawler/crawlerSchedule/`: crawler schedule CRUD, enable/disable/trigger, and run-history APIs.
- `movie/`: movie list/detail/filter config, delete, storage sync.
- `backup/`: backup config, local file list/delete/download, export/restore jobs, and job status.
- `storage/storageConfig/`: storage config and connection test.
- `storage/storageIndex/`: storage index status and refresh.
- `storage/storageTasks/`: storage push creation and task/subtask detail APIs.
- `scraping/scrapingConfig/`: scraping service config, server-side folder browsing, directory scan, and MetaTube Server movie provider priority.
- `scraping/tasks/`: scraping task list and detail, including an item drawer with persisted step history and logs.
- `scraping/scrapingTasks/`: scraping task list/detail, create, cancel, and retry actions.

The shared request layer is `src/request/`. It adds token injection, GET
parameter normalization, repeat-submit checks, cancellation, optional GET cache,
response transformation, and error handling. Use `request.get/post/put/delete`
or the base `request(config)` helper from API modules.

## State And Realtime

### Data Ownership

State is split across three layers by ownership boundary:

| Layer | Owns | Store |
|-------|------|-------|
| TanStack Query | Static/paginated data — task lists, run lists, run detail pages, task detail rows, logs | Query cache, invalidated on mutation success |
| Zustand (runtime) | Ephemeral overlay — connection status, task runtime status, run runtime status by ID | `useCrawlerRuntimeStore` |
| React state (page-local) | Screen-level mutable state — run-detail subtask rows, task summaries, log entries | `useState` in `useRunDetail` |

**Rule:** Zustand never stores page-level detail data. The run-detail page owns its subtask list, summary, and logs locally. Global events update it via `setState` callbacks passed through `useRunDetailRealtime`.

### Stores

Zustand stores:

- `useAuthStore`: token and authentication state, synchronized with cookies.
- `useThemeStore`: light/dark mode and primary color.
- `useTagsViewStore`: visited route tabs and tab close/reset operations.
- `useCrawlerRuntimeStore`: EventSource connection status, task runtime snapshots/statistics, and run runtime status map. Never stores task rows, task summaries, run-detail subtask rows, or run logs.

### Realtime Events

Realtime updates use server-sent events in `src/realtime/eventSourceClient.ts`.
The authenticated application shell in `src/layout/` owns a single EventSource
connection for all authenticated pages. Every event first passes through the
global realtime reducer so task/runtime overlays in `useCrawlerRuntimeStore`
stay current even when the user is on another page. Feature hooks may subscribe
only for page-local data that should not enter the global store.

Event ownership:

- **Task list page** (`/crawler/tasks`): calls only the task-list REST API for static rows. Top statistics and row runtime status come from `useCrawlerRuntimeStore`, populated by `crawler.task.runtime.snapshot`, `crawler.task.status.updated`, and `crawler.run.status.updated`.
- **Run list page** (`/crawler/runs`): calls only the run-list REST API for static rows, then overlays runtime status from `useCrawlerRuntimeStore`.
- **Run detail page** (`/crawler/runs/$id`): uses REST for initial run/log/subtask data and keeps subtask rows, summary, and logs in local React state. It consumes `crawler.run.status.updated`, `crawler.run.detail.updated`, and `crawler.run.log.appended` locally via `useRunDetailRealtime`, refetching only for explicit resync, structural subtask refreshes, filter/page changes, or mutation-error recovery. Agent work items and events are fetched by `useRunAgentDiagnostics` and rendered by `AgentExecutionCard`/`AgentExecutionTimeline`, consuming `crawler.agent.event.created` and resyncing on `system.resync_required`.
- **Crawler config page** (`/crawler/config`): fetches static config plus Agent health/events via `useAgentDiagnostics` (TanStack Query + `useInfiniteQuery`), subscribes to `crawler.agent.event.created` for live events, and exposes `AgentHealthCard`/`AgentEventList` in both JavDB fetch modes so Chrome extension task creation and Agent Token management remain available while static crawling is selected. It includes a manual cleanup action for 7-day operational logs.

TanStack Query client defaults are in `src/lib/query-client.ts`: five-minute
query stale time, one query retry, no refetch on window focus, and no mutation
retry.

## Page Module Pattern

Page modules are organized by business domain:

- Keep route entry components at the module root, for example
  `pages/storage/tasks/StorageTaskListPage.tsx`.
- Put page-local presentational components in `components/`.
- Put page-local data and interaction hooks in `hooks/`.
- Put constants in `constants/` and pure helpers in `utils/`.
- Keep tests close to the module in `__tests__/` when the test is tightly
  coupled to page behavior.

Prefer extracting reusable table/list behavior to `src/components/` only after
more than one module needs it. `components/BaseListPage/` is the current shared
list-page abstraction.

## Styling

Global styles live in `src/styles/`. Component and page styles use CSS modules
with `.module.less`.

Theme state is applied through both Ant Design `ConfigProvider` tokens and
document-level variables:

- `data-theme` on `<html>` is used by global CSS.
- `--app-primary-color` is updated from `useThemeStore`.

## Testing

The scraping configuration page also manages Jellyfin connection, library refresh, and scheduled watch-state synchronization. Its API wrapper is in `src/api/jellyfin/`. The Jellyfin section also configures the opt-in cloud-folder deletion webhook; setup and safeguards are documented in [Jellyfin deletion webhook](../docs/verification/2026-12-23-jellyfin-delete-webhook.md).

Vitest runs in `jsdom` with setup from `tests/setup.ts`.

Run all tests:

```bash
npm test
```

Run focused tests by path:

```bash
npm test -- src/request/__tests__/transform.test.ts
npm test -- src/pages/storage/tasks/__tests__/storage-task-pages.test.tsx
```

Before shipping frontend changes, run at least:

```bash
npm run build
npm test
```

Configuration secret fields in storage and scraping use `SavedSecretInput`.
The eye control requests the persisted value through an authenticated, non-cacheable
API. Revealed values are separate from form edits, so viewing does not overwrite
configuration on save. Storage API Token, scraping API Key, MetaTube Token and
Jellyfin API Key support this. Agent tokens stored only as hashes cannot be recovered.


### 联动执行记录

刮削配置页的 `components/LinkageJobsCard.tsx` 展示持久化联动进度，使用 `api/scraping/linkage` 与 TanStack Query 每 5 秒刷新。手动 STRM 触发返回受理结果与 `job_id`，页面刷新对应联动查询。关联刮削任务的 `linkage_job_id` 用于引导用户回到联动记录统一重试，避免创建脱离联动的重复任务。


### 定时采集后续流程

定时任务抽屉保留多任务选择，`postprocess_config` 保存本批筛选规则与后续预设，包含 `max_actors`（留空为不限制）。后续流程按存储→STRM→刮削的依赖顺序选择。历史抽屉展示本批筛选统计，并提供持久化联动入口；不使用影片列表的分页结果作为批次输入。

## 色花堂模块

独立侧栏「色花堂 → 配置 / 操作历史」，路由 `/sehuatang/config`（`/sehuatang` 重定向）。
页面位于 `src/pages/sehuatang/config/`，接口位于 `src/api/sehuatang/accounts.ts`。
配置页管理账号密码/安全问题或 Cookie、每日访问与多板块首页随机回帖；运行记录使用账号记录抽屉。
后端须配置 `FORUM_CREDENTIAL_KEY`；未配置时仅展示提示，不启用任务。真实站点写入尚需验收，结果不明不会重发。

每日操作历史路由 `/sehuatang/history`，页面在 `src/pages/sehuatang/history/`，支持日期/账号/动作/结果筛选，保留已删除账号的脱敏历史。每周休息1–2天的稳定计划在后端保存；休息日只跳过回帖，每日访问照常执行，并记录回帖休息原因。

色花堂配置现为单账号页面：左侧分区表单、右侧登录/运行状态，不再提供账号列表或新增抽屉。首次保存创建配置，后续更新同一账号；表单由 AccountSettingsForm 管理，状态轮询不会覆盖未保存输入。后续色花堂爬虫可复用站点配置，本次未新增爬虫能力。

每日访问不提交旧签到表单，仅 GET 论坛和积分记录页；按北京时间当天的「积分规则 / 金钱 +1」核验奖励，未找到记录显示未确认。为兼容旧账号，API 与存储字段仍使用 `signin`，旧历史原始说明保持不变。
回复池默认值来自 `shared/sehuatang_reply_messages.json`，新账号预填六条可编辑短句，不自动启用回帖。旧账号保留原值；「添加默认回复」按需追加缺少的默认句子，不覆盖现有输入。Docker 前端构建阶段会复制该共享 JSON。

配置页状态卡提供「回帖」按钮，登录检测通过、账号和回帖已启用且有板块/回复池时可用。二次确认后进入现有执行队列，可绕过每周回帖休息日，但不绕过每日次数、回帖窗口、5 分钟操作间隔或服务端写入验收开关。连续点击复用待执行请求，结果不明须先核实；提示排队不代表发布成功。接口为 `POST /api/sehuatang/accounts/{id}/reply`，需要迁移 `20261218_0001`（动作表新增 `manual_requested`）。保存配置版本变化会取消未执行的手动请求，需要重新点击。
