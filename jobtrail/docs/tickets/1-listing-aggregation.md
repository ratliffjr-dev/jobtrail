Ticket 1: Listing aggregation from public APIs

**Goal:** Pull jobs from Greenhouse, Lever, Ashby and RSS into one consistent format.

**Scope**
- One adapter per source, each normalizing into a single `Job` model (id, source, company, title, location, remote, url, description, posted_at).
- Companies and feeds come from the role profile.
- `jobtrail fetch --profile <role>` stores new listings and reports per-source counts.
- A keyword-frequency report on fetched listings, to check the Ticket 0 keywords against real postings.

**Acceptance criteria**
- [ ] Only public, documented APIs and feeds. No scraping of LinkedIn, Indeed or ATS portals.
- [ ] A source that is down, empty or returns bad data is logged and skipped, without crashing
- [ ] Re-running a fetch does not create duplicates
- [ ] Adapters are tested against recorded sample responses (no network calls in tests)
