# 手动回帖镜像简易更新（2026-12-18）

用户明确要求不备份，本次未创建数据/数据库备份或 rollback 标签。使用服务器现有上传包，未构建或上传镜像，未覆盖 Compose、.env、代理与挂载。

- 服务器：192.168.0.36，部署目录 `/vol1/1000/docker/media-forge`。
- 输入：media-forge-linux-amd64.tar，721949184 bytes；SHA256 `f977f48f4820306d8a0a569fe682721c46e57064b72322765718f2bcdcbc3e40`。
- 旧镜像：`sha256:d0b4fa85c9e39854dd627da7743d3600939ead3f3c16091d81d93f9fab515426`，更新前 healthy。
- 加载镜像：`sha256:641f42264767a33606bd7e3e9e11cb796cf3ddca056be2a04e2df4bb568c5b53`，linux/amd64。
- 实际数据库：192.168.0.36:54329 / mediaforge / admin；无密码记录。

## 命令与实际结果

1. 检查上传包 SHA256、docker inspect、docker compose config、数据库连接目标、alembic current：成功；原 revision 20261202_0002 (head)。
2. `docker compose stop media-forge`：退出 0。
3. `docker load -i media-forge-linux-amd64.tar`：退出 0，镜像架构校验通过。
4. 新镜像隔离网络 Python 检查 queue_manual_reply、新迁移文件与前端确认回帖资源：退出 0。
5. `docker compose run --rm --no-deps media-forge sh -c 'cd /app/backend && PYTHONPATH=/app python -m alembic upgrade head && PYTHONPATH=/app python -m alembic current'`：退出 0，20261202_0002 → 20261218_0001 (head)。
6. `docker compose up -d --no-deps media-forge`：退出 0。
7. container inspect：running / healthy；Compose 与 .env 更新前后 SHA256 一致。
8. curl 首页与 /api/init/config：均退出 0 / HTTP 200。
9. 新容器 SQLAlchemy 连接实际数据库成功，information_schema 确认 sehuatang_actions.manual_requested 列存在；Fernet 密钥格式有效，未输出密钥。退出 0。
10. 启动日志 ERROR/CRITICAL/Traceback 行数 0。

原始日志在服务器 `update-logs/20261218-222041/`（受限目录），包含 migration.log、runtime-check.log、startup.private.log、verification.json；日志不等于数据备份。

未主动调用实际回帖接口，不将健康检查当作真实发帖验收。本次没有更新前的数据快照，未执行数据库回退或恢复；不得声称可以无损恢复更新前数据。
