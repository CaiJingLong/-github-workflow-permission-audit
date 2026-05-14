# GitHub Workflow Permission Audit Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 构建一个独立 Python 工具，通过 `gh api` 扫描指定个人和组织仓库默认分支上的 GitHub workflow 文件，分析 `permissions` 和基础供应链风险，并输出 Markdown 报告与 JSON 明细。

**Architecture:** 采用单入口脚本 `audit_workflows.py`，将配置解析、GitHub API 访问、workflow YAML 分析、报告生成拆成纯函数和 dataclass。所有网络访问都收敛到统一 `gh api` 包装器中，由它处理分页、限流等待、重试和错误隔离，再由扫描主流程汇总结果并写出报告。

**Tech Stack:** Python 3.12、PyYAML、unittest、unittest.mock、`gh` CLI

---

### Task 1: Scaffold Project Skeleton

**Files:**
- Create: `README.md`
- Create: `config.example.yaml`
- Create: `requirements.txt`
- Create: `audit_workflows.py`
- Create: `tests/test_audit_workflows.py`

- [ ] **Step 1: Write the failing scaffold test**

```python
import unittest
from pathlib import Path


ROOT = Path("/Users/cai/code/ai-gen/temp-tasks/github-workflow-permission-audit")


class ProjectScaffoldTest(unittest.TestCase):
    def test_expected_project_files_exist(self) -> None:
        expected = [
            ROOT / "README.md",
            ROOT / "config.example.yaml",
            ROOT / "requirements.txt",
            ROOT / "audit_workflows.py",
            ROOT / "tests" / "test_audit_workflows.py",
        ]
        missing = [str(path) for path in expected if not path.exists()]
        self.assertEqual(missing, [])
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
rtk /opt/homebrew/bin/python3.12 -m unittest tests/test_audit_workflows.py -v
```

Expected: FAIL with missing project files.

- [ ] **Step 3: Write minimal scaffold files**

`README.md`

```md
# GitHub Workflow Permission Audit

扫描 GitHub workflow `permissions` 与基础供应链风险，输出 Markdown 报告和 JSON 明细。
```

`config.example.yaml`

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
  json_file: "workflow-permission-report.json"
```

`requirements.txt`

```txt
PyYAML>=6.0,<7
```

`audit_workflows.py`

```python
#!/opt/homebrew/bin/python3.12


def main() -> int:
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

`tests/test_audit_workflows.py`

```python
import unittest
from pathlib import Path


ROOT = Path("/Users/cai/code/ai-gen/temp-tasks/github-workflow-permission-audit")


class ProjectScaffoldTest(unittest.TestCase):
    def test_expected_project_files_exist(self) -> None:
        expected = [
            ROOT / "README.md",
            ROOT / "config.example.yaml",
            ROOT / "requirements.txt",
            ROOT / "audit_workflows.py",
            ROOT / "tests" / "test_audit_workflows.py",
        ]
        missing = [str(path) for path in expected if not path.exists()]
        self.assertEqual(missing, [])
```

- [ ] **Step 4: Run test to verify it passes**

Run:

```bash
rtk /opt/homebrew/bin/python3.12 -m unittest tests/test_audit_workflows.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
rtk git add README.md config.example.yaml requirements.txt audit_workflows.py tests/test_audit_workflows.py
rtk git commit -m "chore: scaffold workflow audit tool"
```

### Task 2: Add Configuration Model And Repo Filtering

**Files:**
- Modify: `audit_workflows.py`
- Modify: `tests/test_audit_workflows.py`

- [ ] **Step 1: Write the failing configuration tests**

Append to `tests/test_audit_workflows.py`:

