# Tailored resume PDF (part 2 of #14)

```bash
jobtrail resume 85            # build a resume for job #85
jobtrail resume 85 --ai       # let local AI tighten bullets (only ✅ rewrites are used)
jobtrail resume 85 --per-role 3
```

Or, in the web app, **Build tailored resume** on any job page. That gives you a preview, the ATS check, and **Download PDF**. Files go to `data/resumes/` (git-ignored).

## What it does

| Step | How |
|---|---|
| **Details** | from your `profiles/local/resume.yml` (import it on **My resume**) |
| **Bullets per role** | each role's own bullets (`from:` = "Company, Title", or a project's name), ranked against the posting. Up to 4 per role that match; if fewer than 2 match, your first ones fill in, so no role is empty. Ties keep your own order. |
| **Projects** | the most relevant first, up to 3, with up to 2 bullets each |
| **Skills** | the ones the posting asks for move to the front; none are removed |
| **AI (optional)** | rewrites go through the reviewer. **Only ✅ use is applied.** ⚠️ check keeps your original and lists the suggestion for you; 🛑 blocked keeps your original. |
| **ATS check** | runs on the **finished resume**, the text an ATS actually reads, not your whole bank |
| **Near-copies** | if two bullets in the same role or project say mostly the same thing, only the stronger one is kept, and the other is listed |
| **Not used** | bullets not tied to a role or project in your details are listed, so nothing disappears silently |
| **One page** | if it runs over: text at 95%, then 90%; then, in order, extra skills the posting doesn't ask for, second project bullets, each role's 4th bullet, and the least relevant project. Every step taken is listed. |

## Why the PDF looks plain

Parsers read simple PDFs best: one column, standard headings (Summary, Skills, Experience, Projects, Education, Certifications), real selectable text with no images, tables or text boxes, and a standard font. **Bullets are real text characters** (a bold `·`), not drawn shapes, so a parser can see where each one starts. Every bullet follows one punctuation rule: all end with a period, or none do, whichever most of yours already do. The built-in PDF fonts only cover Latin-1, so typographic characters are swapped for plain ones (– becomes -), and anything else shows as `?` so you can spot it.

**Tip:** when two bullets tie, your own order in `bullets.yml` decides, so put your strongest bullet first in each role.

**Read it before you send it.** jobtrail never submits anything.
