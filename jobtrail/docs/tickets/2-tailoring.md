Ticket 2: Tailoring resume bullets to a posting

**Goal:** For one job, pick and rephrase the user's real resume bullets to match the posting's keywords.

**Scope**
- A private bullet bank (`profiles/local/bullets.yml`, git-ignored), with a committed example file.
- Match scoring: which role keywords appear in the posting, and which bullets cover them.
- Keyword-only mode: select and order the strongest bullets, and list keyword gaps.
- Local-AI mode (optional, Ollama): rephrase the selected bullets toward the posting's wording.

**Acceptance criteria**
- [ ] Output uses the posting's keywords from the Ticket 0 profile, not generic text
- [ ] **Never invents experience:** AI output that adds numbers, tools or employers not in the original bullet is rejected, and the original bullet is used instead
- [ ] Works with no AI available (falls back to keyword-only)
- [ ] Tests cover scoring, gap detection and the fabrication guard