```python
import tempfile

from audit_workflows import load_config, repo_matches_filters


class ConfigAndFilterTest(unittest.TestCase):
    def test_load_config_reads_expected_sections(self) -> None:
        config_text = """owners:
  - name: "alice"
    type: "user"
repo_filters:
  include: ["app-*"]
  exclude: ["app-old"]
scan:
  include_archived: false
  max_retries: 3
  retry_backoff_seconds: 2
  per_request_delay_seconds: 0.1
  detect_rate_limit: true
report:
  output_dir: "output"
  markdown_file: "report.md"
  json_file: "report.json"
"""
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "config.yaml"
            path.write_text(config_text, encoding="utf-8")
            config = load_config(path)

        self.assertEqual(config.owners[0].name, "alice")
        self.assertEqual(config.repo_filters.include, ["app-*"])
        self.assertFalse(config.scan.include_archived)
        self.assertEqual(config.report.markdown_file, "report.md")

    def test_repo_filters_apply_include_then_exclude(self) -> None:
        self.assertTrue(repo_matches_filters("app-api", ["app-*"], ["app-old"]))
        self.assertFalse(repo_matches_filters("app-old", ["app-*"], ["app-old"]))
        self.assertFalse(repo_matches_filters("other", ["app-*"], []))
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
rtk /opt/homebrew/bin/python3.12 -m unittest tests/test_audit_workflows.py -v
```

Expected: FAIL with import errors for `load_config` and `repo_matches_filters`.

- [ ] **Step 3: Write minimal configuration implementation**

Add to `audit_workflows.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path

import yaml


@dataclass(slots=True)
class OwnerConfig:
    name: str
    type: str


@dataclass(slots=True)
class RepoFilterConfig:
    include: list[str]
    exclude: list[str]


@dataclass(slots=True)
class ScanConfig:
    include_archived: bool
    max_retries: int
    retry_backoff_seconds: float
    per_request_delay_seconds: float
    detect_rate_limit: bool


@dataclass(slots=True)
class ReportConfig:
    output_dir: str
    markdown_file: str
    json_file: str


@dataclass(slots=True)
class AppConfig:
    owners: list[OwnerConfig]
    repo_filters: RepoFilterConfig
    scan: ScanConfig
    report: ReportConfig


def load_config(path: Path) -> AppConfig:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return AppConfig(
        owners=[OwnerConfig(**owner) for owner in raw["owners"]],
        repo_filters=RepoFilterConfig(**raw["repo_filters"]),
        scan=ScanConfig(**raw["scan"]),
        report=ReportConfig(**raw["report"]),
    )


def repo_matches_filters(name: str, include: list[str], exclude: list[str]) -> bool:
    if not any(fnmatch(name, pattern) for pattern in include):
        return False
    if any(fnmatch(name, pattern) for pattern in exclude):
        return False
    return True
```

- [ ] **Step 4: Run test to verify it passes**

Run:

```bash
rtk /opt/homebrew/bin/python3.12 -m unittest tests/test_audit_workflows.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
rtk git add audit_workflows.py tests/test_audit_workflows.py
rtk git commit -m "feat: add config loading and repo filters"
```

### Task 3: Add Workflow Permission And Supply-Chain Analysis

**Files:**
- Modify: `audit_workflows.py`
- Modify: `tests/test_audit_workflows.py`

- [ ] **Step 1: Write the failing analysis tests**

Append to `tests/test_audit_workflows.py`:

```python
from audit_workflows import analyze_workflow


class WorkflowAnalysisTest(unittest.TestCase):
    def test_analyze_workflow_extracts_permissions_and_risks(self) -> None:
        content = """name: CI
on:
  pull_request_target:
  push:
permissions:
  contents: read
jobs:
  build:
    permissions:
      actions: write
    steps:
      - uses: actions/checkout@v4
      - uses: vendor/action@v2
"""
        finding = analyze_workflow(".github/workflows/ci.yaml", content)

        self.assertEqual(finding.workflow_name, "CI")
        self.assertEqual(sorted(finding.triggers), ["pull_request_target", "push"])
        self.assertEqual(finding.top_level_permissions, {"contents": "read"})
        self.assertEqual(finding.job_permissions["build"], {"actions": "write"})
        self.assertEqual(finding.write_scopes, ["actions"])
        self.assertTrue(finding.uses_pull_request_target)
        self.assertEqual(finding.third_party_actions_not_pinned, ["vendor/action@v2"])
        self.assertFalse(finding.missing_permissions_declared)

    def test_analyze_workflow_marks_missing_permissions(self) -> None:
        content = """jobs:
  test:
    steps:
      - run: echo ok
"""
        finding = analyze_workflow(".github/workflows/test.yaml", content)

        self.assertTrue(finding.missing_permissions_declared)
        self.assertEqual(finding.write_scopes, [])
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
rtk /opt/homebrew/bin/python3.12 -m unittest tests/test_audit_workflows.py -v
```

