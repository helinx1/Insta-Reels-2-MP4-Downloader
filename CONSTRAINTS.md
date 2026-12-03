# Constraints

Last reviewed: 2026-12-03 (initial setup via constraint-driven-development)

## Floor (always enforced, no setup required)

- No new suppression comments: `@ts-ignore`, `eslint-disable`, `# noqa`, `# type: ignore`, `# nosec`, `# pragma: no cover`
- No unimplemented stubs: `throw new Error("Not implemented")`, empty `catch {}`, `pass  # stub`
- No skipped or deleted tests without a reason in the commit message
- No secrets in source
- This file does not get weakened to make a change pass

## Enforced with numbers

| Dimension | Rule | Checked by | Runs at |
|-----------|------|-----------|---------|
| Lint | Zero errors (E, F, I, B, BLE, UP, RUF) | `ruff check backend tests` | every edit (fast) |
| Types | Zero type errors (py3.11, ignore missing stubs) | `mypy backend` | every edit (fast) |
| Secrets | No new secrets vs baseline | `detect-secrets scan --baseline .secrets.baseline` | every edit (fast) |
| Coverage (changed lines) | >= 80% of changed lines covered | `pytest --cov=backend --cov-report=term` + git diff | task end (warn 2 weeks, then block) |
| Security: code | Nothing at high or above | `bandit -r backend --severity-level high` | CI (full) |
| Security: deps | No known vulnerabilities | `pip-audit -r requirements.txt` | CI (full) |
| Performance | LCP <= 2500 ms | `lighthouse $URL --output=json` | preview deploy |
| Performance | CLS <= 0.1 (see ratchet below) | `lighthouse $URL --output=json` | preview deploy |

## Measured, not yet enforced

| Metric | Today | Direction |
|--------|-------|-----------|
| Project coverage (statements) | 7% | must not fall |
| Project coverage (branches) | 8% | must not fall |
| CLS | 0.192 | must not grow (target <= 0.1) |
| LCP | 1436 ms | must not grow (target <= 2500 ms) |
| Bundle / app size | n/a (no build step) | n/a |

## Exceptions

| ID | Rule | Path | Reason | Owner | Expires |
|----|------|------|--------|-------|---------|

(none)

## Notes

- Fast stage budget: under a few seconds (`python check.py fast`).
- Task stage budget: under 90 seconds (`python check.py task`).
- CI stage: unlimited (`python check.py full`).
- Performance and accessibility checks need a running app URL; run the server first.
- Accessibility is measured separately by `.claude/skills/accessibility-engineering/scripts/audit-a11y.sh` (axe + pa11y, 0 violations last run); not yet promoted to a numbered constraint.
- Floor guard (`floor-guard.mjs` style) is not wired: this project has no git repository, so a diff-scoped guard cannot run (exit 2). Initialize git to enable it.