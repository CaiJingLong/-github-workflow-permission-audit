# GitHub Workflow Permission Audit

[English](README.md) | 简体中文

这是一个用于审计 GitHub Actions workflow 权限范围和部分供应链风险信号的 Python 工具。它通过本机已登录的 `gh` CLI 访问 GitHub API，扫描目标仓库默认分支上的 `.github/workflows/*.yml` 和 `.yaml` 文件，并输出英文 Markdown、中文 Markdown 和 JSON 三种结果。

## 功能概览

- 扫描一个或多个 GitHub 个人账号或组织名下的仓库
- 支持通过 `include / exclude` 模式过滤仓库
- 分析 workflow 顶层 `permissions`
- 分析 job 级 `permissions`
- 明确区分权限声明范围：
  - `workflow-level`
  - `job-only`
  - `mixed`
  - `none`
- 列出具体是哪些 job 显式声明了权限
- 识别写权限 scope，例如：
  - `contents: write`
  - `issues: write`
  - `id-token: write`
- 识别部分供应链风险信号：
  - 未显式声明 `permissions`
  - 使用 `pull_request_target`
  - 第三方 Action 未固定到完整 commit SHA
- 自动处理 GitHub API 主限流和 secondary rate limit
- 输出中英文修复建议

## 运行要求

- Python 3.12+
- 已安装并登录的 `gh` CLI
- 可访问 GitHub API 的网络环境

## 安装

建议使用项目本地虚拟环境：

```bash
/opt/homebrew/bin/python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## 配置文件

先复制或参考 `config.example.yaml`，再按你的扫描目标修改：

```yaml
owners:
  - name: "your-username"
    type: "user"
  - name: "your-org"
    type: "org"

repo_filters:
  include:
    - "*"
  exclude: []

scan:
  include_archived: false
  max_retries: 5
  retry_backoff_seconds: 2
  per_request_delay_seconds: 0.2
  detect_rate_limit: true

report:
  output_dir: "output"
  markdown_file: "workflow-permission-report.md"
  markdown_file_zh: "workflow-permission-report.zh.md"
  json_file: "workflow-permission-report.json"
```

### 配置说明

- `owners`
  - 目标 owner 列表
  - `type` 只能是 `user` 或 `org`
- `repo_filters.include`
  - 仓库名匹配模式，定义扫描范围
- `repo_filters.exclude`
  - 在 include 命中后再排除的仓库模式
- `scan.include_archived`
  - 是否扫描 archived 仓库，默认 `false`
- `scan.detect_rate_limit`
  - 是否在限流时自动等待并重试
- `report.*`
  - 控制输出目录、英文报告、中文报告和 JSON 文件名

## 使用方式

```bash
.venv/bin/python audit_workflows.py --config config.yaml
```

仓库中已有一些可直接参考的配置：

- `config.example.yaml`
- `config.smoke.yaml`
- `config.fluttercandies-top10.yaml`
- `config.fluttercandies-all.yaml`

## 输出内容

每次扫描会输出三类文件：

1. 英文 Markdown 报告
2. 中文 Markdown 报告
3. JSON 明细报告

其中 JSON 明细会包含每个 workflow 的关键字段，例如：

- `top_level_permissions`
- `job_permissions`
- `permission_declaration_scope`
- `jobs_with_explicit_permissions`
- `missing_permissions_declared`
- `write_scopes`
- `third_party_actions_not_pinned`
- `remediation_suggestions_en`
- `remediation_suggestions_zh`

## 查看器

可直接在浏览器中打开 `viewer.html`，本地解析并查看生成的 JSON 报告。

查看器支持：

- 通过浏览器文件选择器加载 JSON 报告
- 将仓库级嵌套数据拍平成 workflow 级记录
- 展示关键汇总卡片
- 按以下维度筛选：
  - 仓库名
  - workflow 名
  - workflow 路径
  - 权限声明范围
  - 是否缺少显式 `permissions`
  - 是否存在写权限
  - 是否有未固定 SHA 的第三方 Action
  - 是否使用 `pull_request_target`
  - 原因关键词
  - 修复建议关键词
- 展示中英文修复建议
- 导出当前筛选后的 workflow 子集 JSON

推荐加载这些真实报告进行查看：

- `output/fluttercandies-top10/workflow-permission-report.json`
- `output/fluttercandies-all/workflow-permission-report.json`

### 发布到 GitHub Pages

仓库中提供了 `deploy_pages.sh`，用于把当前工作区里的 `viewer.html` 发布到 `gh-pages` 分支：

```bash
sh deploy_pages.sh
```

默认推送到：

```text
https://github.com/CaiJingLong/-github-workflow-permission-audit.git
```

也可以手动覆盖远端地址：

```bash
sh deploy_pages.sh https://github.com/<owner>/<repo>.git
```

## 权限结果如何理解

工具会把权限声明范围细化为四类：

- `workflow-level`
  - 只在 workflow 顶层声明了权限
- `job-only`
  - 只在一个或多个 job 上声明了权限
- `mixed`
  - workflow 顶层和 job 上都声明了权限
- `none`
  - 完全没有显式声明 `permissions`

同时会额外输出：

- `Jobs with explicit permissions`
  - 具体哪些 job 声明了权限
- `write_scopes`
  - 哪些 scope 出现了写权限
- 修复建议
  - 英文和中文各一份

## 当前版本会检查什么

当前版本是静态扫描，重点关注：

- 默认分支上的 workflow 文件发现
- `permissions` 结构提取
- job 级权限覆盖情况
- `uses:` 的第三方 Action 固定方式
- `pull_request_target`
- 基于这些事实生成修复建议

## 当前版本不做什么

- 不 clone 仓库
- 不递归展开 reusable workflow
- 不执行 GitHub Actions 表达式
- 不自动修改仓库文件
- 不自动创建 PR
- 不做历史扫描 diff

## 适用场景

这个工具适合：

- 组织级 workflow 权限普查
- 供应链投毒风险初筛
- PR 前的权限治理基线整理
- 后续接入自定义策略引擎或内部安全平台

## License

MIT