Expected: FAIL with missing `analyze_workflow`.

- [ ] **Step 3: Write minimal workflow analysis implementation**

Add to `audit_workflows.py`:

```python
import re
from dataclasses import field


SHA_PATTERN = re.compile(r"^[0-9a-fA-F]{40}$")


@dataclass(slots=True)
class WorkflowFinding:
    workflow_name: str
    workflow_path: str
    triggers: list[str]
    top_level_permissions: dict[str, str]
    job_permissions: dict[str, dict[str, str]]
    missing_permissions_declared: bool
    write_scopes: list[str]
    uses_pull_request_target: bool
    actions: list[str] = field(default_factory=list)
    third_party_actions_not_pinned: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _normalize_triggers(raw_on: object) -> list[str]:
    if isinstance(raw_on, str):
        return [raw_on]
    if isinstance(raw_on, list):
        return [item for item in raw_on if isinstance(item, str)]
    if isinstance(raw_on, dict):
        return [key for key in raw_on.keys() if isinstance(key, str)]
    return []


def _normalize_permissions(raw_permissions: object) -> dict[str, str]:
    if isinstance(raw_permissions, dict):
        return {
            str(key): str(value)
            for key, value in raw_permissions.items()
            if isinstance(key, str)
        }
    if isinstance(raw_permissions, str):
        return {"_special": raw_permissions}
    return {}


def _collect_write_scopes(
    top_level: dict[str, str], job_permissions: dict[str, dict[str, str]]
) -> list[str]:
    scopes = {
        key
        for key, value in top_level.items()
        if value == "write" or value == "write-all"
    }
    for permissions in job_permissions.values():
        for key, value in permissions.items():
            if value == "write" or value == "write-all":
                scopes.add(key)
    return sorted(scopes)


def _is_third_party_unpinned(uses_value: str) -> bool:
    if uses_value.startswith("./") or uses_value.startswith("docker://"):
        return False
    if "@" not in uses_value or uses_value.count("/") < 1:
        return False
    target, ref = uses_value.rsplit("@", 1)
    owner = target.split("/", 1)[0]
    if owner in {"actions", "github"}:
        return False
    return not bool(SHA_PATTERN.fullmatch(ref))


def analyze_workflow(path: str, content: str) -> WorkflowFinding:
    data = yaml.safe_load(content) or {}
    top_level_permissions = _normalize_permissions(data.get("permissions"))
    jobs = data.get("jobs") if isinstance(data.get("jobs"), dict) else {}
    job_permissions: dict[str, dict[str, str]] = {}
    actions: list[str] = []
    third_party_actions_not_pinned: list[str] = []

    for job_name, job_data in jobs.items():
        if not isinstance(job_data, dict):
            continue
        job_permissions[str(job_name)] = _normalize_permissions(job_data.get("permissions"))
        steps = job_data.get("steps")
        if not isinstance(steps, list):
            continue
        for step in steps:
            if not isinstance(step, dict):
                continue
            uses_value = step.get("uses")
            if not isinstance(uses_value, str):
                continue
            actions.append(uses_value)
            if _is_third_party_unpinned(uses_value):
                third_party_actions_not_pinned.append(uses_value)

    return WorkflowFinding(
        workflow_name=str(data.get("name", Path(path).stem)),
        workflow_path=path,
        triggers=sorted(_normalize_triggers(data.get("on"))),
        top_level_permissions=top_level_permissions,
        job_permissions=job_permissions,
        missing_permissions_declared=not top_level_permissions and not any(job_permissions.values()),
        write_scopes=_collect_write_scopes(top_level_permissions, job_permissions),
        uses_pull_request_target="pull_request_target" in _normalize_triggers(data.get("on")),
        actions=actions,
        third_party_actions_not_pinned=third_party_actions_not_pinned,
    )
```

