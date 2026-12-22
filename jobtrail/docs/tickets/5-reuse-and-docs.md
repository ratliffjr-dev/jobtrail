Ticket 5: Reuse and documentation

**Goal:** Someone targeting a different role can use jobtrail without touching the code.

**Scope**
- A clear split between the general engine (`jobtrail/`) and role-specific config (`profiles/`).
- `jobtrail init-profile <name>` scaffolds a new role from the example profile.
- README: what it is, architecture, rules and why, setup, and a walkthrough.
- A design note on where automation stops, and why.

**Acceptance criteria**
- [ ] A new role works end to end by adding only a profile folder
- [ ] The README covers setup through review packet
- [ ] CI runs lint and tests on every PR
