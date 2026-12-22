# Job sources

jobtrail reads only **public, documented** job-board APIs and RSS feeds (rule 2). No scraping, and no logging in to anything.

| Source | Endpoint | What a profile lists | Docs |
|---|---|---|---|
| Greenhouse | `boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true` | the company's board name, e.g. `datadog` | [Job Board API](https://developers.greenhouse.io/job-board.html) |
| Lever | `api.lever.co/v0/postings/{company}?mode=json` | the company's Lever name, e.g. `plaid` | [Postings API](https://github.com/lever/postings-api) |
| Ashby | `api.ashbyhq.com/posting-api/job-board/{org}` | the company's Ashby org, e.g. `ramp` | [Job Posting API](https://developers.ashbyhq.com/docs/public-job-posting-api) |
| RSS | any RSS 2.0 job feed URL | the full feed URL | — |

## How a fetch works

1. Each source has an **adapter** (`jobtrail/sources/<source>.py`) that turns that board's response into the common `Job` shape: company, title, location, remote, link, plain-text description, and date.
2. **Title filter:** only jobs whose title contains one of the profile's `titles` are kept, and any title containing an `exclude_titles` word (Director, Principal...) is dropped.
3. **Storage:** matches are saved to `data/jobtrail.db` (git-ignored). A job's id is `source:company:posting-id`, so fetching again never creates duplicates.
4. **Failure isolation:** a board that's down, doesn't exist, or returns something unexpected is reported as `✗ skipped` with the reason, and the remaining sources still run.

## Finding a company's board name

Open the company's careers page and look at where the job links go:

- `boards.greenhouse.io/<board>/...` or `job-boards.greenhouse.io/<board>/...` → Greenhouse `<board>`
- `jobs.lever.co/<company>/...` → Lever `<company>`
- `jobs.ashbyhq.com/<org>/...` → Ashby `<org>`

Add the name to `sources:` in your profile, then run `jobtrail fetch --profile <name>`. If it shows `✗ ... 404`, the name is wrong, or that company uses a different board provider.

## Checking keyword weights against real postings

```bash
jobtrail fetch --profile cloud-devops
jobtrail keywords --profile cloud-devops
```

`keywords` shows how many stored postings mention each keyword. With 10 or more postings, it flags weights that disagree with the data. A weight-3 keyword in under 10% of postings gets "rare: consider weight 1-2", and a weight-1 or 2 keyword in over half of them gets "common: consider weight 3".

## Being a good API citizen

Requests use HTTPS only, a 15-second timeout, and a `User-Agent` that names the project. A fetch makes one request per listed source, and there's no background polling. Run it when you want fresh listings.
