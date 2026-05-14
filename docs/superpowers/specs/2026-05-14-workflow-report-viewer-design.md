# Workflow Report Viewer Design

**Date:** 2026-05-14

## Goal

在当前项目内新增一个独立的本地静态查看器，用 HTML + CSS + JavaScript 解析本工具生成的 JSON 报告文件，提供更适合人工分析的界面，支持按仓库名、workflow、权限范围、风险原因、修复建议等维度进行筛选与浏览。

## Non-Goals

- 不引入 React、Vue、Svelte 或任何构建工具。
- 不依赖本地服务或后端 API。
- 不修改现有 JSON 报告结构。
- 不实现在线保存筛选条件或账户级持久化。
- 第一版不做复杂图表库、虚拟滚动、大数据量性能专门优化。

## Scope

本功能是当前仓库中的一个独立静态页面，而不是主 Python 脚本的一部分。它消费已经存在的 JSON 输出结果，不负责重新扫描 GitHub，不负责调用 `gh api`。

## Deliverable

新增一个独立页面文件，例如：

```text
viewer.html
```

页面可直接通过浏览器打开，用户手动选择一个 JSON 报告文件后，页面在本地完成解析和展示。

## User Experience

### Primary Use Case

用户已经运行过扫描脚本，拿到 `workflow-permission-report.json`，然后：

1. 打开 `viewer.html`
2. 选择本地 JSON 文件
3. 查看汇总卡片
4. 通过左侧筛选器快速定位高风险 workflow
5. 浏览每个 workflow 的权限声明范围、原因标签和修复建议
6. 可导出当前筛选后的结果子集为新的 JSON 文件

### Interaction Model

页面采用单页布局，主要分为四个区域：

1. 顶部工具条
2. 汇总指标区
3. 左侧筛选面板
4. 主内容结果区

默认主视图采用“按 workflow 平铺列表”，而不是先按仓库折叠分组。原因是：

- 当前核心任务是找问题，而不是浏览仓库树。
- workflow 粒度筛选更符合安全分析场景。
- 平铺列表更容易支持多维组合筛选。

## Layout Design

### Top Bar

顶部工具条包含：

- 页面标题
- 文件选择控件
- 当前已加载文件名
- 解析成功 / 失败提示
- “重置筛选”按钮
- “导出当前筛选结果 JSON”按钮

### Summary Cards

汇总卡片至少包含：

- 扫描仓库数
- 扫描 workflow 数
- 未显式声明 `permissions` 的 workflow 数
- 含写权限的 workflow 数
- 含未 pin 第三方 action 的 workflow 数
- 使用 `pull_request_target` 的 workflow 数

卡片应支持点击后联动筛选。例如点击“含写权限 workflow 数”后，自动切到“仅显示带写权限”的结果。

### Filter Panel

左侧筛选区需要支持以下维度：

- 仓库名关键字
- workflow 名关键字
- workflow 路径关键字
- 仓库状态
- 权限声明范围
  - `workflow-level`
  - `job-only`
  - `mixed`
  - `none`
- 是否缺少显式 `permissions`
- 是否包含写权限
- 是否存在未 pin SHA 的第三方 action
- 是否使用 `pull_request_target`
- 原因关键词
- 修复建议关键词

“原因关键词”不是直接绑定某个原始字段，而是匹配页面内部派生出的风险标签文本，例如：

- `未显式声明 permissions`
- `存在写权限: issues`
- `存在写权限: contents`
- `存在写权限: id-token`
- `第三方 Action 未固定 SHA`
- `使用 pull_request_target`
- `仅 workflow 顶层声明权限`
- `仅 job 级声明权限`
- `同时存在 workflow 顶层与 job 级权限`

### Results View

主内容区中的每个 workflow 卡片至少展示：

- 仓库名
- workflow 名称
- workflow 路径
- workflow 触发器
- 顶层权限
- job 权限
- 权限声明范围
- 显式声明权限的 job
- 写权限 scope
- 第三方 action 未 pin 列表
- 是否使用 `pull_request_target`
- 中文修复建议
- 英文修复建议（默认折叠或次级展示）

每个 workflow 卡片上还应显示风险标签，便于视觉扫描。

## Data Handling

### Input Format

