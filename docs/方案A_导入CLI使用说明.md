# 方案 A 导入 CLI 使用说明（v0.1）

> **版本**：v0.1（仅 dry-run）　｜　**日期**：2026-12-05　｜　**适用脚本**：`scripts/import_package.py`

## 1. 当前能力

v0.1 只做两件事：

1. 校验内容包结构、manifest、checksums 与禁止项；
2. 对当前生产环境做只读差异比对，输出 dry-run 报告。

当前不支持：

```text
apply
确认令牌
备份回滚执行
adopt 接管
drift 状态管理
管理端上传页面
```

这些能力属于 v0.2 / v0.3。

## 2. 命令

```bash
cd <SYSTEM_ROOT>/backend
.venv/Scripts/python.exe scripts/import_package.py --dry-run <package.zip>
```

Linux / Ubuntu：

```bash
cd <SYSTEM_ROOT>/backend
.venv/bin/python scripts/import_package.py --dry-run <package.zip>
```

返回码：

| 返回码 | 含义 |
|---:|---|
| 0 | 无 blocker，dry-run 通过 |
| 2 | 存在 blocker，或包无法打开 |
| 1 | 未预期的脚本异常 |

## 3. 包结构

```text
package.zip
├── manifest.json
├── checksums.sha256
└── parts/
    ├── theme/<theme_slug>/
    ├── report/<category>/
    └── policy/policy.json
```

`manifest.json` 与 `checksums.sha256` 必须在包根。

`checksums.sha256` 每行格式：

```text
<64位sha256>  parts/theme/<主题>/db/gd_xxx.sqlite3
```

## 4. 输出

CLI 在标准输出打印完整 JSON 报告，同时在：

```text
<SYSTEM_ROOT>/data/import/reports/<package_id>.json
```

保存同一份报告。

解包暂存区：

```text
<SYSTEM_ROOT>/data/import/staging/<package_id>/
```

dry-run 只写暂存区与报告目录，不写：

```text
<ARCHIVE_ROOT>/校史档案
<ARCHIVE_ROOT>/研究报告
<SYSTEM_ROOT>/data/knowledge/events.sqlite3
```

## 5. 报告状态

| status | 含义 |
|---|---|
| `passed` | 无 blocker、无 warning |
| `passed_with_warnings` | 可继续，但需人工确认 warning |
| `blocked` | 存在阻断项，禁止进入 apply |

v0.1 的 `confirm_token` 固定为 `null`，因为 apply 尚未实现。

## 6. 三类包要点

### theme 包

- `parts/theme/<主题>/db/` 下最多一个主 sqlite3；
- 必须存在 `announcements` 与 `announcements_fts`；
- `source_url` 非空且唯一；
- `content_sha256` 必须是 64 位 hex；
- 附件路径必须是相对路径，且文件存在于包内。

报告差异：

```json
{
  "added": 1,
  "changed": 2,
  "orphaned_candidates": 0,
  "unchanged": 9,
  "sync_state": {
    "added": 1,
    "changed": 2,
    "orphaned_candidates": 0
  }
}
```

### report 包

- 分类必须在 `RESEARCH_DIRS`；
- 每个 `.md` 建议配套 `.meta.json`；
- `status` 仅允许 `draft/review/official/archived`；
- 新版本标记 official 会给出 warning；
- 切换已有 official 且 `allow_official_switch=false` 会阻断。

### policy 包

仅允许字段：

```text
theme_visibility
material_visibility
research_category_visibility
research_report_visibility
feature_flags_visibility
category_sort_order
```

`hidden/private → public` 会产生 warning，必须人工确认。

## 7. 禁止项

发现以下文件或路径会直接阻断：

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
prompt_profile_rules
parts/runtime/
```

## 8. 示例

```bash
.venv/Scripts/python.exe scripts/import_package.py --dry-run ./theme-gdjys-20261205.zip
```

输出片段：

```json
{
  "package_id": "theme-gdjys-20261205",
  "kind": "theme",
  "status": "passed_with_warnings",
  "warnings": ["主题尚未注册；apply 后需先注册并启用"],
  "diffs": {
    "theme": {
      "added": 3,
      "changed": 12,
      "orphaned_candidates": 0,
      "unchanged": 79
    }
  },
  "confirm_token": null
}
```

## 9. 已知限制

- 不会执行 apply；
- 不生成确认令牌；
- 不写入 adopt / drift 状态；
- 主题真增量 delta 包不支持；
- 报告 slug 冲突不模拟 refresh 的目录前缀规避逻辑，仅按 Markdown 文件名计算基础 slug。

## 10. 测试

```bash
.venv/Scripts/python.exe -m pytest -q tests/test_import_package.py
```
