# Application tracker (Ticket 3)

Every stored job moves through one pipeline. Each move is checked against the rules and saved with a timestamp and an optional note, in your local, git-ignored `data/jobtrail.db`.

```mermaid
stateDiagram-v2
    [*] --> found: jobtrail fetch
    found --> tailoring
    tailoring --> ready_for_review
    tailoring --> found: put back
    ready_for_review --> applied: you submit it yourself
    ready_for_review --> tailoring: edit more
    applied --> interview
    applied --> rejected
    interview --> offer
    interview --> rejected
    found --> withdrawn
    tailoring --> withdrawn
    ready_for_review --> withdrawn
    applied --> withdrawn
    interview --> withdrawn
    offer --> withdrawn: declined
    withdrawn --> found: reopen
    rejected --> [*]
```

| Status | Meaning |
|---|---|
| 🔍 found | fetched, not acted on yet (every job starts here) |
| 🧵 tailoring | picking and rewording bullets for it |
| 👀 ready_for_review | packet ready for a person to check (Ticket 4) |
| 📨 applied | **you** submitted it. jobtrail never does. |
| 🤝 interview | any interview stage |
| 🎉 offer | an offer came in |
| ❌ rejected | final |
| 🚪 withdrawn | you stepped away; can be reopened |

**Why the rules:** you can move backward while you're still preparing, but not once an application is out (you can't un-send it), and nothing jumps straight to `offer`. A refused move says what's allowed instead.

## Commands

```bash
jobtrail status                                   # how many jobs are in each stage
jobtrail move 85 tailoring                        # move job #85 (the # from `jobtrail jobs`)
jobtrail move 85 applied --note "via referral"    # notes go into the history
jobtrail list                                     # jobs you've acted on, latest change first
jobtrail list --status applied                    # just one stage
jobtrail history 85                               # one job's full timeline
```

Times are stored in UTC and shown in your computer's local time. Status names are forgiving: `ready for review` and `ready-for-review` both work, and a typo like `interviewing` gets a "did you mean" hint.
