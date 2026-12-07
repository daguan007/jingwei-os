# 方案 A：内容包导入与直传兼容方案

> **版本**：v0.1（CLI dry-run 已实施）　｜　**日期**：2026-12-05　｜　**状态**：v0.1 已交付  
> **适用范围**：主题库、研究报告、可见性策略的生产迁移与增量更新  
> **核心原则**：内容包可上传，运行态不可上传；dry-run 只读，apply 才写。

## 一、问题边界

当前系统已经具备文件系统层面的“直接上传”能力：

- 主题库目录放在 `<ARCHIVE_ROOT>/校史档案/<主题>/`；
- 研究报告放在 `<ARCHIVE_ROOT>/研究报告/<分类>/`；
- 系统通过目录扫描发现主题，通过数据库 mtime 变化使缓存失效；
- 主题内容通过定向同步进入事件库，报告内容通过报告刷新进入注册表。

因此，方案 A 不是为了解决“能不能上传”，而是为了解决：

1. 上传前能否知道会改什么；
2. 能否阻止误传 `events.sqlite3`、`.env`、用户、审计、日志等运行态文件；
3. 能否校验路径、schema、校验和、附件引用与稳定键；
4. 能否回滚；
5. 能否与原有直接上传方式长期共存。

## 二、目标与非目标

### 2.1 目标

- 建立版本化内容包协议；
- 提供 dry-run，只读展示生产差异；
- 支持同主题增量覆盖；
- 支持直接上传目录被方案 A 接管；
- 保持生产用户、审计、日志、反馈、安全配置不被内容迁移污染；
- 保持原文件系统上传路径继续可用。

### 2.2 非目标

- 不拆分 `events.sqlite3`；
- 不引入多数据库物理分库；
- 不引入领域服务化；
- 不把用户、审计、访问日志、反馈、LLM 配置纳入导入包；
- 不改变主题库 SQLite schema；
- 不改变现有目录结构与相对路径规则。

## 三、当前耦合关系

| 层次 | 当前位置 | 迁移策略 |
|---|---|---|
| 主题库源数据 | `<ARCHIVE_ROOT>/校史档案/<主题>/db、files、raw、export、manifest.json` | 内容包上传 |
| 事件派生库 | `events.sqlite3` 中的 events / occurrences / relations / source_state 等 | 同步重建，不作为内容包 |
| 研究报告源文件 | `<ARCHIVE_ROOT>/研究报告/<分类>/*.md/.html/.meta.json` 与附件 | 内容包上传 |
| 报告注册表 | `research_reports / versions / citations / artifacts` | 报告刷新重建 |
| 用户管理 | `users / revoked_tokens / role_assertions` | 生产本地管理 |
| 运维管理 | `audit_logs / resource_access_logs / feedback_*` | 生产本地保留 |
| 档案可见性 | `material_visibility / theme_visibility` | 策略包单独应用 |
| 报告可见性 | `research_categories / research_reports` 的 visibility | 策略包单独应用 |
| 模块可见性 | `feature_flags` | 策略包单独应用 |

## 四、方案 A 的实质提升

| 维度 | 当前直接上传 | 方案 A |
|---|---|---|
| 包边界 | 靠人工约定 | manifest 明确声明类型、范围、版本 |
| 路径安全 | 依赖操作者 | 禁止绝对路径、`..`、盘符、符号链接 |
| 禁止项 | 无强制 | 禁止 `events.sqlite3`、`.env`、用户、审计、日志 |
| 完整性 | 无校验 | 每文件 sha256 + manifest 校验和 |
| 现网影响 | 上传后才知道 | dry-run 先给 added/changed/orphaned |
| 回滚 | 靠手工备份 | 强制备份 + 回滚计划 |
| 审计 | 没有统一记录 | package_id、确认令牌、审计日志 |
| 同步编排 | 人工记得调用 | 包类型决定 sync/refresh/policy apply |
| 可见性 | 容易随库误覆盖 | 策略包独立，默认不覆盖 |
| 幂等 | 人工判断 | 同一 package_id 可重复 dry-run，apply 需令牌 |

一句话：**方案 A 提升的是迁移闭环，不是文件上传能力本身。**

## 五、包类型

| 类型 | 内容 | 是否允许 |
|---|---|---|
| `theme` | 单个主题库的 `db/`、`files/`、`raw/`、`export/`、`manifest.json` | 允许 |
| `report` | `研究报告/<分类>/` 下的 `.md/.html/.meta.json` 与附件 | 允许 |
| `policy` | 可见性、公开开关、排序策略 | 允许，但需显式确认 |
| `runtime` | 用户、审计、访问日志、反馈、安全配置、LLM 配置 | 禁止上传 |

禁止项必须进入硬校验：

```text
events.sqlite3
.env
users
audit_logs
resource_access_logs
feedback_*
security_settings
llm_settings
prompt_profiles
```

## 六、包结构

