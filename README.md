# jobtrail

[![CI](https://github.com/ratliffjr-dev/jobtrail/actions/workflows/ci.yml/badge.svg)](https://github.com/ratliffjr-dev/jobtrail/actions/workflows/ci.yml)

A **local-first job search assistant**. It pulls listings from public job-board APIs, tailors your real resume bullets to each posting, and tracks every application. Then it **stops**: a person reviews the packet and clicks submit.

> 🚧 Built ticket by ticket. See the [project board](../../projects) and the [tickets](docs/tickets/).

## Rules

| # | Rule | Why |
|---|---|---|
| 1 | **No automatic submissions** | Applications go out under a real person's name. Job sites ban auto-applying. |
| 2 | **No scraping** LinkedIn, Indeed or ATS portals | Only public, documented APIs and feeds: Greenhouse, Lever, Ashby, RSS |
| 3 | **Local-first, $0** | Runs on localhost. Nothing is deployed. |
| 4 | **No secrets in the repo** | Keys and personal data live in git-ignored files (`.env`, `profiles/local/`) |
| 5 | **Built for reuse** | General engine in `jobtrail/`, role-specific config in `profiles/` |

## Tickets

| # | Ticket | Status |
|---|---|---|
| 0 | Role research (keyword profiles) | ✅ |
| 1 | Listing aggregation from public APIs | ✅ |
| 2 | Tailoring resume bullets to a posting | ✅ |
| 3 | Application tracker | ✅ |
| 4 | Review packet (where automation stops) | ⏳ |
| 5 | Reuse and documentation | ⏳ |
