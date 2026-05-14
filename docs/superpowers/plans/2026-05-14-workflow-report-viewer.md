# Workflow Report Viewer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为当前项目新增一个零依赖的本地静态 HTML 查看器，支持导入 JSON 报告文件，展示汇总指标、workflow 列表、风险原因标签和修复建议，并支持多维筛选与导出当前筛选结果。

**Architecture:** 使用单文件 `viewer.html` 承载 HTML、CSS 和 JavaScript。页面通过文件选择器读取本地 JSON，先把仓库嵌套结构拍平成 workflow 记录数组，再基于派生字段和筛选状态驱动 UI 渲染。测试不引入浏览器自动化，而是对数据转换和筛选逻辑提取成 Python 侧可对照的纯函数契约，并在实现完成后用真实 JSON 手动验证页面行为。

**Tech Stack:** 原生 HTML、原生 CSS、原生 JavaScript、Python 3.12、unittest

---

### Task 1: Add Viewer Scaffold And Discovery Documentation

**Files:**
- Create: `viewer.html`
- Modify: `README.md`
- Modify: `README.zh-CN.md`
- Modify: `tests/test_audit_workflows.py`

- [ ] **Step 1: Write the failing scaffold test**

Append to `tests/test_audit_workflows.py`:

```python
class ViewerScaffoldTest(unittest.TestCase):
    def test_viewer_html_exists(self) -> None:
        self.assertTrue((ROOT / "viewer.html").exists())
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
rtk .venv/bin/python -m unittest tests/test_audit_workflows.py -v
```

Expected: FAIL because `viewer.html` does not exist.

- [ ] **Step 3: Write minimal scaffold**

Create `viewer.html`:

```html
<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Workflow Report Viewer</title>
  </head>
  <body>
    <h1>Workflow Report Viewer</h1>
    <p>Load a workflow permission report JSON file to inspect findings.</p>
  </body>
</html>
```

Update `README.md`:

```md
## Viewer

Open `viewer.html` in a browser to inspect a generated JSON report locally.
```

Update `README.zh-CN.md`:

```md
## 查看器

可直接在浏览器中打开 `viewer.html`，本地解析并查看生成的 JSON 报告。
```

- [ ] **Step 4: Run test to verify it passes**

Run:

```bash
rtk .venv/bin/python -m unittest tests/test_audit_workflows.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
rtk git add viewer.html README.md README.zh-CN.md tests/test_audit_workflows.py
rtk git commit -m "feat: scaffold workflow report viewer"
```

### Task 2: Add Viewer Data Flattening And Risk Tag Contract

**Files:**
- Modify: `viewer.html`
- Modify: `tests/test_audit_workflows.py`

- [ ] **Step 1: Write the failing contract tests**

Append to `tests/test_audit_workflows.py`:

```python
from audit_workflows import build_json_report


class ViewerDataContractTest(unittest.TestCase):
    def test_json_report_contains_fields_required_by_viewer(self) -> None:
        finding = analyze_workflow(
            ".github/workflows/demo.yml",
            """name: Demo
jobs:
  label:
    permissions:
      issues: write
    steps:
      - uses: vendor/action@v1
""",
        )
        summary = ScanSummary(
            owner_count=1,
            repo_count=1,
            repo_success_count=1,
            repo_error_count=0,
            workflow_count=1,
            missing_permissions_count=0,
            write_permission_workflow_count=1,
            wait_events=0,
            wait_seconds=0.0,
        )
        payload = build_json_report([RepoScanResult("org", "repo", "ok", [finding])], summary)
        workflow = payload["repositories"][0]["workflows"][0]

        self.assertIn("permission_declaration_scope", workflow)
        self.assertIn("jobs_with_explicit_permissions", workflow)
        self.assertIn("remediation_suggestions_en", workflow)
        self.assertIn("remediation_suggestions_zh", workflow)
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
rtk .venv/bin/python -m unittest tests/test_audit_workflows.py -v
```

Expected: FAIL if viewer-required fields are missing.

- [ ] **Step 3: Write minimal viewer data logic**

Add to `viewer.html` inside a `<script>` block:

