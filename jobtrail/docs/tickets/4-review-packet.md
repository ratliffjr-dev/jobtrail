Ticket 4: Review packet (where automation stops)

**Goal:** Bundle everything for one application so a person can review it and submit it themselves.

**Scope**
- `jobtrail packet <job>` writes a Markdown packet: job summary and link, match score, keyword coverage and gaps, tailored bullets (each shown next to its original), and a pre-submit checklist.
- Moves the job to `ready_for_review`.
- A local web page (localhost only) to browse jobs, open packets and change statuses.

**Acceptance criteria**
- [ ] The packet links to the real posting. The tool never submits anything.
- [ ] Every tailored bullet is shown next to its original, so a person can verify it
- [ ] The web UI binds to 127.0.0.1 only
- [ ] Tests cover packet generation