```text
package.zip
├── manifest.json
├── checksums.sha256
└── parts/
    ├── theme/<theme_slug>/
    │   ├── db/*.sqlite3
    │   ├── files/
    │   ├── raw/
    │   ├── export/
    │   └── manifest.json
    ├── report/<category>/
    │   ├── *.md
    │   ├── *.meta.json
    │   ├── *.html
    │   └── assets/
    └── policy/
        └── policy.json
```

## 七、manifest 最小协议

```json
{
  "schema_version": 1,
  "package_id": "theme-gdjys-20261205-a1b2c3d4",
  "kind": "theme",
  "mode": "overlay",
  "source_environment": "local",
  "target_environment": "production",
  "created_at": "2026-12-05T14:00:00",
  "target_scope": {
    "theme": "广东省职业技术教研室"
  },
  "entries": [
    {
      "path": "parts/theme/广东省职业技术教研室/db/gd_jys.sqlite3",
      "sha256": "...",
      "size": 123456,
      "action": "replace"
    }
  ],
  "apply_options": {
    "dry_run_default": true,
    "allow_official_switch": false,
    "allow_policy_override": false
  }
}
```

路径规则：

- 全部使用相对路径，使用 `/` 分隔；
- 禁止绝对路径、盘符、`..`、符号链接；
- 解包后必须落在暂存区，不能直接写入 `<ARCHIVE_ROOT>`；
- 每个文件必须有 sha256；
- 包内声明的 `theme_slug` / `category` 必须与目录名一致。

## 八、分类校验规则

### 8.1 theme 包

- 每个主题最多一个主 `*.sqlite3`；
- `announcements` 表结构必须匹配；
- `announcements_fts` 必须存在；
- `source_url` 非空且包内唯一；
- `content_sha256` 存在；
- `attachments.path` 只能指向本主题 `files/`；
- 包内 manifest 的 `stats.total` 与 DB 实际条数一致；
- 禁止携带 `events.sqlite3`。

### 8.2 report 包

- `.md` 必需；
- `.meta.json` 中 `version/status/changelog` 字段合法；
- `status` 仅允许 `draft/review/official/archived`；
- 默认不得切换 official；
- 引用必须按现有 `parse_citations()` 规则解析；
- 分类目录必须存在于 `RESEARCH_DIRS`；
- 附件路径必须在 `<ARCHIVE_ROOT>` 内。

### 8.3 policy 包

只允许：

```text
theme_visibility
material_visibility
research_category_visibility
research_report_visibility
feature_flags_visibility
category_sort_order
```

默认 merge，不 replace。生产未被包内明确列出的项保持不变。

`public` 开关变化必须列为 warning；`hidden → public` 必须列为 blocker 或需二次确认。

## 九、dry-run 流程

### 9.1 上传暂存

上传目标：

```text
<SYSTEM_ROOT>/data/import/staging/<package_id>/
```

此阶段只写暂存区，不写归档库、不写事件库。

### 9.2 包完整性校验

- 解析 manifest；
- 校验 `schema_version`；
- 校验 zip slip；
- 校验禁止路径；
- 校验 sha256；
- 校验文件大小和文件数上限。

失败则：

```text
status = blocked
```

不生成确认令牌。

### 9.3 包内业务校验

按 `theme/report/policy` 分流校验。

输出：

```json
{
  "name": "theme_db_schema",
  "status": "passed|warning|failed",
  "detail": "..."
}
```

### 9.4 现网只读比对

读取当前生产库，不写入：

- `source_themes`
- `source_state`
- `research_reports`
- `research_report_versions`
- `report_citations`
- `material_visibility`
- `theme_visibility`
- `feature_flags`

输出差异：

```json
{
  "theme": {
    "added": 0,
    "changed": 12,
    "orphan_candidates": 0,
    "file_changes": 9
  },
  "report": {
    "new_reports": 1,
    "new_versions": 1,
    "citation_changes": 8,
    "official_switch": false
  },
  "policy": {
    "changed_items": 3,
    "hidden_to_public": 0
  }
}
```

### 9.5 风险分级

| 级别 | 示例 |
|---|---|
| blocker | 校验和失败、绝对路径、禁止文件、DB schema 不匹配 |
| warning | 主题 `source_url` 变化、报告 version 变化、可见性变更 |
| info | 普通新增、普通正文变更 |

### 9.6 dry-run 报告

报告位置：

```text
<SYSTEM_ROOT>/data/import/reports/<package_id>.json
```

结构：

```json
{
  "package_id": "theme-gdjys-20261205-a1b2c3d4",
  "kind": "theme",
  "status": "passed_with_warnings",
  "blockers": [],
  "warnings": [],
  "checks": [],
  "diffs": {},
  "apply_plan": [],
  "rollback_plan": {},
  "confirm_token": "...",
  "expires_at": "..."
}
```

只有无 blocker 才生成 `confirm_token`。

## 十、apply 闸门

apply 必须同时满足：

1. `confirm=true`；
2. `confirm_token` 有效且未过期；
3. 包 sha256 与 dry-run 时一致；
4. 当前没有同步、摘要、导入任务在运行；
5. 已完成备份。

apply 顺序：

