Ticket 0: Role research (keyword profiles)

**Goal:** Define what each target role asks for, so tailoring and match scoring have real keywords to work from.

**Scope**
- A role profile format (`profiles/<role>/role.yml`): title variants, weighted keywords grouped by category, and companies to watch.
- Two profiles: `cloud-devops` and `it-support`.
- A loader that validates profiles and fails with a clear message on a bad file.
- `docs/role-research.md` explaining the method and how to add a role.

**Acceptance criteria**
- [ ] Both profiles load and validate
- [ ] Every keyword has a weight (1–3) and a category
- [ ] An invalid profile produces a readable error, not a traceback
- [ ] Unit tests cover the loader and the validation errors
- [ ] No personal data in committed profiles
