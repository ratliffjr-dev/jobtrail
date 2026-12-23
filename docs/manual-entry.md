# Adding jobs by hand

For postings jobtrail doesn't fetch, like a job someone sent you, a company without a public API, or one your profile's title filter misses.

```bash
# description from a file
jobtrail add --profile cloud-devops --title "Customer Success Architect" --company GitLab \
  --url "https://weworkremotely.com/remote-jobs/gitlab-customer-success-architect" --remote --file posting.txt

# or paste it: run without --file, paste, then press Enter and Ctrl+D
jobtrail add --profile cloud-devops --title "..." --company "..." --url "https://..."
```

In the web app, use **＋ Add a job** on the jobs page.

The job gets a `#` like any other, with source `manual`, and works with `tailor`, `packet`, the tracker and the web app. Adding the same link twice keeps one copy.

**Rule 2 still holds:** jobtrail never downloads the page at the link. You paste the description; the link is stored only so you can apply there. Tracking parameters (`utm_source`, `utm_medium`, ...) and `#fragments` are removed from it, and only `http(s)://` links are accepted.