```text
备份 events.sqlite3
→ 备份受影响主题/报告目录
→ 暂存文件落地
→ 主题 sync
→ 报告 refresh
→ policy apply
→ health / counts / smoke test
→ 写审计
```

失败则按 `rollback_plan` 回滚。

## 十一、建议 API 与 CLI

### 11.1 API

```text
POST   /api/v1/admin/import/packages
GET    /api/v1/admin/import/packages/{id}/dry-run
POST   /api/v1/admin/import/packages/{id}/apply
GET    /api/v1/admin/import/packages/{id}/report
DELETE /api/v1/admin/import/packages/{id}
```

### 11.2 CLI

```bash
python scripts/import_package.py --dry-run package.zip
python scripts/import_package.py --apply <package_id> --token <confirm_token>
```

## 十二、与直接上传兼容

方案 A 必须兼容原文件系统直接上传。两条入口共存：

```text
直接上传 = legacy 模式
方案 A 包导入 = managed 模式
adopt = 把历史直接上传纳入管理
drift detection = 防止两条路径互相污染
```

### 12.1 三条路径

| 场景 | 行为 |
|---|---|
| 先直接上传，再改用方案 A | 用 adopt 模式扫描当前目录，生成 baseline manifest |
| 先方案 A，后人工直接上传 | dry-run 检测生产目录漂移，要求接受或重新 adopt |
| 持续直接上传，不采用方案 A | 允许，但标记为 unmanaged，不享受 dry-run/回滚/包级审计 |

### 12.2 导入状态

状态文件放在：

```text
<SYSTEM_ROOT>/data/import/state/
```

不写入主题目录，避免污染内容包。

## 十三、同主题增量

支持，但分两种口径。

### 13.1 覆盖式增量：推荐 v0.1

包内包含：

```text
完整最新主题 DB
+
新增/变化的文件
+
不删除旧文件
+
dry-run
+
定向 sync
```

要求：

- DB 必须完整可打开；
- `source_url` 必须稳定；
- 附件路径必须与 DB 引用一致；
- dry-run 报告孤儿附件风险；
- 默认不删除文件。

### 13.2 数据库真增量：延后到 v0.2

包内不传完整 DB，而传操作序列：

```json
{
  "kind": "theme",
  "mode": "delta",
  "operations": [
    {
      "op": "upsert_article",
      "source_url": "gdjys://leaders/B14",
      "content_sha256": "...",
      "content_html": "...",
      "content_text": "..."
    },
    {
      "op": "delete_article",
      "source_url": "gdjys://leaders/OLD"
    }
  ]
}
```

复杂度更高：需处理 FTS5 重建、附件引用、事务一致性与旧版本兼容。

## 十四、落地顺序

1. **v0.1**：协议文档、CLI dry-run、manifest/checksum 校验、差异报告；
2. **v0.2**：apply、确认令牌、备份回滚、审计；
3. **v0.3**：adopt 模式、drift detection；
4. **v1.0**：管理端上传页面与任务进度；
5. **后续**：真增量 delta 包。

## 【批判性分析】

直接上传不会消失。如果方案 A 要求“所有上传必须走包”，用户会绕开它继续手动拷贝，最终形成两套运维路径但没有统一状态。

如果完全允许直接写入且不做 drift 检测，包管理基线会失真，dry-run 的差异报告也不可信。

所以正确设计不是二选一，而是：

```text
直接上传 = 永远兼容
方案 A = 受管理增强
adopt = 把历史直接上传纳入管理
drift detection = 防止两条路径互相污染
```

## 【决策锁校验】

以下 9 条为方案 A 的决策锁：

1. 不修改现有主题库目录结构；
2. 不修改 SQLite schema；
3. 直接上传继续可用；
4. 方案 A apply 写入同一相对路径；
5. 同主题增量采用“完整 DB + 变化文件覆盖”；
6. 不自动删除旧文件；
7. 直接上传后产生漂移时，dry-run 必须提示；
8. policy 包独立于 content 包；
9. 用户、日志、审计、`.env` 永不入包。

## 十五、验收标准

- 新增主题包可在 dry-run 中显示 added 数量；
- 同主题覆盖包可在 dry-run 中显示 changed / orphaned；
- 报告包可显示 version、citation、official 变化；
- policy 包可显示 before/after；
- 禁止文件进入包时 dry-run 必须 blocked；
- apply 必须需要确认令牌；
- apply 失败可回滚；
- 直接上传后的目录可被 adopt；
- 所有路径均可解析到 `<ARCHIVE_ROOT>` 内的相对位置。

## 十六、v0.1 实施状态

- 已实现 `app/services/import_package.py` 与 `scripts/import_package.py --dry-run`。
- 已实现 manifest/checksums 校验、zip slip 与禁止项阻断、theme/report/policy 分类校验、现网只读差异报告。
- v0.1 不执行 apply、不生成确认令牌、不实现 adopt/drift；详见《方案A 导入CLI使用说明》。
- 验证：新增 7 项测试，全套 pytest **166 passed**。