- [ ] **Step 4: Run test to verify it passes**

Run:

```bash
rtk /opt/homebrew/bin/python3.12 -m unittest tests/test_audit_workflows.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
rtk git add audit_workflows.py tests/test_audit_workflows.py
rtk git commit -m "feat: analyze workflow permissions and action pinning"
```

### Task 4: Add GitHub API Wrapper With Retry And Rate-Limit Handling

**Files:**
- Modify: `audit_workflows.py`
- Modify: `tests/test_audit_workflows.py`

- [ ] **Step 1: Write the failing API wrapper tests**

Append to `tests/test_audit_workflows.py`:

```python
from types import SimpleNamespace
from unittest import mock

from audit_workflows import GitHubClient, ScanConfig


class GitHubClientTest(unittest.TestCase):
    def test_request_retries_after_primary_rate_limit(self) -> None:
        config = ScanConfig(
            include_archived=False,
            max_retries=3,
            retry_backoff_seconds=2,
            per_request_delay_seconds=0,
            detect_rate_limit=True,
        )
        client = GitHubClient(config)
        calls = [
            SimpleNamespace(
                returncode=0,
                stdout="HTTP/1.1 403 Forbidden\nX-RateLimit-Remaining: 0\nX-RateLimit-Reset: 200\n\n{\"message\":\"rate limit\"}",
                stderr="",
            ),
            SimpleNamespace(
                returncode=0,
                stdout="HTTP/1.1 200 OK\nX-RateLimit-Remaining: 4999\n\n[{\"name\":\"repo1\"}]",
                stderr="",
            ),
        ]

        with mock.patch("audit_workflows.time.time", return_value=190), mock.patch(
            "audit_workflows.time.sleep"
        ) as sleep_mock, mock.patch(
            "audit_workflows.subprocess.run", side_effect=calls
        ):
            data = client.request_json("repos/example-org/example-repo/contents/.github/workflows")

        self.assertEqual(data, [{"name": "repo1"}])
        sleep_mock.assert_called_once_with(10)
        self.assertEqual(client.wait_events, 1)

    def test_request_retries_after_secondary_rate_limit_message(self) -> None:
        config = ScanConfig(
            include_archived=False,
            max_retries=3,
            retry_backoff_seconds=2,
            per_request_delay_seconds=0,
            detect_rate_limit=True,
        )
        client = GitHubClient(config)
        calls = [
            SimpleNamespace(
                returncode=1,
                stdout="",
                stderr="secondary rate limit",
            ),
            SimpleNamespace(
                returncode=0,
                stdout="HTTP/1.1 200 OK\nX-RateLimit-Remaining: 4998\n\n{\"key\":\"value\"}",
                stderr="",
            ),
        ]

        with mock.patch("audit_workflows.time.sleep") as sleep_mock, mock.patch(
            "audit_workflows.subprocess.run", side_effect=calls
        ):
            data = client.request_json("rate-limit-test")

        self.assertEqual(data, {"key": "value"})
        sleep_mock.assert_called_once_with(2)
        self.assertEqual(client.wait_events, 1)
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
rtk /opt/homebrew/bin/python3.12 -m unittest tests/test_audit_workflows.py -v
```

Expected: FAIL with missing `GitHubClient`.

- [ ] **Step 3: Write minimal API wrapper implementation**

Add to `audit_workflows.py`:

```python
import json
import subprocess
import time


class GitHubClient:
    def __init__(self, scan_config: ScanConfig) -> None:
        self.scan_config = scan_config
        self.wait_events = 0
        self.wait_seconds = 0.0

    def _sleep(self, seconds: float) -> None:
        self.wait_events += 1
        self.wait_seconds += seconds
        time.sleep(seconds)

    def _parse_response(self, stdout: str) -> tuple[dict[str, str], str]:
        header_text, _, body = stdout.partition("\n\n")
        headers: dict[str, str] = {}
        for line in header_text.splitlines():
            if ":" not in line:
                continue
            key, value = line.split(":", 1)
            headers[key.strip().lower()] = value.strip()
        return headers, body

    def request_json(self, endpoint: str) -> object:
        for attempt in range(self.scan_config.max_retries + 1):
            if self.scan_config.per_request_delay_seconds:
                time.sleep(self.scan_config.per_request_delay_seconds)

            result = subprocess.run(
                ["gh", "api", "-i", endpoint],
                capture_output=True,
                text=True,
                check=False,
            )

            headers, body = self._parse_response(result.stdout)
            remaining = headers.get("x-ratelimit-remaining")
            reset = headers.get("x-ratelimit-reset")

            if remaining == "0" and reset is not None and attempt < self.scan_config.max_retries:
                delay = max(0, int(reset) - int(time.time()))
                self._sleep(delay)
                continue

            stderr_lower = result.stderr.lower()
            if (
                "secondary rate limit" in stderr_lower
                or "abuse" in stderr_lower
            ) and attempt < self.scan_config.max_retries:
                delay = self.scan_config.retry_backoff_seconds * (attempt + 1)
                self._sleep(delay)
                continue

            if result.returncode != 0:
                raise RuntimeError(result.stderr.strip() or f"gh api failed: {endpoint}")

            return json.loads(body)

        raise RuntimeError(f"request retries exhausted: {endpoint}")
```

- [ ] **Step 4: Run test to verify it passes**

Run:

```bash
rtk /opt/homebrew/bin/python3.12 -m unittest tests/test_audit_workflows.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
rtk git add audit_workflows.py tests/test_audit_workflows.py
rtk git commit -m "feat: add gh api wrapper with rate-limit retries"
```

### Task 5: Add Repository Scanning And Failure Isolation

**Files:**
- Modify: `audit_workflows.py`
- Modify: `tests/test_audit_workflows.py`

- [ ] **Step 1: Write the failing scan tests**

Append to `tests/test_audit_workflows.py`:

```python
from audit_workflows import RepoRecord, scan_repository


class RepositoryScanTest(unittest.TestCase):
    def test_scan_repository_collects_workflow_findings(self) -> None:
        repo = RepoRecord(
            owner="example-org",
            name="demo",
            archived=False,
            default_branch="main",
        )
        client = mock.Mock()
        client.request_json.side_effect = [
            [
                {
                    "name": "ci.yaml",
                    "path": ".github/workflows/ci.yaml",
                    "type": "file",
                }
            ],
            {
                "content": "bmFtZTogQ0kKb246IHB1c2gKcGVybWlzc2lvbnM6CiAgY29udGVudHM6IHJlYWQKam9iczoKICBidWlsZDoKICAgIHN0ZXBzOgogICAgICAtIHVzZXM6IGFjdGlvbnMvY2hlY2tvdXRAdjQK",
                "encoding": "base64",
            },
        ]

        result = scan_repository(client, repo)

        self.assertEqual(result.status, "ok")
        self.assertEqual(len(result.workflows), 1)
        self.assertEqual(result.workflows[0].workflow_name, "CI")

    def test_scan_repository_isolates_repository_failure(self) -> None:
        repo = RepoRecord(
            owner="example-org",
            name="broken",
            archived=False,
            default_branch="main",
        )
        client = mock.Mock()
        client.request_json.side_effect = RuntimeError("boom")

        result = scan_repository(client, repo)

        self.assertEqual(result.status, "error")
        self.assertIn("boom", result.error or "")
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
rtk /opt/homebrew/bin/python3.12 -m unittest tests/test_audit_workflows.py -v
```

Expected: FAIL with missing `RepoRecord` and `scan_repository`.

- [ ] **Step 3: Write minimal repository scanning implementation**

Add to `audit_workflows.py`:

```python
import base64


@dataclass(slots=True)
class RepoRecord:
    owner: str
    name: str
    archived: bool
    default_branch: str


@dataclass(slots=True)
class RepoScanResult:
    owner: str
    repo: str
    status: str
    workflows: list[WorkflowFinding]
    error: str | None = None


def _decode_content(payload: dict[str, object]) -> str:
    content = str(payload["content"]).replace("\n", "")
    encoding = payload.get("encoding")
    if encoding != "base64":
        raise ValueError(f"unsupported encoding: {encoding}")
    return base64.b64decode(content).decode("utf-8")


def scan_repository(client: GitHubClient, repo: RepoRecord) -> RepoScanResult:
    try:
        directory = client.request_json(
            f"repos/{repo.owner}/{repo.name}/contents/.github/workflows?ref={repo.default_branch}"
        )
        if not isinstance(directory, list):
            return RepoScanResult(repo.owner, repo.name, "ok", [])

        workflows: list[WorkflowFinding] = []
        for item in directory:
            if not isinstance(item, dict):
                continue
            if item.get("type") != "file":
                continue
            path = str(item.get("path", ""))
            if not (path.endswith(".yml") or path.endswith(".yaml")):
                continue
            payload = client.request_json(
                f"repos/{repo.owner}/{repo.name}/contents/{path}?ref={repo.default_branch}"
            )
            if not isinstance(payload, dict):
                continue
            content = _decode_content(payload)
            workflows.append(analyze_workflow(path, content))
        return RepoScanResult(repo.owner, repo.name, "ok", workflows)
    except Exception as exc:
        return RepoScanResult(repo.owner, repo.name, "error", [], str(exc))
```

- [ ] **Step 4: Run test to verify it passes**

Run:

```bash
rtk /opt/homebrew/bin/python3.12 -m unittest tests/test_audit_workflows.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
rtk git add audit_workflows.py tests/test_audit_workflows.py
rtk git commit -m "feat: scan repository workflows with failure isolation"
```

### Task 6: Add Report Generation And CLI Entry Point

**Files:**
- Modify: `audit_workflows.py`
- Modify: `tests/test_audit_workflows.py`
- Modify: `README.md`

- [ ] **Step 1: Write the failing report and CLI tests**

Append to `tests/test_audit_workflows.py`:

```python
from audit_workflows import AppConfig, ReportConfig, ScanSummary, build_markdown_report


class ReportGenerationTest(unittest.TestCase):
    def test_build_markdown_report_includes_summary_and_findings(self) -> None:
        finding = analyze_workflow(
            ".github/workflows/ci.yaml",
            """name: CI
on: push
permissions:
  contents: read
jobs: {}
""",
        )
        summary = ScanSummary(
            owner_count=1,
            repo_count=1,
            repo_success_count=1,
            repo_error_count=0,
            workflow_count=1,
            missing_permissions_count=0,
            write_permission_workflow_count=0,
            wait_events=0,
            wait_seconds=0.0,
        )
        markdown = build_markdown_report([RepoScanResult("org", "repo", "ok", [finding])], summary)

        self.assertIn("# Workflow Permission Audit Report", markdown)
        self.assertIn("org/repo", markdown)
        self.assertIn("CI", markdown)
        self.assertIn("contents", markdown)
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
rtk /opt/homebrew/bin/python3.12 -m unittest tests/test_audit_workflows.py -v
```

Expected: FAIL with missing `ScanSummary` and `build_markdown_report`.

- [ ] **Step 3: Write minimal report and CLI implementation**

Add to `audit_workflows.py`:

```python
import argparse
from datetime import UTC, datetime


@dataclass(slots=True)
class ScanSummary:
    owner_count: int
    repo_count: int
    repo_success_count: int
    repo_error_count: int
    workflow_count: int
    missing_permissions_count: int
    write_permission_workflow_count: int
    wait_events: int
    wait_seconds: float


def build_markdown_report(results: list[RepoScanResult], summary: ScanSummary) -> str:
    lines = [
        "# Workflow Permission Audit Report",
        "",
        f"- Generated at: {datetime.now(UTC).isoformat()}",
        f"- Owners scanned: {summary.owner_count}",
        f"- Repositories scanned: {summary.repo_count}",
        f"- Workflows scanned: {summary.workflow_count}",
        f"- Missing permissions: {summary.missing_permissions_count}",
        f"- Workflows with write scopes: {summary.write_permission_workflow_count}",
        "",
        "## Repository Results",
        "",
    ]
    for result in results:
        lines.append(f"### {result.owner}/{result.repo}")
        lines.append(f"- Status: {result.status}")
        if result.error:
            lines.append(f"- Error: {result.error}")
        for workflow in result.workflows:
            lines.append(f"- Workflow: {workflow.workflow_name}")
            lines.append(f"  - Path: {workflow.workflow_path}")
            lines.append(f"  - Triggers: {', '.join(workflow.triggers) or '(none)'}")
            lines.append(f"  - Top-level permissions: {workflow.top_level_permissions}")
            lines.append(f"  - Write scopes: {', '.join(workflow.write_scopes) or '(none)'}")
        lines.append("")
    return "\n".join(lines)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit GitHub workflow permissions.")
    parser.add_argument("--config", default="config.yaml", help="YAML config path")
    return parser.parse_args()
```

Update `README.md`:

```md
# GitHub Workflow Permission Audit

扫描 GitHub workflow `permissions` 与基础供应链风险，输出 Markdown 报告和 JSON 明细。

## Usage

```bash
/opt/homebrew/bin/python3.12 audit_workflows.py --config config.yaml
```
```

- [ ] **Step 4: Run test to verify it passes**

Run:

```bash
rtk /opt/homebrew/bin/python3.12 -m unittest tests/test_audit_workflows.py -v
```

Expected: PASS.

- [ ] **Step 5: Commit**

```bash
rtk git add audit_workflows.py tests/test_audit_workflows.py README.md
rtk git commit -m "feat: add report generation and cli help"
```

### Task 7: Wire End-To-End Main Flow And Verify Outputs

**Files:**
- Modify: `audit_workflows.py`
- Modify: `tests/test_audit_workflows.py`
- Modify: `README.md`

- [ ] **Step 1: Write the failing end-to-end orchestration test**

Append to `tests/test_audit_workflows.py`:

```python
class MainFlowTest(unittest.TestCase):
    def test_main_writes_markdown_and_json_reports(self) -> None:
        config_text = """owners:
  - name: "example-org"
    type: "org"
repo_filters:
  include: ["*"]
  exclude: []
scan:
  include_archived: false
  max_retries: 1
  retry_backoff_seconds: 1
  per_request_delay_seconds: 0
  detect_rate_limit: true
report:
  output_dir: "output"
  markdown_file: "report.md"
  json_file: "report.json"
"""
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            config_path = root / "config.yaml"
            config_path.write_text(config_text, encoding="utf-8")

            repo_payload = [
                {
                    "name": "demo",
                    "owner": {"login": "example-org"},
                    "archived": False,
                    "default_branch": "main",
                }
            ]
            workflow_dir_payload = [
                {
                    "name": "ci.yaml",
                    "path": ".github/workflows/ci.yaml",
                    "type": "file",
                }
            ]
            workflow_file_payload = {
                "content": "bmFtZTogQ0kKb246IHB1c2gKcGVybWlzc2lvbnM6CiAgY29udGVudHM6IHJlYWQKam9iczoKICBidWlsZDoKICAgIHN0ZXBzOgogICAgICAtIHVzZXM6IGFjdGlvbnMvY2hlY2tvdXRAdjQK",
                "encoding": "base64",
            }

            client = mock.Mock()
            client.wait_events = 0
            client.wait_seconds = 0.0
            client.request_json.side_effect = [
                repo_payload,
                workflow_dir_payload,
                workflow_file_payload,
            ]

            with mock.patch("audit_workflows.GitHubClient", return_value=client):
                exit_code = main(["--config", str(config_path)])

            markdown_path = root / "output" / "report.md"
            json_path = root / "output" / "report.json"
            self.assertEqual(exit_code, 0)
            self.assertTrue(markdown_path.exists())
            self.assertTrue(json_path.exists())
            self.assertIn("Workflow Permission Audit Report", markdown_path.read_text(encoding="utf-8"))
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```bash
rtk /opt/homebrew/bin/python3.12 -m unittest tests/test_audit_workflows.py -v
```

Expected: FAIL because `main` does not orchestrate scanning or write reports.

- [ ] **Step 3: Write minimal orchestration implementation**

Update `audit_workflows.py` to:

```python
def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit GitHub workflow permissions.")
    parser.add_argument("--config", default="config.yaml", help="YAML config path")
    return parser.parse_args(argv)


