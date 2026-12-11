# 0002 Security checks in CI and weekly dependency updates

Date: 2026-12-11
Status: accepted (owner: Salman approved the tooling; the open points below are his to decide)

## Context

The app handles money and customer data and is built mainly by AI. Review by a second model catches design mistakes, but known-vulnerable dependencies and unsafe code patterns are better found by fixed, repeatable tools.

## Decision

A separate workflow, `.github/workflows/security.yml`, runs on every PR, on pushes to `main` and weekly. `ci.yml` is unchanged.

| Check | Tool (pinned) | Scope | Mode |
|---|---|---|---|
| Python dependencies | pip-audit 2.10.1, `--strict` | `api/requirements.txt` | blocking |
| Unsafe code patterns | bandit 1.9.4 | `api/`, high severity and high confidence only; tests and migrations excluded; repo `.bandit` config not loaded and inline `# nosec` comments ignored | blocking |
| Agent override files | `git ls-files` | any tracked `AGENTS.override.md`, any folder, any letter case | blocking |
| Deployment settings | `manage.py check --deploy` | default settings, throwaway key, no database | report-only |
| npm dependencies | `npm audit --audit-level=high` | `client/package-lock.json` | report-only |

Dependabot (`.github/dependabot.yml`) opens weekly version-update PRs for pip, npm and GitHub Actions, with limits of 3, 3 and 2 open PRs. Each goes through the normal gates.

Bandit was chosen over semgrep because it is one pinned pip package with no ruleset download. The tools run only in CI; none is an application dependency.

## When the report-only checks become blocking

- **npm audit**: after the current findings (1 critical, 4 moderate on 2026-12-11) are fixed in their own PR and the step passes on `main`.
- **Deployment check**: after the owner decides how the live site sets HTTPS redirect, HSTS and the mail backend, and the check passes with those settings (or the agreed exceptions are silenced by name).

## Consequences

- A new advisory can turn the workflow red without any code change. That is intended; the fix is a dependency update PR.
- Until required status checks are turned on for `main` (needs a repo admin, see 0001), "blocking" means a red job, enforced by the team rule and not by GitHub.