```html
<script>
  function buildReasonTags(workflow) {
    const tags = [];
    if (workflow.missing_permissions_declared) {
      tags.push("未显式声明 permissions");
    }
    if (workflow.permission_declaration_scope === "workflow-level") {
      tags.push("仅 workflow 顶层声明权限");
    }
    if (workflow.permission_declaration_scope === "job-only") {
      tags.push("仅 job 级声明权限");
    }
    if (workflow.permission_declaration_scope === "mixed") {
      tags.push("顶层与 job 级同时声明权限");
    }
    for (const scope of workflow.write_scopes || []) {
      tags.push(`存在写权限: ${scope}`);
    }
    if ((workflow.third_party_actions_not_pinned || []).length > 0) {
      tags.push("第三方 Action 未固定 SHA");
    }
    if (workflow.uses_pull_request_target) {
      tags.push("使用 pull_request_target");
    }
    return tags;
  }

  function flattenReport(data) {
    const workflows = [];
    for (const repo of data.repositories || []) {
      for (const workflow of repo.workflows || []) {
        workflows.push({
          owner: repo.owner,
          repo: repo.repo,
          status: repo.status,
          repoError: repo.error,
          ...workflow,
          has_write_scopes: (workflow.write_scopes || []).length > 0,
          has_unpinned_actions: (workflow.third_party_actions_not_pinned || []).length > 0,
          reason_tags: buildReasonTags(workflow),
        });
      }
    }
    return workflows;
  }
</script>
```

- [ ] **Step 4: Run test to verify it passes**

Run:

```bash
rtk .venv/bin/python -m unittest tests/test_audit_workflows.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
rtk git add viewer.html tests/test_audit_workflows.py
rtk git commit -m "feat: add viewer data flattening contract"
```

### Task 3: Build Viewer Layout And File Loading Flow

**Files:**
- Modify: `viewer.html`

- [ ] **Step 1: Add the static layout skeleton**

Implement a single-page layout in `viewer.html` with:

```html
<body>
  <div class="app">
    <header class="topbar">
      <div>
        <h1>Workflow Report Viewer</h1>
        <p>Load a JSON report and inspect workflows, permissions, and remediation guidance.</p>
      </div>
      <div class="actions">
        <label class="file-button">
          <input id="fileInput" type="file" accept=".json,application/json" />
          <span>Open JSON Report</span>
        </label>
        <button id="resetFiltersButton" type="button">Reset Filters</button>
        <button id="exportButton" type="button" disabled>Export Filtered JSON</button>
      </div>
    </header>

    <section id="statusBanner" class="status-banner">No file loaded.</section>

    <section id="summaryGrid" class="summary-grid"></section>

    <main class="layout">
      <aside class="sidebar">
        <div id="filterPanel"></div>
      </aside>
      <section class="content">
        <div id="resultMeta"></div>
        <div id="resultList" class="result-list"></div>
      </section>
    </main>
  </div>
</body>
```

- [ ] **Step 2: Add file parsing flow**

Implement file loading logic:

```html
<script>
  const state = {
    report: null,
    workflows: [],
    filteredWorkflows: [],
    fileName: "",
  };

  async function handleFileSelection(event) {
    const file = event.target.files?.[0];
    if (!file) {
      return;
    }
    state.fileName = file.name;
    try {
      const text = await file.text();
      const parsed = JSON.parse(text);
      if (!Array.isArray(parsed.repositories)) {
        throw new Error("Invalid report format: missing repositories array.");
      }
      state.report = parsed;
      state.workflows = flattenReport(parsed);
      state.filteredWorkflows = [...state.workflows];
      renderStatus(`Loaded ${file.name}`);
      renderSummary();
      renderFilters();
      renderResults();
      document.getElementById("exportButton").disabled = false;
    } catch (error) {
      renderStatus(`Failed to parse file: ${error.message}`, true);
    }
  }

  document.getElementById("fileInput").addEventListener("change", handleFileSelection);
</script>
```

- [ ] **Step 3: Add base CSS**

Add a CSS block that defines:

- warm light background
- fixed visual hierarchy
- sidebar + content split
- summary cards
- risk tag chips
- workflow cards

Use CSS variables rather than scattered colors.

- [ ] **Step 4: Manual smoke verify layout loads**

Run:

```bash
open viewer.html
```

Expected: Page opens, shows title, file picker, sidebar area, summary area, and result list container without script errors.

- [ ] **Step 5: Commit**

```bash
rtk git add viewer.html
rtk git commit -m "feat: add viewer layout and file loading"
```

### Task 4: Add Filters, Summary Cards, And Result Rendering

**Files:**
- Modify: `viewer.html`

- [ ] **Step 1: Render summary cards**

Implement:

```html
<script>
  function renderSummary() {
    const workflows = state.filteredWorkflows;
    const cards = [
      ["Filtered Workflows", workflows.length],
      ["Filtered Repositories", new Set(workflows.map((item) => `${item.owner}/${item.repo}`)).size],
      ["Missing Permissions", workflows.filter((item) => item.missing_permissions_declared).length],
      ["Write Scopes", workflows.filter((item) => item.has_write_scopes).length],
      ["Unpinned Actions", workflows.filter((item) => item.has_unpinned_actions).length],
      ["pull_request_target", workflows.filter((item) => item.uses_pull_request_target).length],
    ];
    document.getElementById("summaryGrid").innerHTML = cards
      .map(([label, value]) => `<button class="summary-card" type="button"><strong>${value}</strong><span>${label}</span></button>`)
      .join("");
  }
</script>
```