def discover_repositories(client: GitHubClient, config: AppConfig) -> list[RepoRecord]:
    repos: list[RepoRecord] = []
    for owner in config.owners:
        endpoint = f"users/{owner.name}/repos?per_page=100" if owner.type == "user" else f"orgs/{owner.name}/repos?per_page=100"
        payload = client.request_json(endpoint)
        if not isinstance(payload, list):
            continue
        for item in payload:
            if not isinstance(item, dict):
                continue
            if not config.scan.include_archived and bool(item.get("archived")):
                continue
            repo_name = str(item.get("name", ""))
            if not repo_matches_filters(
                repo_name,
                config.repo_filters.include,
                config.repo_filters.exclude,
            ):
                continue
            repos.append(
                RepoRecord(
                    owner=str(item.get("owner", {}).get("login", owner.name)),
                    name=repo_name,
                    archived=bool(item.get("archived")),
                    default_branch=str(item.get("default_branch", "main")),
                )
            )
    return repos


def build_json_report(results: list[RepoScanResult], summary: ScanSummary) -> dict[str, object]:
    return {
        "summary": summary.__dict__,
        "repositories": [
            {
                "owner": result.owner,
                "repo": result.repo,
                "status": result.status,
                "error": result.error,
                "workflows": [workflow.__dict__ for workflow in result.workflows],
            }
            for result in results
        ],
    }


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    config_path = Path(args.config).expanduser().resolve()
    config = load_config(config_path)
    client = GitHubClient(config.scan)
    repos = discover_repositories(client, config)
    results = [scan_repository(client, repo) for repo in repos]

    workflow_count = sum(len(result.workflows) for result in results)
    missing_permissions_count = sum(
        1
        for result in results
        for workflow in result.workflows
        if workflow.missing_permissions_declared
    )
    write_permission_workflow_count = sum(
        1 for result in results for workflow in result.workflows if workflow.write_scopes
    )
    summary = ScanSummary(
        owner_count=len(config.owners),
        repo_count=len(repos),
        repo_success_count=sum(1 for result in results if result.status == "ok"),
        repo_error_count=sum(1 for result in results if result.status == "error"),
        workflow_count=workflow_count,
        missing_permissions_count=missing_permissions_count,
        write_permission_workflow_count=write_permission_workflow_count,
        wait_events=client.wait_events,
        wait_seconds=client.wait_seconds,
    )

    output_dir = config_path.parent / config.report.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    markdown_path = output_dir / config.report.markdown_file
    json_path = output_dir / config.report.json_file
    markdown_path.write_text(build_markdown_report(results, summary), encoding="utf-8")
    json_path.write_text(json.dumps(build_json_report(results, summary), ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"owners={summary.owner_count} repos={summary.repo_count} workflows={summary.workflow_count} missing_permissions={summary.missing_permissions_count} write_workflows={summary.write_permission_workflow_count} waits={summary.wait_events}")
    return 0
```

- [ ] **Step 4: Run tests to verify end-to-end flow passes**

Run:

```bash
rtk /opt/homebrew/bin/python3.12 -m unittest tests/test_audit_workflows.py -v
```

Expected: PASS with all tests green.

- [ ] **Step 5: Run manual smoke verification**

Run:

```bash
rtk /opt/homebrew/bin/python3.12 audit_workflows.py --config config.example.yaml
```

Expected: If `config.example.yaml` is not filled with real owners, command may fail on API lookup or return empty results; after replacing with real owners it should write files under `output/`.

- [ ] **Step 6: Commit**

```bash
rtk git add audit_workflows.py tests/test_audit_workflows.py README.md
rtk git commit -m "feat: wire end-to-end workflow audit scan"
```
