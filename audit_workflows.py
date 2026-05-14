#!/opt/homebrew/bin/python3.12

from __future__ import annotations

import argparse
import base64
import json
import re
import subprocess
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from fnmatch import fnmatch
from pathlib import Path

import yaml


SHA_PATTERN = re.compile(r"^[0-9a-fA-F]{40}$")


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
    markdown_file_zh: str
    json_file: str


@dataclass(slots=True)
class AppConfig:
    owners: list[OwnerConfig]
    repo_filters: RepoFilterConfig
    scan: ScanConfig
    report: ReportConfig


@dataclass(slots=True)
class WorkflowFinding:
    workflow_name: str
    workflow_path: str
    triggers: list[str]
    top_level_permissions: dict[str, str]
    job_permissions: dict[str, dict[str, str]]
    permission_declaration_scope: str
    jobs_with_explicit_permissions: list[str]
    missing_permissions_declared: bool
    write_scopes: list[str]
    uses_pull_request_target: bool
    actions: list[str] = field(default_factory=list)
    third_party_actions_not_pinned: list[str] = field(default_factory=list)
    remediation_suggestions_en: list[str] = field(default_factory=list)
    remediation_suggestions_zh: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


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


def _permission_declaration_scope(
    top_level_permissions: dict[str, str], job_permissions: dict[str, dict[str, str]]
) -> tuple[str, list[str]]:
    workflow_has_permissions = bool(top_level_permissions)
    jobs_with_permissions = sorted(
        [job_name for job_name, permissions in job_permissions.items() if permissions]
    )
    if workflow_has_permissions and jobs_with_permissions:
        return "mixed", jobs_with_permissions
    if workflow_has_permissions:
        return "workflow-level", jobs_with_permissions
    if jobs_with_permissions:
        return "job-only", jobs_with_permissions
    return "none", []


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


def _build_remediation_suggestions(
    top_level_permissions: dict[str, str],
    job_permissions: dict[str, dict[str, str]],
    permission_scope: str,
    jobs_with_explicit_permissions: list[str],
    missing_permissions_declared: bool,
    write_scopes: list[str],
    third_party_actions_not_pinned: list[str],
    uses_pull_request_target: bool,
) -> tuple[list[str], list[str]]:
    suggestions_en: list[str] = []
    suggestions_zh: list[str] = []
    if missing_permissions_declared:
        suggestions_en.append(
            "Declare explicit permissions for this workflow and set every unused scope to none or omit it entirely."
        )
        suggestions_zh.append("为该 workflow 显式声明 permissions，并将未使用的 scope 收紧为 none 或完全不声明。")
    elif permission_scope == "workflow-level":
        suggestions_en.append(
            "Review whether workflow-level permissions can be narrowed to specific jobs to reduce default token exposure."
        )
        suggestions_zh.append("检查是否可以把 workflow 顶层权限下沉到具体 job，减少默认令牌暴露范围。")
    elif permission_scope == "job-only":
        suggestions_en.append(
            f"Keep permissions limited to the declared jobs ({', '.join(jobs_with_explicit_permissions)}) and confirm no other jobs inherit unnecessary defaults."
        )
        suggestions_zh.append(
            f"将权限限制在已声明的 job（{', '.join(jobs_with_explicit_permissions)}）上，并确认其他 job 不会继承多余默认权限。"
        )
    elif permission_scope == "mixed":
        suggestions_en.append(
            "Review both workflow-level and job-level permissions together; remove top-level scopes that can be pushed down into specific jobs."
        )
        suggestions_zh.append("同时审查 workflow 顶层和 job 级权限，尽量移除可以下沉到具体 job 的顶层 scope。")

    if write_scopes:
        suggestions_en.append(
            f"Review write scopes ({', '.join(write_scopes)}) and confirm each one is required for the specific workflow or job."
        )
        suggestions_zh.append(f"复核写权限 scope（{', '.join(write_scopes)}），确认每一项都确实是该 workflow 或 job 所必需。")
    if third_party_actions_not_pinned:
        suggestions_en.append(
            "Pin third-party actions to full commit SHAs instead of tags or branches to reduce supply-chain risk."
        )
        suggestions_zh.append("将第三方 Action 固定到完整 commit SHA，而不是 tag 或 branch，以降低供应链风险。")
    if uses_pull_request_target:
        suggestions_en.append(
            "Review pull_request_target carefully and ensure it is strictly necessary because it can expose elevated token context."
        )
        suggestions_zh.append("谨慎审查 pull_request_target，确认它确实必要，因为它可能暴露更高权限的令牌上下文。")
    if not suggestions_en:
        suggestions_en.append(
            "Current permissions are explicit. Re-check periodically and keep third-party actions pinned to immutable SHAs."
        )
        suggestions_zh.append("当前权限声明较为明确，但仍建议定期复查，并持续将第三方 Action 固定到不可变 SHA。")
    return suggestions_en, suggestions_zh


