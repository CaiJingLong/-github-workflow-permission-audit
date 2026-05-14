# GitHub Workflow Permission Audit

English | [简体中文](README.zh-CN.md)

Audit GitHub Actions workflow `permissions` and related supply-chain risks across repositories you own or can access through the authenticated `gh` CLI session.

The tool scans workflow files on each repository's default branch, reports where permissions are declared, identifies write scopes, highlights selected risk signals, and generates:

- an English Markdown report
- a Chinese Markdown report
- a JSON report for automation or post-processing

## Features

- Scan repositories from one or more GitHub users or organizations
- Filter repositories with include and exclude patterns
- Inspect workflow-level permissions and job-level permissions separately
- Distinguish permission declaration scope:
  - `workflow-level`
  - `job-only`
  - `mixed`
  - `none`
- List the exact jobs that declare explicit permissions
- Detect write scopes such as `contents: write`, `issues: write`, or `id-token: write`
- Flag selected workflow risk signals:
  - missing explicit `permissions`
  - `pull_request_target`
  - third-party actions not pinned to full commit SHA
- Handle GitHub API rate limiting through `gh api -i`
- Emit remediation suggestions in both English and Chinese

## Requirements

- macOS, Linux, or another environment with Python 3.12+
- `gh` CLI installed and already authenticated
- Network access to GitHub API

## Setup

Create and activate a local virtual environment, then install dependencies:

```bash
/opt/homebrew/bin/python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Configuration

Copy `config.example.yaml` and adjust the target owners and report paths.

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

### Configuration Notes

- `owners`
  - `type` must be `user` or `org`
- `repo_filters.include`
  - repository name glob patterns that define scan scope
- `repo_filters.exclude`
  - repository name glob patterns to skip after include matching
- `include_archived`
  - set to `true` only if you explicitly want archived repositories included
- `detect_rate_limit`
  - when enabled, the tool waits and retries on primary and secondary rate limiting

## Usage

Run the scanner with a configuration file:

```bash
.venv/bin/python audit_workflows.py --config config.yaml
```

Example configurations in this repository:

- `config.example.yaml`
- `config.smoke.yaml`
- `config.fluttercandies-top10.yaml`
- `config.fluttercandies-all.yaml`

## Output

For each run, the tool writes three files:

- English Markdown report
- Chinese Markdown report
- JSON report

The JSON report includes per-workflow fields such as:

- `top_level_permissions`
- `job_permissions`
- `permission_declaration_scope`
- `jobs_with_explicit_permissions`
- `missing_permissions_declared`
- `write_scopes`
- `third_party_actions_not_pinned`
- `remediation_suggestions_en`
- `remediation_suggestions_zh`

## What The Tool Checks

The current version focuses on static workflow inspection:

- workflow file discovery under `.github/workflows`
- default branch only
- YAML parsing of `permissions`, `jobs`, `steps`, and `uses`
- selected GitHub Actions supply-chain signals

It does not currently:

- clone repositories
- expand reusable workflow definitions recursively
- evaluate runtime expressions
- create pull requests or modify repository files automatically
- perform historical diff analysis between scans

## Reports

The Markdown reports are designed for human review.

The JSON report is designed for:

- custom dashboards
- post-processing scripts
- policy engines
- future automated remediation workflows

## License

MIT