查看器以当前工具输出的 JSON 为唯一输入，主要结构如下：

- `summary`
- `repositories[]`
  - `owner`
  - `repo`
  - `status`
  - `error`
  - `workflows[]`

### Flattening Strategy

页面在加载 JSON 后，需要先把嵌套结构拍平成 workflow 记录列表。每条记录应包含：

- 仓库级字段
  - `owner`
  - `repo`
  - `status`
  - `error`
- workflow 原始字段
  - `workflow_name`
  - `workflow_path`
  - `triggers`
  - `top_level_permissions`
  - `job_permissions`
  - `permission_declaration_scope`
  - `jobs_with_explicit_permissions`
  - `missing_permissions_declared`
  - `write_scopes`
  - `uses_pull_request_target`
  - `third_party_actions_not_pinned`
  - `remediation_suggestions_en`
  - `remediation_suggestions_zh`
  - `warnings`
- 派生字段
  - `reason_tags`
  - `searchable_text`
  - `has_write_scopes`
  - `has_unpinned_actions`

这样做的目的是让筛选、排序和导出都只在一个平铺数组上操作，避免在 UI 层反复遍历嵌套树。

### Derived Tags

查看器需要为每个 workflow 派生一组原因标签。第一版标签规则至少包括：

- 当 `missing_permissions_declared=true`
  - `未显式声明 permissions`
- 当 `permission_declaration_scope=workflow-level`
  - `仅 workflow 顶层声明权限`
- 当 `permission_declaration_scope=job-only`
  - `仅 job 级声明权限`
- 当 `permission_declaration_scope=mixed`
  - `顶层与 job 级同时声明权限`
- 对每个 `write_scopes` 值
  - `存在写权限: <scope>`
- 当 `third_party_actions_not_pinned` 非空
  - `第三方 Action 未固定 SHA`
- 当 `uses_pull_request_target=true`
  - `使用 pull_request_target`

## Export Behavior

查看器支持导出“当前筛选后的结果”。

导出格式仍然是 JSON，建议结构为：

```json
{
  "summary": {
    "filtered_workflow_count": 12,
    "filtered_repo_count": 5
  },
  "filters": {
    "...": "..."
  },
  "workflows": [
    {}
  ]
}
```

这里的导出结果不要求与原始扫描 JSON 结构完全一致；第一版更适合导出平铺结果，方便后续分析。

## UI Direction

页面应避免“普通后台表格”的无差别视觉风格。整体方向：

- 明亮背景
- 清晰分区
- 风险标签颜色明确，但不过度警报化
- 信息密度偏高，服务分析场景
- 卡片与侧边筛选区布局明确

由于是项目内分析工具，不追求品牌营销风格，但要比默认浏览器样式和原始 JSON 可读性高很多。

## Implementation Constraints

- 单文件实现，优先 `viewer.html`
- 原生 JavaScript
- 不依赖 npm、bun、pnpm、CDN 库
- 浏览器本地文件模式下可运行
- JSON 通过文件选择器读取

## Error Handling

页面需要处理以下情况：

- 未选择文件
- 文件不是合法 JSON
- JSON 结构不是当前工具预期格式
- 某些 workflow 字段缺失

错误提示应是明确的人类可读文案，而不是只输出异常堆栈。

## Testing Strategy

第一版不引入浏览器自动化测试，但需要：

- 在实现后用真实报告文件手动验证
- 至少验证：
  - `fluttercandies-top10` JSON
  - `fluttercandies-all` JSON
- 检查：
  - 文件能加载
  - 卡片统计正确
  - 多维筛选联动正常
  - 导出 JSON 正常

## Future Extensions

后续可扩展但不纳入本次范围的内容：

- 图表视图
- 按仓库分组视图切换
- URL 参数保存筛选状态
- 默认读取某个样例 JSON
- 与 Python 扫描器集成，扫描后自动打开查看器

## Resolved Decisions

本设计已明确以下决策：

- 采用项目内独立静态页面。
- 采用单文件、零依赖、原生 HTML/CSS/JS。
- 通过文件选择器加载 JSON。
- 主视图默认按 workflow 平铺展示。
- 页面支持按原因、仓库名、workflow、权限范围、修复建议等进行筛选。
