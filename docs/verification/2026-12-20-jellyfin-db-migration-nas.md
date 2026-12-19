# NAS Jellyfin 影视库数据库单独迁移

- 用户要求先迁移 NAS PostgreSQL 数据库，不更新应用镜像。
- 目标：192.168.0.36，PostgreSQL 容器 `postgres18`，数据库 `mediaforge`，PostgreSQL 18.4。迁移前实际版本 `20261220_0001`，应用健康，连接目标核实一致。
- 停止应用后备份并校验通过。容器停止时退出码 137（停止超时后被终止），数据库容器持续运行。
- 备份目录：`/vol1/1000/docker/media-forge/backups/db-only-jellyfin-20261220-011214/`，权限 0700。含 Compose、容器 inspect、镜像 ID、数据库 custom dump、data archive、迁移 SQL、校验和及日志。数据库 dump 39 MB，`pg_restore -l` 可读（505 行）；data archive 11 MB，`tar -tzf` 可读。
- 使用提交 `4ea3119` 的 Alembic 离线 SQL（`alembic upgrade 20261220_0001:20261220_0002 --sql`），添加事务内版本守卫、锁及超时。远端 `docker exec -i postgres18 psql -X -U admin -d mediaforge -v ON_ERROR_STOP=1` 执行退出 0，事务 COMMIT，版本更新 1 行。
- 迁移后版本 `20261220_0002`。已核实 movies 的 jellyfin_library_id VARCHAR(100) NULL、jellyfin_library_name TEXT NULL 及索引 ix_movies_jellyfin_library_id。
- 原容器通过 `docker compose start media-forge` 恢复，镜像 ID 不变（`sha256:641f42264767a33606bd7e3e9e11cb796cf3ddca056be2a04e2df4bb568c5b53`）。容器 healthy，日志确认 PostgreSQL connected 和 Application startup complete，首页与 /api/init/config 均 HTTP 200。
- 未加载或更新应用镜像，未修改 Compose，未触发 Jellyfin 刷新或观看状态同步。

## 备份 SHA256

- mediaforge.dump：`3767e734640db4ab7c45709379403c1a567807c5859f4ead2f7cec425ce9b70e`
- data.tar.gz：`64b5385352a5e0d4f2c81fd85b78f3eb4efe268105bf6a86b63f9a17de755813`
- migration.sql：`3aea600976afd0f317d0e24e7b8565185e307271fffe771e5a3a1efea12efc59`

如需数据库回退，须确认备份之后的数据变化及恢复影响；本次未执行回退。