- [ ] **Step 2: Render filter controls**

Implement controls for:

- repo keyword
- workflow keyword
- path keyword
- declaration scope
- missing permissions
- has write scopes
- has unpinned actions
- uses pull_request_target
- reason keyword
- remediation keyword

Represent them in a single `filters` state object and re-run `applyFilters()` on change.

- [ ] **Step 3: Implement filtering**

Implement:

```html
<script>
  const filters = {
    repoKeyword: "",
    workflowKeyword: "",
    pathKeyword: "",
    declarationScope: "",
    missingPermissions: "",
    hasWriteScopes: "",
    hasUnpinnedActions: "",
    usesPullRequestTarget: "",
    reasonKeyword: "",
    remediationKeyword: "",
  };

  function applyFilters() {
    state.filteredWorkflows = state.workflows.filter((item) => {
      const reasonText = item.reason_tags.join(" ").toLowerCase();
      const remediationText = [
        ...(item.remediation_suggestions_zh || []),
        ...(item.remediation_suggestions_en || []),
      ].join(" ").toLowerCase();

      return (
        item.repo.toLowerCase().includes(filters.repoKeyword) &&
        item.workflow_name.toLowerCase().includes(filters.workflowKeyword) &&
        item.workflow_path.toLowerCase().includes(filters.pathKeyword) &&
        (!filters.declarationScope || item.permission_declaration_scope === filters.declarationScope) &&
        (!filters.missingPermissions || String(item.missing_permissions_declared) === filters.missingPermissions) &&
        (!filters.hasWriteScopes || String(item.has_write_scopes) === filters.hasWriteScopes) &&
        (!filters.hasUnpinnedActions || String(item.has_unpinned_actions) === filters.hasUnpinnedActions) &&
        (!filters.usesPullRequestTarget || String(item.uses_pull_request_target) === filters.usesPullRequestTarget) &&
        reasonText.includes(filters.reasonKeyword) &&
        remediationText.includes(filters.remediationKeyword)
      );
    });
    renderSummary();
    renderResults();
  }
</script>
```

- [ ] **Step 4: Render workflow cards**

Each card should show:

- repo
- workflow name
- path
- triggers
- declaration scope
- jobs with explicit permissions
- top-level permissions
- job permissions
- write scopes
- reason tags
- Chinese remediation suggestions
- English remediation suggestions in a collapsible area

- [ ] **Step 5: Manual verify with real JSON**

Open `viewer.html`, load:

- `output/fluttercandies-top10/workflow-permission-report.json`
- `output/fluttercandies-all/workflow-permission-report.json`

Verify:

- summary changes correctly
- filtering by repo name works
- filtering by `job-only` works
- filtering by `issues` in reason keyword works

- [ ] **Step 6: Commit**

```bash
rtk git add viewer.html
rtk git commit -m "feat: add viewer filters and workflow cards"
```

### Task 5: Add Export, Error States, And Documentation

**Files:**
- Modify: `viewer.html`
- Modify: `README.md`
- Modify: `README.zh-CN.md`

- [ ] **Step 1: Implement filtered JSON export**

Add:

```html
<script>
  function exportFilteredResults() {
    const payload = {
      summary: {
        filtered_workflow_count: state.filteredWorkflows.length,
        filtered_repo_count: new Set(state.filteredWorkflows.map((item) => `${item.owner}/${item.repo}`)).size,
      },
      filters: { ...filters },
      workflows: state.filteredWorkflows,
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "filtered-workflow-report.json";
    link.click();
    URL.revokeObjectURL(url);
  }
</script>
```

- [ ] **Step 2: Improve empty and error states**

Add clear UI states for:

- no file selected
- invalid JSON
- invalid report structure
- no workflow after filtering

- [ ] **Step 3: Update README files**

Add a `Viewer` section to both README files covering:

- what `viewer.html` does
- how to open it
- which JSON file to load
- what filters are available
- how export works

- [ ] **Step 4: Manual final verification**

Run:

```bash
open viewer.html
```

Then manually confirm:

- top10 JSON loads
- all JSON loads
- export produces a file
- reset filters restores full results
- invalid file shows an understandable error

- [ ] **Step 5: Commit**

```bash
rtk git add viewer.html README.md README.zh-CN.md
rtk git commit -m "feat: finish local workflow report viewer"
```
