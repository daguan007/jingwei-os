# 校史经纬（Jingwei）

把本地归档的校史原始资料，转化为**可检索、可关联、可复核、可研究**的证据链系统。

系统直接复用归档根目录（`<ARCHIVE_ROOT>`，默认本仓库目录的父目录）下各主题目录中的 SQLite 归档库，不改动原始归档数据；在其上重建事件、人物、关系、复核队列与研究报告。

## 核心原则

- **原始归档库只读**：各主题 `db/*.sqlite3` 以 `mode=ro&uri=true` 打开，业务代码拿不到写连接。
- **事件衍生库唯一可写**：`data/knowledge/events.sqlite3` 保存事件、人物、关系、复核、功能开关、研究报告与同步状态。
- **证据优先**：人物、时间、关联结论必须绑定 `evidence_quote` 与 `source_url`，可回链到归档原文。
- **增量可逆**：`source_state` 记录原文指纹，重复同步自动跳过；规则版本与批次可追溯。
- **安全默认**：未登录拒绝访问，正文与 Markdown 净化，附件路径白名单，关键操作写审计日志。

## 功能

| 模块 | 能力 |
|---|---|
| 资料检索 | 跨主题全文检索、附件浏览、单份材料四档可见性 |
| 事件与人物 | 事件时间轴、事件详情、人物索引与名册、同名不合并的时点信息 |
| 关系图谱 | 事件关联边、生成规则披露、辅助视图 |
| 研究报告 | 主题 / 版本 / 相关件 / 引述的结构化报告，分类与报告两级可见性 |
| 同步与复核 | 增量同步、对账、低置信证据复核队列 |
| 模型摘要 | 三种后端（进程内 Qwen、Ollama、DeepSeek）生成草稿摘要，逐条版本化 |
| 反馈 | 公众反馈提交（提交专用账号）、附件上传与预览 |
| 管理 | 功能开关、安全与反爬配置、用户与角色、访问日志、任务进度监控 |

## 技术栈

| 层 | 选型 |
|---|---|
| 后端 | Python 3.13、FastAPI、SQLAlchemy 2（async）、aiosqlite、Alembic、APScheduler、slowapi、nh3、python-jose |
| 前端 | React 18、Vite 5、TypeScript、MUI、Redux Toolkit、Axios、ECharts、three.js、react-markdown、DOMPurify、Zod |
| 存储 | 原始主题库 SQLite（只读）+ 事件库 SQLite（可写） |
| 模型 | 本地 Qwen2.5-0.5B-Instruct，或 Ollama / DeepSeek API |

## 目录结构

```text
system/
├── .env.example            # 配置模板（复制为 .env 后填写，.env 不入库）
├── backend/
│   ├── app/                # FastAPI 应用：api / services / repositories / domain / migrations
│   ├── scripts/            # 启动、初始化、抽取、抽检、摘要脚本
│   ├── tests/              # pytest 测试（全套，181 项）
│   ├── requirements/       # core.txt / dev.txt
│   └── alembic.ini
├── data/
│   ├── knowledge/          # events.sqlite3、备份、测试副本（运行时生成，不入库）
│   ├── exports/            # 同步与摘要产物（运行时生成）
│   └── logs/               # 运行日志
├── docs/                   # 使用手册、详细设计说明书、部署指南等
├── frontend/               # React 源码；构建产物输出到 dist/
└── models/                 # 本地模型权重（体积大，不入库）
```

归档数据不在本仓库内。默认布局为 `<ARCHIVE_ROOT>/校史档案/<主题>/db/*.sqlite3` 与 `<ARCHIVE_ROOT>/研究报告/`，其中 `<ARCHIVE_ROOT>` 默认为本仓库目录的父目录。服务器布局不同时，用 `.env` 的 `ARCHIVE_ROOT` 指定实际路径（`ARCHIVE_MYXB` 为历史兼容别名，两者同时存在时以 `ARCHIVE_ROOT` 为准）。

## 快速开始

前置：Python 3.13、Node.js 18+、已准备好的归档数据目录。

