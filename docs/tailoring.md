# Tailoring (Ticket 2)

`jobtrail tailor` picks your strongest **real** resume bullets for one job posting. It can optionally rephrase them with a local AI. It never invents experience.

## Setup: your bullet bank

```bash
mkdir -p profiles/local
cp profiles/example/bullets.yml profiles/local/bullets.yml
```

Replace the examples with your real bullets. `profiles/local/` is git-ignored, so your bank never gets committed.

## Use

```bash
jobtrail jobs --profile cloud-devops                  # each job has a #
jobtrail tailor --profile cloud-devops --job 12       # a stored job
jobtrail tailor --profile cloud-devops --file posting.txt   # or any posting saved as text
jobtrail tailor --profile cloud-devops --job 12 --ai  # also rephrase with local Ollama
```

## How it works

1. **What the posting asks for:** the profile keywords (and their aliases) that appear in the posting, using the same word-boundary matching as `jobtrail keywords`.
2. **Score each bullet:** the total weight of the posting keywords that bullet already shows. Bullets that score 0 are left out.
3. **Gaps:** keywords the posting asks for that *none* of your bullets show. That's a prompt to check your bank, not to make something up. If you did the work, write a real bullet for it.

## The AI reviewer

With `--ai`, each picked bullet goes to Ollama on this machine, alone, with only the keywords it already covers. Every reply is then read by `jobtrail/review.py`, a rule-based reviewer that compares it to your original line by line and gives a verdict:

| Verdict | Meaning | What gets used |
|---|---|---|
| ✅ use | same facts, new wording, nothing lost | the rewrite |
| ⚠️ check | passes the fabrication guard, but something got vaguer, weaker or drifted | the rewrite, after you read the warnings |
| 🛑 blocked | claims something your original doesn't | **your original, word for word** |

**Blocking checks (fabrication):**

| Check | Example it catches |
|---|---|
| A new number | "3 environments" → "30", or an invented "cut costs 40%" |
| A new skill | "checked by CI" → "CI/CD" (it notes that yours is the narrower claim) |
| A new name | an employer, tool or certification: "at Google", "Docker" for "containers" |
| Inflated ownership | "built" or "helped" → "led", "spearheaded", "owned" |
| Heavy padding | much longer than the original |

**Warnings (quality):**

| Check | Example it catches |
|---|---|
| Drops a posting keyword | the bullet scored for Terraform, and the rewrite lost it |
| Drops a precise term | "zero-downtime", "rolling updates", "self-healing", "near zero" |
| Drops a named tool | "scanned with Trivy" → "scanned for vulnerabilities" |
| Verb drift | "push" → "deploy" (pushing to a registry isn't deploying), "configured" → "developed" |
| Underselling | "built" → "pushed" or "configured": the same facts, but your work sounds smaller |
| Buzzwords | "seamless", "robust", "leverage" |
| Wordier | more than 25% longer without new facts |

**Notes** are fine: spelling out an acronym from your original ("LLM" → "Large Language Model") isn't a new claim. If the model returns your bullet unchanged, the reviewer says so instead of calling it new wording.

The run ends with a tally, e.g. `🤖 AI review: 1 ✅ use · 3 ⚠️ check · 1 🛑 blocked`.

**Why rules and not a second AI?** Rules give the same answer every time and are covered by tests. A model grading its own rewrite tends to miss exactly what it got wrong the first time. The prompt also tells the model these rules up front, so there's less to catch.

**The reviewer can't judge everything.** It doesn't know your work, so a person still reads every bullet before it goes on a resume (rule 1).

If Ollama isn't running, `tailor` says so and continues keyword-only.

**Privacy:** plain HTTP is allowed only to `localhost` (for Ollama). Your bullets are never sent anywhere else.
