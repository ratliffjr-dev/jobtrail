# Importing your resume (part 1 of the resume builder, #14)

In the web app, **My resume → Import a resume**: upload a PDF or Word `.docx`, review what jobtrail found, fix anything in the wrong place, then save. Part 2 builds a tailored resume per job and exports a PDF.

## What gets saved, and where

| File (all in git-ignored `profiles/local/`) | Holds |
|---|---|
| `resume.yml` | name, contact, links, summary, skills, roles (title, company, location, dates), projects, education, certifications |
| `bullets.yml` | your bullet bank. Imported bullets are **added**; existing ones are never replaced. Each bullet's `from:` is "Company, Title" (or the project name). |
| `*.bak` | the previous version of each file, written before every save |

**The uploaded file itself is never stored.** It's read in memory, turned into a draft, and discarded.

## How the draft is made

1. **Rules** find headings (Experience, Projects, Skills, Education, Certifications, Summary and their common variants), role headers with dates ("Jan 2023 – Present"), bullets, and lines that wrapped onto the next line.
2. **Optional local AI** (tick the box; needs Ollama) sorts messy layouts. **Every line it returns must appear word for word in your file**, or it's dropped, and the page tells you how many. Its version is used only if it keeps at least as many bullets as the rules found.
3. **You review everything.** Nothing is saved until you press Save.

**My resume → Edit my details** opens the same form with what's saved. When editing, the form is the full truth for the roles it shows: delete a bullet line there and it's removed from your bank. Bullets tied to anything not on the form are left alone.

## Safety

| Guard | Why |
|---|---|
| 5 MB file limit, 10 PDF pages, requests over 6 MB refused | resumes are small; oversized uploads are refused before they're read |
| File type checked by content, not name | a renamed file can't sneak in |
| Word files read with `defusedxml`, with a size check inside the zip | blocks XML entity attacks and zip bombs |
| Password-protected and scanned (image-only) PDFs get a clear message | instead of a confusing empty draft |
| Same CSRF token and localhost-only rules as the rest of the web app | no other site can submit a file to your app |

## Hosting it yourself

jobtrail is a personal tool: each person runs their own copy, on their own computer, with their own private files. Nothing here is built for hosting other people's resumes, and the web app only answers on `127.0.0.1`.
