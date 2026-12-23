# ATS-style scoring

Real applicant tracking systems (Greenhouse, Lever, Workday, iCIMS...) mostly **store** applications. What filters people out is usually a recruiter's keyword search, knockout questions, title searches, and resumes that don't parse cleanly. jobtrail's ATS view approximates the first three from the posting text you already have. It never contacts an employer's system.

```
ATS view (best guess from the posting's wording; a recruiter decides):
  hard skills 88%  ·  required 4/4  ·  title 🎯 strong match ("Site Reliability Engineer")
  ★ required  ✅ AWS, ✅ Linux, ✅ Python, ✅ Terraform
  · mentioned ✅ Kubernetes, ✅ monitoring
  ○ preferred ➖ Ansible, ➖ Helm
  ⚠️  knockouts to check yourself:
     years: "Requirements: 3+ years of experience with AWS and Terraform."
     authorization: "Must be authorized to work in the U.S.; we are unable to sponsor visas."
```

It appears in `jobtrail tailor`, in review packets, and on the job and packet pages of the web app.

| Piece | How it works |
|---|---|
| **★ required / ○ preferred / · mentioned** | from the posting's wording: sections like "Requirements" or "What you'll bring", and phrases like "nice to have" or "a plus". A sentence's own wording wins ("Helm is a plus."). If a keyword shows up at more than one level, the strongest wins. |
| **Hard skills %** | the share of the posting's keyword weight your bullets show. **Required keywords count double.** |
| **✅ / 🔗 / ➖** | ✅ a bullet names it · 🔗 implied by a keyword a bullet names (`via EC2`) · ➖ gap |
| **Title** | the posting's title against your profile's target titles, ignoring seniority words (Senior, Sr., II, Lead...): 🎯 strong, 〰️ partial, ✗ none |
| **Knockouts** | sentences about years of experience, work authorization or sponsorship, clearance, degree, on-site or hybrid, travel, and required certifications, **quoted for you to judge**. jobtrail never hides or rejects a job because of them. |

## Smarter matching

**Word forms:** a plain lowercase keyword also matches its other forms, so `automation` matches *automate, automated, automating*, and `monitoring` matches *monitored*. Names and acronyms stay exact: *GitHub* never counts as `Git`, and *Pythonic* never counts as `Python`.

**Implies:** in a profile, a keyword can list others it proves:

```yaml
- { term: EC2, weight: 2, implies: [AWS] }
- { term: Terraform, weight: 3, implies: [infrastructure as code] }
- { term: GitHub Actions, weight: 2, implies: [CI/CD, Git] }
```

This applies only to **your bullets**: a bullet naming EC2 shows AWS experience. It never applies to the posting, because a posting asking for Terraform isn't asking for AWS. Implied matches are labeled 🔗 so you can see where they came from, and a recruiter searching for "AWS" will still only find the word if your resume says it. That's a reason to write it out when it's true.

## Limits

It's pattern matching on text, not an understanding of the job. Postings without clear sections leave most keywords at "mentioned". Treat it as a checklist that saves reading time, not a verdict.
