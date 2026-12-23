# Review packet and local web app (Ticket 4)

This is where automation stops. jobtrail gathers everything for one application, and **a person reviews it and submits it on the company's own site.** jobtrail never submits anything.

## The packet

```bash
jobtrail packet 85          # keyword-only
jobtrail packet 85 --ai     # plus reviewed suggestions from local Ollama
```

It writes `data/packets/<#>-<company>-<title>.md` (git-ignored) and moves the job forward to 👀 `ready_for_review` (from `found` it goes through `tailoring` first; a job that's already applied or later keeps its status). Each packet has:

| Section | What's in it |
|---|---|
| Header | title, company, location, source, and **the link to the real posting** |
| Match | the % of the posting's keyword weight your bullets cover, keyword by keyword, plus gaps |
| Bullets | each picked bullet, **your original first**; with `--ai`, the suggestion next to it with its ✅ / ⚠️ / 🛑 verdict and every finding |
| Before you submit | a checklist, ending with the command to record that you applied |

## The web app

```bash
jobtrail web            # then open http://127.0.0.1:5000
jobtrail web --port 5050
```

| Page | What you can do |
|---|---|
| **Jobs** | pipeline chips with counts (click one to filter), search, profile filter |
| **Job** | the description, an instant keyword match preview, status moves with notes, the history, and **Build packet** (optionally with AI) |
| **Packet** | the packet with color-coded bullets, **Open the real posting**, **Download .md**, the checklist, and **I applied (on their site)** |

### Why it's safe to run

A local app can still be reached by other websites open in your browser, so the web app has three guards:

| Guard | Blocks |
|---|---|
| Binds to `127.0.0.1` only, debugger off | other devices on your network; running code through the debug console |
| Answers only requests addressed to `127.0.0.1` or `localhost` | **DNS rebinding**: a website pointing its own name at your computer |
| A secret token in every form, made fresh at startup | **cross-site form posts**: another tab quietly moving your jobs |

Page text is HTML-escaped (a job title can't inject a script), and links to postings open with `rel="noopener noreferrer"`.
