import unittest
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest import mock

from audit_workflows import (
    GitHubClient,
    RepoScanResult,
    RepoRecord,
    ScanConfig,
    ScanSummary,
    analyze_workflow,
    build_json_report,
    discover_repositories,
    build_markdown_report,
    build_markdown_report_zh,
    load_config,
    main,
    repo_matches_filters,
    scan_repository,
)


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


class ViewerScaffoldTest(unittest.TestCase):
    def test_viewer_html_exists(self) -> None:
        self.assertTrue((ROOT / "viewer.html").exists())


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
  markdown_file_zh: "report.zh.md"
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
        self.assertEqual(finding.permission_declaration_scope, "mixed")
        self.assertEqual(finding.jobs_with_explicit_permissions, ["build"])
        self.assertTrue(finding.remediation_suggestions_en)
        self.assertTrue(finding.remediation_suggestions_zh)

    def test_analyze_workflow_marks_missing_permissions(self) -> None:
        content = """jobs:
  test:
    steps:
      - run: echo ok
"""
        finding = analyze_workflow(".github/workflows/test.yaml", content)

        self.assertTrue(finding.missing_permissions_declared)
        self.assertEqual(finding.write_scopes, [])
        self.assertEqual(finding.permission_declaration_scope, "none")
        self.assertEqual(finding.jobs_with_explicit_permissions, [])
        self.assertTrue(any("permissions" in suggestion for suggestion in finding.remediation_suggestions_en))
        self.assertTrue(any("显式声明" in suggestion for suggestion in finding.remediation_suggestions_zh))

    def test_analyze_workflow_marks_job_only_permissions(self) -> None:
        content = """jobs:
  lint:
    permissions:
      contents: read
    steps:
      - run: echo ok
  publish:
    permissions:
      packages: write
    steps:
      - run: echo publish
"""
        finding = analyze_workflow(".github/workflows/job-only.yaml", content)

        self.assertEqual(finding.permission_declaration_scope, "job-only")
        self.assertEqual(finding.jobs_with_explicit_permissions, ["lint", "publish"])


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
                stdout='HTTP/1.1 403 Forbidden\nX-RateLimit-Remaining: 0\nX-RateLimit-Reset: 200\n\n{"message":"rate limit"}',
                stderr="",
            ),
            SimpleNamespace(
                returncode=0,
                stdout='HTTP/1.1 200 OK\nX-RateLimit-Remaining: 4999\n\n[{"name":"repo1"}]',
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
                stdout='HTTP/1.1 200 OK\nX-RateLimit-Remaining: 4998\n\n{"key":"value"}',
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

    def test_request_does_not_retry_when_rate_limit_detection_disabled(self) -> None:
        config = ScanConfig(
            include_archived=False,
            max_retries=3,
            retry_backoff_seconds=2,
            per_request_delay_seconds=0,
            detect_rate_limit=False,
        )
        client = GitHubClient(config)
        call = SimpleNamespace(
            returncode=1,
            stdout="HTTP/1.1 403 Forbidden\nX-RateLimit-Remaining: 0\nX-RateLimit-Reset: 200\n\n",
            stderr="secondary rate limit",
        )

        with mock.patch("audit_workflows.time.sleep") as sleep_mock, self.assertRaises(
            RuntimeError
        ):
            with mock.patch("audit_workflows.subprocess.run", return_value=call):
                client.request_json("rate-limit-disabled")

        sleep_mock.assert_not_called()
        self.assertEqual(client.wait_events, 0)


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

    def test_scan_repository_treats_missing_workflow_directory_as_empty(self) -> None:
        repo = RepoRecord(
            owner="example-org",
            name="empty",
            archived=False,
            default_branch="main",
        )
        client = mock.Mock()
        client.request_json.side_effect = RuntimeError("404 Not Found")

        result = scan_repository(client, repo)

        self.assertEqual(result.status, "ok")
        self.assertEqual(result.workflows, [])
        self.assertIsNone(result.error)


class RepositoryDiscoveryTest(unittest.TestCase):
    def test_discover_repositories_paginates_until_short_page(self) -> None:
        config_text = """owners:
  - name: "example-org"
    type: "org"
repo_filters:
  include: ["app-*"]
  exclude: ["app-old"]
scan:
  include_archived: false
  max_retries: 1
  retry_backoff_seconds: 1
  per_request_delay_seconds: 0
  detect_rate_limit: true
report:
  output_dir: "output"
  markdown_file: "report.md"
  markdown_file_zh: "report.zh.md"
  json_file: "report.json"
"""
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "config.yaml"
            path.write_text(config_text, encoding="utf-8")
            config = load_config(path)

        page_one = [
            {
                "name": f"app-{index}",
                "owner": {"login": "example-org"},
                "archived": False,
                "default_branch": "main",
            }
            for index in range(100)
        ]
        page_two = [
            {
                "name": "app-100",
                "owner": {"login": "example-org"},
                "archived": False,
                "default_branch": "main",
            },
            {
                "name": "app-old",
                "owner": {"login": "example-org"},
                "archived": False,
                "default_branch": "main",
            },
            {
                "name": "skip-archived",
                "owner": {"login": "example-org"},
                "archived": True,
                "default_branch": "main",
            },
        ]
        client = mock.Mock()
        client.request_json.side_effect = [page_one, page_two]

        repos = discover_repositories(client, config)

        self.assertEqual(len(repos), 101)
        self.assertEqual(repos[0].name, "app-0")
        self.assertEqual(repos[-1].name, "app-100")
        self.assertEqual(
            client.request_json.call_args_list[0].args[0],
            "orgs/example-org/repos?per_page=100&page=1",
        )
        self.assertEqual(
            client.request_json.call_args_list[1].args[0],
            "orgs/example-org/repos?per_page=100&page=2",
        )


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
        self.assertIn("Permission declaration scope", markdown)
        self.assertIn("Remediation suggestions", markdown)
        self.assertTrue(
            "Declare explicit permissions" in markdown
            or "Review whether workflow-level permissions can be narrowed" in markdown
        )

    def test_build_chinese_markdown_report_includes_chinese_sections(self) -> None:
        finding = analyze_workflow(
            ".github/workflows/ci.yaml",
            """name: CI
jobs:
  test:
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
            missing_permissions_count=1,
            write_permission_workflow_count=0,
            wait_events=0,
            wait_seconds=0.0,
        )
        markdown = build_markdown_report_zh([RepoScanResult("org", "repo", "ok", [finding])], summary)

        self.assertIn("# GitHub Workflow 权限审计报告", markdown)
        self.assertIn("修复建议", markdown)
        self.assertIn("权限声明范围", markdown)
        self.assertIn("显式声明 permissions", markdown)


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
  markdown_file_zh: "report.zh.md"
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

            with mock.patch("audit_workflows.GitHubClient", return_value=client), mock.patch(
                "audit_workflows.print"
            ) as print_mock:
                exit_code = main(["--config", str(config_path)])

            markdown_path = root / "output" / "report.md"
            markdown_zh_path = root / "output" / "report.zh.md"
            json_path = root / "output" / "report.json"
            self.assertEqual(exit_code, 0)
            self.assertTrue(markdown_path.exists())
            self.assertTrue(markdown_zh_path.exists())
            self.assertTrue(json_path.exists())
            self.assertIn("Workflow Permission Audit Report", markdown_path.read_text(encoding="utf-8"))
            self.assertIn("GitHub Workflow 权限审计报告", markdown_zh_path.read_text(encoding="utf-8"))
            json_text = json_path.read_text(encoding="utf-8")
            self.assertIn("remediation_suggestions_en", json_text)
            self.assertIn("remediation_suggestions_zh", json_text)
            print_mock.assert_called_once()