def analyze_workflow(path: str, content: str) -> WorkflowFinding:
    data = yaml.safe_load(content) or {}
    raw_on = data.get("on")
    if raw_on is None and True in data:
        raw_on = data[True]
    top_level_permissions = _normalize_permissions(data.get("permissions"))
    raw_jobs = data.get("jobs")
    jobs = raw_jobs if isinstance(raw_jobs, dict) else {}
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

    triggers = sorted(_normalize_triggers(raw_on))
    permission_scope, jobs_with_explicit_permissions = _permission_declaration_scope(
        top_level_permissions, job_permissions
    )
    missing_permissions_declared = not top_level_permissions and not any(job_permissions.values())
    write_scopes = _collect_write_scopes(top_level_permissions, job_permissions)
    uses_pull_request_target = "pull_request_target" in triggers
    remediation_suggestions_en, remediation_suggestions_zh = _build_remediation_suggestions(
        top_level_permissions=top_level_permissions,
        job_permissions=job_permissions,
        permission_scope=permission_scope,
        jobs_with_explicit_permissions=jobs_with_explicit_permissions,
        missing_permissions_declared=missing_permissions_declared,
        write_scopes=write_scopes,
        third_party_actions_not_pinned=third_party_actions_not_pinned,
        uses_pull_request_target=uses_pull_request_target,
    )
    return WorkflowFinding(
        workflow_name=str(data.get("name", Path(path).stem)),
        workflow_path=path,
        triggers=triggers,
        top_level_permissions=top_level_permissions,
        job_permissions=job_permissions,
        permission_declaration_scope=permission_scope,
        jobs_with_explicit_permissions=jobs_with_explicit_permissions,
        missing_permissions_declared=missing_permissions_declared,
        write_scopes=write_scopes,
        uses_pull_request_target=uses_pull_request_target,
        actions=actions,
        third_party_actions_not_pinned=third_party_actions_not_pinned,
        remediation_suggestions_en=remediation_suggestions_en,
        remediation_suggestions_zh=remediation_suggestions_zh,
    )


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
            if self.scan_config.per_request_delay_seconds > 0:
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

            if (
                self.scan_config.detect_rate_limit
                and remaining == "0"
                and reset is not None
                and attempt < self.scan_config.max_retries
            ):
                delay = max(0, int(reset) - int(time.time()))
                self._sleep(delay)
                continue

            stderr_lower = result.stderr.lower()
            if (
                self.scan_config.detect_rate_limit
                and (
                    "secondary rate limit" in stderr_lower
                    or "abuse" in stderr_lower
                )
            ) and attempt < self.scan_config.max_retries:
                delay = self.scan_config.retry_backoff_seconds * (attempt + 1)
                self._sleep(delay)
                continue

            if result.returncode != 0:
                raise RuntimeError(result.stderr.strip() or f"gh api failed: {endpoint}")

            return json.loads(body)

        raise RuntimeError(f"request retries exhausted: {endpoint}")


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
        if "404" in str(exc):
            return RepoScanResult(repo.owner, repo.name, "ok", [])
        return RepoScanResult(repo.owner, repo.name, "error", [], str(exc))


