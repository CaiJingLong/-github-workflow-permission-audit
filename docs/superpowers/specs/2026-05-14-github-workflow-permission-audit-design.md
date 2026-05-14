# GitHub Workflow Permission Audit Design

**Date:** 2026-05-14

## Goal

构建一个独立的 Python 工具仓库，用配置文件定义要扫描的 GitHub 个人账号和组织，使用本机已登录的 `gh` CLI 访问 GitHub API，扫描默认分支上的 `.github/workflows/*.yml|*.yaml`，输出 workflow `permissions` 范围与相关供应链风险信息的 Markdown 报告和 JSON 明细。

## Non-Goals

- 不 clone 仓库，不做本地 git 镜像。
- 不扫描非默认分支。
- 不执行 workflow，不展开表达式求值。
- 不递归解析远端 reusable workflow 的实际内容。
- 第一版不做并发扫描、断点续跑、历史 diff、自动修复 PR。

## Repository Layout

工具放在当前工作目录下的新子目录 `github-workflow-permission-audit/` 中，并初始化为独立 git 仓库。

建议目录结构：

```text
github-workflow-permission-audit/
├── README.md
├── config.example.yaml
├── audit_workflows.py
├── tests/
│   └── test_audit_workflows.py
├── output/
└── docs/
    └── superpowers/
        └── specs/
            └── 2026-05-14-github-workflow-permission-audit-design.md
```

第一版优先采用单入口脚本配合纯函数的方式组织代码，避免为一个脚本型工具引入不必要的复杂结构。

## Diagrams

为便于在实施计划前明确扫描流程和职责分工，设计文档配套两张 SVG 图：

- 流程图：`docs/diagrams/workflow-audit-flow.svg`
  - 展示从读取配置、发现仓库、读取 workflow、解析权限、处理限流、输出报告的主流程。
- 泳道图：`docs/diagrams/workflow-audit-swimlane.svg`
  - 展示用户、Python 扫描器、`gh` CLI、GitHub API、报告输出之间的职责边界和调用顺序。

这两张图是对本文 `Technical Design` 的图形化补充，后续如果实现流程有调整，需要同步更新图和文档，避免设计与实现脱节。

## Functional Requirements

### Configuration

工具通过 YAML 配置文件运行，默认文件名为 `config.yaml`。配置至少包含：

- `owners`
  - 支持多个 owner。
  - 每个 owner 显式声明 `name` 和 `type`。
  - `type` 仅支持 `user` 或 `org`。
- `repo_filters`
  - `include` 仓库名称模式列表。
  - `exclude` 仓库名称模式列表。
  - 规则作用于仓库名，不包含 owner 前缀。
- `scan`
  - `include_archived`
  - `max_retries`
  - `retry_backoff_seconds`
  - `per_request_delay_seconds`
  - `detect_rate_limit`
- `report`
  - `output_dir`
  - `markdown_file`
  - `json_file`

推荐示例：

```yaml
owners:
  - name: "your-username"
    type: "user"
  - name: "your-org"
    type: "org"

repo_filters:
  include:
    - "*"
  exclude:
    - "demo-*"
    - "archive-*"

scan:
  include_archived: false
  max_retries: 5
  retry_backoff_seconds: 2
  per_request_delay_seconds: 0.2
  detect_rate_limit: true

report:
  output_dir: "output"
  markdown_file: "workflow-permission-report.md"
  json_file: "workflow-permission-report.json"
```

### Repository Discovery

工具需按配置顺序扫描所有 owner：

- `user` owner 使用 GitHub API 获取该用户名下仓库。
- `org` owner 使用 GitHub API 获取该组织名下仓库。
- 使用分页，每页尽量取最大值以减少请求次数。
- 默认跳过 archived 仓库，除非 `include_archived: true`。
- 仓库列表需按 include/exclude 规则过滤。

### Workflow Discovery

对每个目标仓库：

- 只读取默认分支。
- 访问 `.github/workflows` 目录。
- 如果目录不存在，记录为“无 workflow”，不视为错误。
- 仅处理扩展名为 `.yml` 和 `.yaml` 的文件。
- 读取每个 workflow 文件内容并在本地解析 YAML。

### Workflow Analysis

每个 workflow 至少分析以下内容：

- `name`
- `path`
- `on` 触发器
- 顶层 `permissions`
- 各 job 的 `permissions`
- 是否完全未声明 `permissions`
- 出现的所有 `write` scope
- 是否使用 `pull_request_target`
- `uses:` 引用的 action 列表
- 是否存在第三方 action 未 pin 到完整 commit SHA

权限字段以“事实报告”为主，不在第一版引入组织定制策略引擎。第一版的基础风险标记包括：

- `missing_permissions_declared`
- `write_scopes`
- `uses_pull_request_target`
- `third_party_actions_not_pinned`

### Reporting

工具必须同时输出三种结果：

1. 终端摘要
   - owner 数
   - 命中仓库数
   - 成功/失败仓库数
   - workflow 总数
   - 未声明权限的 workflow 数
   - 含写权限的 workflow 数
   - 限流等待次数与总等待时长

2. Markdown 报告
   - 扫描时间
   - 配置摘要
   - 总体统计表
   - 按仓库汇总表
   - 每个 workflow 的分析结果
   - 失败仓库及失败原因

3. JSON 明细
   - 面向后续自动化消费
   - 结构稳定，字段明确