```bash
# 1. 后端依赖
cd system/backend
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements/core.txt -r requirements/dev.txt   # Linux: .venv/bin/python

# 2. 配置：复制模板，修改 JWT_SECRET 与 INITIAL_ADMIN_PASSWORD
cp ../.env.example ../.env

# 3. 初始化事件库并执行迁移，创建初始管理员
.venv/Scripts/python.exe scripts/init_db.py --admin-password '<强密码>'

# 4. 构建前端
cd ../frontend && npm install && npm run build

# 5. 启动（默认 127.0.0.1:8766，同时托管前端静态文件）
cd ../backend && .venv/Scripts/python.exe scripts/serve.py
```

访问 `http://127.0.0.1:8766/login`，健康检查 `http://127.0.0.1:8766/api/v1/health`。

修改 `.env` 后必须重启服务。未构建前端时访问 `/` 会跳转到 `/docs`（OpenAPI 文档）。

## 配置

复制 `.env.example` 为 `.env` 后按需修改，常用项：

| 变量 | 说明 |
|---|---|
| `ARCHIVE_ROOT` | 归档根目录锚点；留空则取 `system/` 的父目录（`ARCHIVE_MYXB` 为兼容别名） |
| `KNOWLEDGE_DB` | 事件库路径，默认 `data/knowledge/events.sqlite3` |
| `JWT_SECRET` | 令牌密钥，必须显式配置且不少于 32 字符 |
| `INITIAL_ADMIN_PASSWORD` | 初始管理员密码 |
| `APP_HOST` / `APP_PORT` | 监听地址与端口，默认 `127.0.0.1:8766` |
| `RESEARCH_DIRS` | 研究报告主题目录名，逗号分隔 |
| `ALLOWED_CLIENT_IPS` | 允许访问的 IP/CIDR，留空则不按 IP 过滤 |
| `FILE_SIGNATURE_TTL` | 附件签名 URL 有效期（秒） |

完整选项（含同步、安全、模型空闲卸载）见 `.env.example` 与 `docs/使用手册.md`。

## 常用命令

在 `system/backend` 下执行：

```bash
# 启动 / 测试
.venv/Scripts/python.exe scripts/serve.py
.venv/Scripts/python.exe -m pytest -q

# 事件抽取与抽检
.venv/Scripts/python.exe scripts/run_extraction.py --themes 校务公开 --limit 50
.venv/Scripts/python.exe scripts/p1_audit.py

# 批量摘要（可续跑）
.venv/Scripts/python.exe scripts/generate_all_summaries.py --dry-run --limit 5
.venv/Scripts/python.exe scripts/generate_all_summaries.py --limit 100
.venv/Scripts/python.exe scripts/generate_all_summaries.py          # 全量；中断后重跑自动续跑
```

另有 `scripts/generate_summaries_cli.py`，适合超长任务与细粒度筛选（按主题、模型、重生成策略）。参数详见 `docs/摘要生成脚本使用说明.md`。

## API

- `/api/v1/...`：认证、功能开关、资料、事件、人物、图谱、复核、同步、报告、模型摘要、安全配置、用户管理等。
- `/api/themes`、`/api/search` 等：browser 兼容端点，保留原有响应结构。
- 交互式文档：`/docs`；OpenAPI schema：`/openapi.json`。

## 数据与备份

| 位置 | 内容 | 可写 |
|---|---|---|
| `<ARCHIVE_ROOT>/校史档案/<主题>/db/*.sqlite3` | 原始归档主题库 | 只读 |
| `data/knowledge/events.sqlite3` | 事件衍生库 | 系统唯一可写库 |
| `data/exports/`、`data/logs/` | 同步与摘要产物、运行日志 | 运行时生成 |
| `models/` | 本地模型权重 | 静态资源，需自行准备 |

备份 `system/data/` 即可覆盖系统状态。对运行中的 `events.sqlite3`，使用 `sqlite3.Connection.backup()` 生成一致性快照，不要只复制单个文件而忽略 WAL/SHM。执行全量同步或大规模摘要前先备份事件库。

SQLite 为单写者模型：批量摘要、同步等长任务必须逐条提交，否则登录等写操作会因 `database is locked` 失败。

## 文档

- `docs/使用手册.md` / `.html`：安装、配置、界面、日常使用、API 速查
- `docs/详细设计说明书.md` / `.html`：架构、数据模型、接口契约与变更记录
- `docs/部署与启动指南.md` / `.html`：单进程 / 多线程 / 多 worker、后台常驻、反向代理
- `docs/摘要生成脚本使用说明.md` / `.html`：摘要任务参数与断点续跑

## 许可

未指定开源许可证。如需使用或二次分发，请先与项目维护者确认。