def build_markdown_report(results: list[RepoScanResult], summary: ScanSummary) -> str:
    lines = [
        "# Workflow Permission Audit Report",
        "",
        f"- Generated at: {datetime.now(UTC).isoformat()}",
        f"- Owners scanned: {summary.owner_count}",
        f"- Repositories scanned: {summary.repo_count}",
        f"- Repository successes: {summary.repo_success_count}",
        f"- Repository errors: {summary.repo_error_count}",
        f"- Workflows scanned: {summary.workflow_count}",
        f"- Missing permissions: {summary.missing_permissions_count}",
        f"- Workflows with write scopes: {summary.write_permission_workflow_count}",
        f"- Wait events: {summary.wait_events}",
        f"- Wait seconds: {summary.wait_seconds:.2f}",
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
            lines.append(f"  - Job permissions: {workflow.job_permissions}")
            lines.append(f"  - Permission declaration scope: {workflow.permission_declaration_scope}")
            lines.append(
                f"  - Jobs with explicit permissions: {', '.join(workflow.jobs_with_explicit_permissions) or '(none)'}"
            )
            lines.append(f"  - Missing permissions declared: {workflow.missing_permissions_declared}")
            lines.append(f"  - Write scopes: {', '.join(workflow.write_scopes) or '(none)'}")
            lines.append(f"  - Uses pull_request_target: {workflow.uses_pull_request_target}")
            lines.append(
                f"  - Third-party actions not pinned: {', '.join(workflow.third_party_actions_not_pinned) or '(none)'}"
            )
            lines.append("  - Remediation suggestions:")
            for suggestion in workflow.remediation_suggestions_en:
                lines.append(f"    - {suggestion}")
        lines.append("")
    return "\n".join(lines)


def build_markdown_report_zh(results: list[RepoScanResult], summary: ScanSummary) -> str:
    lines = [
        "# GitHub Workflow 权限审计报告",
        "",
        f"- 生成时间: {datetime.now(UTC).isoformat()}",
        f"- 扫描 owner 数: {summary.owner_count}",
        f"- 扫描仓库数: {summary.repo_count}",
        f"- 成功仓库数: {summary.repo_success_count}",
        f"- 失败仓库数: {summary.repo_error_count}",
        f"- Workflow 总数: {summary.workflow_count}",
        f"- 未显式声明 permissions 的 workflow 数: {summary.missing_permissions_count}",
        f"- 含写权限的 workflow 数: {summary.write_permission_workflow_count}",
        f"- 限流等待次数: {summary.wait_events}",
        f"- 限流等待总秒数: {summary.wait_seconds:.2f}",
        "",
        "## 仓库结果",
        "",
    ]
    for result in results:
        lines.append(f"### {result.owner}/{result.repo}")
        lines.append(f"- 状态: {result.status}")
        if result.error:
            lines.append(f"- 错误: {result.error}")
        for workflow in result.workflows:
            lines.append(f"- Workflow: {workflow.workflow_name}")
            lines.append(f"  - 路径: {workflow.workflow_path}")
            lines.append(f"  - 触发器: {', '.join(workflow.triggers) or '(none)'}")
            lines.append(f"  - 顶层权限: {workflow.top_level_permissions}")
            lines.append(f"  - Job 权限: {workflow.job_permissions}")
            lines.append(f"  - 权限声明范围: {workflow.permission_declaration_scope}")
            lines.append(
                f"  - 显式声明权限的 Job: {', '.join(workflow.jobs_with_explicit_permissions) or '(none)'}"
            )
            lines.append(f"  - 是否缺少显式 permissions: {workflow.missing_permissions_declared}")
            lines.append(f"  - 写权限范围: {', '.join(workflow.write_scopes) or '(none)'}")
            lines.append(f"  - 是否使用 pull_request_target: {workflow.uses_pull_request_target}")
            lines.append(
                f"  - 未固定到 SHA 的第三方 Action: {', '.join(workflow.third_party_actions_not_pinned) or '(none)'}"
            )
            lines.append("  - 修复建议:")
            for suggestion in workflow.remediation_suggestions_zh:
                lines.append(f"    - {suggestion}")
        lines.append("")
    return "\n".join(lines)


def _workflow_to_dict(workflow: WorkflowFinding) -> dict[str, object]:
    return {
        "workflow_name": workflow.workflow_name,
        "workflow_path": workflow.workflow_path,
        "triggers": workflow.triggers,
        "top_level_permissions": workflow.top_level_permissions,
        "job_permissions": workflow.job_permissions,
        "permission_declaration_scope": workflow.permission_declaration_scope,
        "jobs_with_explicit_permissions": workflow.jobs_with_explicit_permissions,
        "missing_permissions_declared": workflow.missing_permissions_declared,
        "write_scopes": workflow.write_scopes,
        "uses_pull_request_target": workflow.uses_pull_request_target,
        "actions": workflow.actions,
        "third_party_actions_not_pinned": workflow.third_party_actions_not_pinned,
        "remediation_suggestions_en": workflow.remediation_suggestions_en,
        "remediation_suggestions_zh": workflow.remediation_suggestions_zh,
        "warnings": workflow.warnings,
    }


def build_json_report(results: list[RepoScanResult], summary: ScanSummary) -> dict[str, object]:
    return {
        "summary": {
            "owner_count": summary.owner_count,
            "repo_count": summary.repo_count,
            "repo_success_count": summary.repo_success_count,
            "repo_error_count": summary.repo_error_count,
            "workflow_count": summary.workflow_count,
            "missing_permissions_count": summary.missing_permissions_count,
            "write_permission_workflow_count": summary.write_permission_workflow_count,
            "wait_events": summary.wait_events,
            "wait_seconds": summary.wait_seconds,
        },
        "repositories": [
            {
                "owner": result.owner,
                "repo": result.repo,
                "status": result.status,
                "error": result.error,
                "workflows": [_workflow_to_dict(workflow) for workflow in result.workflows],
            }
            for result in results
        ],
    }


def discover_repositories(client: GitHubClient, config: AppConfig) -> list[RepoRecord]:
    repos: list[RepoRecord] = []
    for owner in config.owners:
        base_endpoint = f"users/{owner.name}/repos" if owner.type == "user" else f"orgs/{owner.name}/repos"
        page = 1
        while True:
            payload = client.request_json(f"{base_endpoint}?per_page=100&page={page}")
            if not isinstance(payload, list):
                break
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
                owner_data = item.get("owner")
                owner_login = (
                    str(owner_data.get("login", owner.name))
                    if isinstance(owner_data, dict)
                    else owner.name
                )
                repos.append(
                    RepoRecord(
                        owner=owner_login,
                        name=repo_name,
                        archived=bool(item.get("archived")),
                        default_branch=str(item.get("default_branch", "main")),
                    )
                )
            if len(payload) < 100:
                break
            page += 1
    return repos


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit GitHub workflow permissions.")
    parser.add_argument("--config", default="config.yaml", help="YAML config path")
    return parser.parse_args(argv)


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
    markdown_zh_path = output_dir / config.report.markdown_file_zh
    json_path = output_dir / config.report.json_file
    markdown_path.write_text(build_markdown_report(results, summary), encoding="utf-8")
    markdown_zh_path.write_text(build_markdown_report_zh(results, summary), encoding="utf-8")
    json_path.write_text(
        json.dumps(build_json_report(results, summary), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(
        " ".join(
            [
                f"owners={summary.owner_count}",
                f"repos={summary.repo_count}",
                f"workflows={summary.workflow_count}",
                f"missing_permissions={summary.missing_permissions_count}",
                f"write_workflows={summary.write_permission_workflow_count}",
                f"waits={summary.wait_events}",
            ]
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
