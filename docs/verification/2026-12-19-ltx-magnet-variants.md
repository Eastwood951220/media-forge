# LTX 磁力类型与存储版本

- JavDB 原有类别解析保留 LTX 类别；按单条磁力名称/标签识别 LTX（忽略大小写），不将整部电影的所有磁力误标成 LTX。
- 电影筛选和计划后处理支持 `magnet_type=ltx`；普通破解筛选也包含 LTX。现有名称含 LTX 的磁力可直接筛选，不需要数据库迁移。
- 入库后缀为 `-LTX`（未识别到中文字幕）或 `-LTXC`（字幕标志、标签、LTXC 或既有 C/UC 标志）；仍保留多文件 CD 序号。下载后才发现 LTX 时同步调整目标目录，既有存储复制不跨 LTX 版本，存储扫描和索引支持新后缀。
- 不自动批量改名既有文件。

## 本地验证

- `python -m pytest backend/tests/test_storage_task_policies.py backend/tests/test_movie_magnet_type_filter.py backend/tests/test_storage_index_refresh.py backend/tests/test_schedule_postprocessing.py backend/tests/test_storage_worker_pipeline.py scraper/tests/test_javdb_parser_detail_title.py -q`：107 passed，2 个弃用警告，退出 0。
- `cd frontend && pnpm exec vitest run src/pages/content/movies/__tests__/movie-magnet-filter.test.ts`：3 passed，退出 0。
- `cd frontend && pnpm build`：退出 0，既有大 chunk 警告。
- PostgreSQL 查询构造通过编译测试；未连接生产数据库、未抓取在线页面、未执行真实下载/云存储写入或部署。
