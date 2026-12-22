Ticket 3: Application tracker

**Goal:** Track every job through a clear status pipeline.

**Scope**
- A local SQLite store with statuses: found → tailoring → ready_for_review → applied → interview → offer / rejected / withdrawn.
- Allowed transitions only (e.g. you can't go from `found` straight to `offer`), with a timestamped history.
- `jobtrail status`, `jobtrail move <job> <status>` and `jobtrail list --status ...`.

**Acceptance criteria**
- [ ] Invalid transitions are refused with a clear message
- [ ] The history records every change with a time
- [ ] Data lives in a git-ignored folder
- [ ] Tests cover transitions and history
