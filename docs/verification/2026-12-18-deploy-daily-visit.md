# 2026-12-18 每日访问镜像部署记录

## 对象与输入

- 用户授权：镜像包已上传，更新现有部署；未重新构建、未重新上传。
- 服务器：`192.168.0.36`，Linux x86_64；部署目录 `/vol1/1000/docker/media-forge`。
- 输入：`media-forge-linux-amd64.tar`，721943552 bytes。
- 镜像包 SHA256：`636c2364b5bff33742b15f7ca4c878ab82be61ed00aa068e78c292727d8ca173`。
- 原镜像：`sha256:cd038bb9633ebf61da49c4c8ba2c04bb56f7dd5faaabe84c47fa7cdced447d56`。
- 新镜像：`sha256:d0b4fa85c9e39854dd627da7743d3600939ead3f3c16091d81d93f9fab515426`，linux/amd64。
- 数据库实际连接：192.168.0.36:54329 / mediaforge，用户 admin；备份容器 postgres18。

## 备份与执行

受限目录：`/vol1/1000/docker/media-forge/backups/20261218-215517/`，目录权限 700。
包含原 Compose、私有 `.env`、私有 container inspect、原镜像 ID、data 压缩备份、数据库 custom-format dump、迁移/启动/验证日志；不将秘密复制至本地文档。

原镜像已打标签 `media-forge:rollback-20261218-215517`。

| 操作 | 退出状态/结果 |
| --- | --- |
| 检查 docker ps / inspect / compose config、包 SHA256、数据库目标与磁盘空间 | 成功；更新前应用 healthy；可用空间 504G，data 142M |
| `docker exec media-forge sh -c 'cd /app/backend && PYTHONPATH=/app python -m alembic current'` | 0；20261202_0002 (head) |
| `docker compose stop media-forge` | 0 |
| `tar -czf backups/20261218-215517/data.tar.gz data`，随后 `tar -tzf ...` | 均 0；压缩包可列出 |
| `docker exec postgres18 pg_dump -U admin -d mediaforge -Fc`，输出至 mediaforge.dump | 0 |
| `docker exec -i postgres18 pg_restore -l`，输入 mediaforge.dump | 0；目录可读 |
| `docker load -i media-forge-linux-amd64.tar` | 0；加载预期 media-forge:amd64 |
| 新镜像离线 Python 检查每日访问实现与六条默认回复 JSON | 0 |
| `docker compose run --rm --no-deps media-forge sh -c 'cd /app/backend && PYTHONPATH=/app python -m alembic upgrade head && PYTHONPATH=/app python -m alembic current'` | 0；20261202_0002 (head)，无需新迁移 |
| `docker compose up -d --no-deps media-forge` | 0 |

备份 SHA256：
- data.tar.gz：11251324 bytes，`9a5c6b0c4b937b0aef1a262240b7479bc8e1acef1d29dcf2c6242f7d9ad4b5a4`。
- mediaforge.dump：39534597 bytes，`8872f9ca47ee65b3567e4a7a1f8359206988ae69dd8414e2a38221e26879f6f4`。

## 更新后验证

- container inspect：running / healthy，运行镜像为上述新镜像 ID。
- 原 Compose 与 `.env` 和备份逐字节比较一致，代理、NO_PROXY、数据/媒体挂载及密钥配置未覆盖。
- 容器内凭据密钥 Fernet 格式验证通过；未打印密钥。
- 从新容器使用配置的 SQLAlchemy 连接执行查询：数据库 mediaforge / 用户 admin，退出 0。
- `curl --max-time 15 -sS -o <private-response-file> -w '%{http_code}' http://127.0.0.1:18642/`：退出 0 / HTTP 200。
- 同方式检查 `/api/init/config`：退出 0 / HTTP 200。
- 启动日志 ERROR / CRITICAL / Traceback 行数 0。
- 容器内 site.py、parsers.py、weekly.py、schemas.py、默认回复 JSON 的 SHA256 与本地功能提交 d3a366e 一致。
- 运行镜像中的前端静态 JS 包含「每日访问」「添加默认回复」。
- 服务器备份目录保存 verification.json、running-feature-check.log 和完整私有迁移/启动日志。

未主动执行真实论坛访问领奖或回帖，不将容器健康/HTTP 200 视为实际到账验收。

## 恢复边界

旧镜像与完整备份已保留；本次未执行数据库恢复演练或回退。若需回退，先停应用并重新确认备份之后数据的影响；不能仅回退镜像就称数据库恢复完成。本次 Alembic 前后均为 20261202_0002。恢复现有私有配置时应直接使用服务器受限备份，禁止将其内容写进仓库。