## Technical Design

### Execution Model

第一版采用串行扫描。

原因：

- 总请求量可控。
- 更容易避免触发 rate limit。
- 实现简单，失败行为更稳定。

后续如果需要提升速度，可在统一 API 包装器稳定后增加可配置低并发，但不属于当前范围。

### GitHub API Access

所有 API 调用都必须通过 `gh api`，由 Python 统一封装，而不是在多个位置直接拼接 subprocess 调用。

统一 API 包装器需要负责：

- 运行 `gh api`
- 读取 stdout/stderr
- 处理非零退出码
- 支持分页
- 注入请求间隔
- 检测并处理 rate limit
- 执行指数退避重试

实现上建议调用 `gh api -i` 读取响应头和响应体，以便获得：

- `X-RateLimit-Remaining`
- `X-RateLimit-Reset`
- 可能出现的 secondary rate limit 提示

### Rate Limit and Retry Strategy

必须处理两类限流：

1. 主限流
   - 当 `X-RateLimit-Remaining` 为 `0` 时，根据 `X-RateLimit-Reset` 计算等待时间。
   - 到点后自动重试，不直接退出。

2. Secondary rate limit / abuse detection
   - 当 stderr 或响应体包含相关提示时，执行指数退避等待。
   - 默认退避间隔取自 `retry_backoff_seconds`，按重试次数递增。

额外要求：

- 记录等待次数和累计等待时长。
- 达到 `max_retries` 后，当前仓库或当前请求可失败，但全局扫描继续。

### Failure Isolation

以下情况都只应影响当前仓库，不应中断整体扫描：

- 仓库 API 访问失败
- `.github/workflows` 目录不存在
- workflow 文件读取失败
- YAML 语法错误
- permissions 结构不符合预期

对于失败项，需要在 JSON 和 Markdown 中记录：

- 仓库名
- workflow 路径（如果适用）
- 错误类型
- 错误信息

### Data Model

建议在脚本中使用明确的数据结构表达结果，例如 dataclass 或 TypedDict。至少应包含：

- OwnerConfig
- RepoRecord
- WorkflowRecord
- WorkflowFinding
- ScanSummary

JSON 输出中的单个 workflow 记录建议至少包含：

```json
{
  "owner": "example-org",
  "repo": "example-repo",
  "default_branch": "main",
  "workflow_path": ".github/workflows/ci.yaml",
  "workflow_name": "CI",
  "triggers": ["push", "pull_request"],
  "top_level_permissions": {"contents": "read"},
  "job_permissions": {
    "build": {"contents": "read"},
    "release": {"contents": "write", "packages": "write"}
  },
  "missing_permissions_declared": false,
  "write_scopes": ["contents", "packages"],
  "uses_pull_request_target": false,
  "actions": [
    "actions/checkout@v4",
    "third-party/action@v1"
  ],
  "third_party_actions_not_pinned": [
    "third-party/action@v1"
  ],
  "status": "ok",
  "warnings": [],
  "error": null
}
```

## Implementation Notes

### YAML Parsing

第一版使用 PyYAML。本地解析 workflow 内容即可，不需要 GitHub Actions 专用解析器。

需要兼容：

- `permissions: read-all`
- `permissions: write-all`
- `permissions: {}`
- `permissions` 为 map 结构
- 顶层与 job 级混合覆盖
- `on` 为字符串、列表、对象三种常见形态

### Action Pinning Heuristic

第一版只做简单且保守的判断：

- `uses: owner/repo@<40位SHA>` 视为已 pin。
- `actions/*` 和 `github/*` 仍照常记录，但是否视为第三方可通过 owner 判断。
- Docker 镜像或本地 action 路径不纳入“未 pin 第三方 action”。

### Request Minimization

为减少请求数：

- 仓库列表使用 `per_page=100`。
- workflow 目录不存在时停止该仓库后续请求。
- 只请求 workflow 文件，不请求其他目录内容。

## Testing Strategy

使用 `unittest`。

测试覆盖三大类：

1. 配置与过滤
   - owner 配置校验
   - include/exclude 匹配
   - archived 过滤

2. YAML 分析
   - 顶层 permissions
   - job permissions 覆盖
   - 未声明 permissions
   - `pull_request_target`
   - 第三方 action 未 pin 检测

3. API 与重试逻辑
   - 分页响应
   - 目录不存在
   - 主限流等待并重试成功
   - secondary rate limit 等待并重试成功
   - 单仓库失败但整体继续

测试中不真实调用 GitHub API，而是 mock `subprocess.run` 和 `time.sleep`。

## Delivery Criteria

当以下条件都满足时，该工具可视为第一版完成：

- 能从配置文件读取 owner 和过滤规则。
- 能通过 `gh api` 列出仓库并扫描默认分支 workflow。
- 能生成 Markdown 与 JSON 报告。
- 触发限流时会自动等待并重试，而不是直接退出。
- 部分仓库失败不影响整体完成。
- 单元测试覆盖核心逻辑并通过。

## Open Decisions Resolved

本设计已明确以下决策：

- 采用 `gh api + Python 编排 + 本地 YAML 解析`。
- 输出格式为 `Markdown 报告 + JSON 明细`，终端仅输出摘要。
- 只扫描默认分支。
- 配置模型为 `owners + include/exclude`。
- 在当前工作目录下创建独立子目录，并初始化为独立 git 仓库。
