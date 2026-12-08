# 数据库脚本（TiDB / MySQL）

本目录的三份脚本是三个业务库的**基线建库建表语句**，目标环境为 TiDB 7.x（默认端口 `4000`）或 MySQL 8.x：

| 脚本 | 数据库 | 归属服务 |
|---|---|---|
| [auth-schema.sql](auth-schema.sql) | `med_auth` | auth-service |
| [patient-schema.sql](patient-schema.sql) | `patient` | patient-service |
| [metric-report-schema.sql](metric-report-schema.sql) | `analysis` | metric-service |

## 使用方式

```bash
mysql -h 127.0.0.1 -P 4000 -u root -p < database/auth-schema.sql
mysql -h 127.0.0.1 -P 4000 -u root -p < database/patient-schema.sql
mysql -h 127.0.0.1 -P 4000 -u root -p < database/metric-report-schema.sql
```

- 脚本同时包含 `DROP DATABASE`/`DROP TABLE`，**仅用于本地开发与验收**；生产环境必须删除这些行，或改用带版本管理的迁移工具。
- 账号、端口、库名以 `.env.local` / 环境变量为准；默认库名与 `application.conf` 一致。
- 服务启动时的 `createMissingTablesAndColumns` 只补建缺失的表/列，不能替代本目录的结构审查与变更记录。

## 类型约定

这些约定保证脚本在 TiDB 与 MySQL 8 严格模式下都能执行，并避免服务启动后再次改写列定义：

- 不使用带默认值的 `TEXT`/`BLOB`/`JSON` 列（MySQL 8 严格模式不允许）。
- `status` 使用 `VARCHAR(20)`，不使用 `ENUM`：应用写入小写状态值（如 `active`、`uploaded`），`VARCHAR` 避免 ENUM 大小写归一化与新增取值限制。
- `blood_type`、`gender` 同样使用 `VARCHAR`，与 Exposed 表定义一致。
- 时间列使用 `DATETIME(6)`；`created_at`/`upload_time`/`created_at` 默认 `CURRENT_TIMESTAMP(6)`，`updated_at` 由应用维护，不使用 `ON UPDATE CURRENT_TIMESTAMP`。
- UUID 主键：历史业务表沿用 `CHAR(36)`，reference/research 表使用 `VARCHAR(36)`；两者都与当前服务兼容。

## metric 库的表范围

`metric-report-schema.sql` 除 `medical_images`、`analysis_results`、`reports` 外，还包含：

- 参考报告：`reference_reports`、`reference_report_approval_events`、`formal_report_links`
- 科研分割：`research_results`、`research_artifacts`、`research_association_events`（仅在 `METRIC_RESEARCH_SEGMENTATION_ENABLED=true` 时被使用，脚本默认一并创建）

## 验证记录

已在 TiDB 7.5.2 上验证：

1. 三份脚本可在空环境依次执行成功。
2. 用脚本建出的临时库启动 auth/patient/metric 服务，`/health` 均返回 200。
3. 服务启动前后对比 `information_schema.COLUMNS`，列名、类型、可空性、默认值无变化（即 Exposed 不会再改写脚本产物）。

已在线的旧库可能保留早期类型（例如 `patients.gender` 仍为 `ENUM`、部分时间列为 `DATETIME` 而非 `DATETIME(6)`）；这些差异不影响服务运行，按脚本重建后即为上述统一类型。
