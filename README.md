# 审计数据保留策略与归档服务

面向审计日志的保留期管理服务：在线数据保留 18 个月（可配置），超期数据按月
归档为压缩文件并沉淀到对象存储归档区，归档文件自带该月哈希链的首尾值与校验
报告，可在**不连接数据库**的情况下独立复算校验。归档完成后在线表按分区删除，
且只有归档任务角色可以执行删除。修改保留策略属于高危操作，必须两名不同的
管理员确认才生效。

## 核心设计

- **在线存储与分区**：审计表按 created_at 月度 RANGE 分区，归档一个整月后可
  直接 DETACH + DROP 该分区，避免逐行删除。分区名 `audit_log_YYYYMM`。
- **哈希链**：每条记录保存 `prev_hash` 与 `record_hash`；
  `record_hash = sha256(prev_hash + "\n" + canonical_json(payload))`。
  链首记录的 `prev_hash` 为固定创世值 `sha256("clawhunt-audit-genesis-v1")`。
  canonical_json 使用 sort_keys + 紧凑分隔符，保证重算稳定。
- **归档文件**：tar.gz 内含三个成员：
  - `manifest.json`：月份、条数、**first_hash / last_hash / first_prev_hash**、
    生成时间、校验结论、算法说明；
  - `records.jsonl`：当月全部记录（含 prev_hash / record_hash）；
  - `verification_report.json`：归档时算出的校验明细。
- **独立校验**：`verify_archive_bytes` 只读取归档自身字节，重算整条链；
  任何一条被篡改、重排或哈希被替换都会让结论变为失败，并给出不匹配明细。
- **权限**：仅 `archive_job` 角色持有 `audit.purge`；普通/审计/管理员均无删除
  权限，尝试删除返回 403。删除还要求该月已有归档记录。
- **双管理员确认**：`retention.request` 创建变更请求并生成一次性确认令牌；
  `retention.confirm` 需要两名不同管理员在同一有效期（默认 60 分钟）内确认。
  单次确认、同一人重复确认、错误令牌、拒绝、超时都不会改变生效策略。

## 目录结构

```
app/
  api.py                FastAPI 路由（写入/读取/归档/校验/删除/保留策略）
  config.py             全部配置从环境变量读取
  db.py                 引擎与会话
  permissions.py        角色与权限矩阵
  identity.py           X-Agent-Token 签名校验（HMAC，fail-closed）
  hashing.py            纯标准库哈希链原语（可离线运行）
  selfcheck.py          python -m app.selfcheck 离线自检
  schema.py             兼容垫片：create_schema() 直接跑 alembic upgrade head
  storage.py            归档对象存储（本地目录，可换对象存储）
  models/               audit_log / retention / archive 的 ORM 模型
  services/
    hash_chain.py       哈希链、归档打包、独立校验
    archive.py          按月归档任务
    purge.py            分区删除
    retention.py        双管理员确认工作流
    retention_policy.py 保留期计算
    periods.py          月度分区辅助
scripts/demo_ac.py      三条验收的端到端证据脚本
migrations/             Alembic 迁移链（0001 建全表，含分区父表，upgrade+downgrade）
alembic.ini            Alembic 配置（URL 从 DATABASE_URL 读取）
tests/                  76 个用例
```

## 数据库迁移（Alembic）

表结构由 Alembic 迁移链权威定义，集成方只需：

```
export DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:PORT/DBNAME
alembic upgrade head
```

- `migrations/versions/0001_initial_schema.py` 从零建出全部对象：`audit_log` 分区父表
  （复合主键 `(id, created_at)` + `PARTITION BY RANGE (created_at)` + 索引
  `ix_audit_log_chain_seq` / `ix_audit_log_org_created`），以及 `audit_archive`、
  `retention_policy`、`retention_change_request`、`retention_confirmation` 四张
  元数据表；`downgrade()` 按创建的反序整链删回。
- 测试夹具（`tests/conftest.py`）通过 `app.migrate.run_upgrade` 跑同一套迁移建表，
  不再使用 `Base.metadata.create_all`，因此 CI/集成与测试看到的是同一份 schema。
- `app/schema.py` 仅为兼容旧脚本保留：`create_schema()` 内部直接调用
  `alembic upgrade head`，行为与迁移链完全一致。

## 业务表统一字段

除按时间分区的 `audit_log` 外，四张元数据表统一携带业务字段：
`id`(UUID) / `org_id` / `site_id` / `created_at` / `created_by` / `updated_at` /
`deleted_at`（软删除）。`deleted_at` 为 NULL 表示存活；读路径通过
`app/services/soft_delete.py` 的 `live()` 谓词统一过滤，避免各处重复写条件。

## 调用方身份（签名令牌）

所有 HTTP 接口都不信任明文角色头。调用方必须携带 `X-Agent-Token`，取值格式：

```
<agent_id>.<role>.<ts>.<sig>
sig = hmac_sha256(AUDIT_TOKEN_SECRET, "<agent_id>|<role>|<ts>")   # 小写十六进制
```

- `ts` 为 Unix 秒级时间戳，超出 `AUDIT_TOKEN_TTL_SECONDS`（默认 300）即拒绝；
- `role` 必须在白名单（admin / archive_job / auditor / normal）内；
- 签名用 `hmac.compare_digest` 常量时间比较，角色只有在签名与时效都通过后才生效；
- 明文 `X-Role` 头一旦出现即返回 403，杜绝伪造提权；
- `AUDIT_TOKEN_SECRET` 只从环境变量读取，未配置时应用**启动即失败**（fail-closed），
  绝不退回信任明文头。

## 环境变量

| 变量 | 说明 | 默认 |
| --- | --- | --- |
| `DATABASE_URL` | PostgreSQL 连接串 | 无（必填） |
| `AUDIT_RETENTION_MONTHS` | 在线保留月数 | `18` |
| `ARCHIVE_STORAGE_ROOT` | 归档存储根目录 | `archive_store` |
| `ARCHIVE_BUCKET` | 归档区名称 | `audit-archive` |
| `ARCHIVE_COMPRESSION` | 压缩方式 | `gzip` |
| `REDIS_URL` | 预留缓存连接 | 空 |
| `AUDIT_TOKEN_SECRET` | 令牌签名密钥（必填） | 无（缺失则启动失败） |
| `AUDIT_TOKEN_TTL_SECONDS` | 令牌有效期（秒） | `300` |

## 本地运行与测试

```
pip install -r requirements.txt
# 准备一个可连接的 PostgreSQL，设置 DATABASE_URL 与 TEST_PG_HOST/TEST_PG_PORT
pytest -q              # 73 个用例
python -m app.selfcheck    # 离线自检：clean ok=True checked=2 / 篡改后 mismatches=1
python scripts/demo_ac.py   # 三条验收的实测输出
```

测试库名、归档目录均为临时资源，测试数据全部为虚构内容。

## 离线自检

`python -m app.selfcheck` 只用标准库、不连库不联网：构造两条记录跑整条哈希链，再篡改
一条做反向对照，输出 `clean: ok=True checked=2 mismatches=0` 与
`tampered: ok=False checked=2 mismatches=1`，最后打印 `SELFCHECK OK`。它把“归档文件
不连库也能独立复算校验”这一能力做成可离线复现的确定性证据。

## 安全约束

- 配置与连接串只从环境变量读取，不写入代码或归档正文；
- 归档文件只包含审计记录本身，不含任何凭据；
- 不引入向境外发送数据的第三方依赖。