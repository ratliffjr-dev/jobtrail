# Role research

Tailoring and match scoring are only as good as the keywords behind them. This page explains how the role profiles in `profiles/` were built, and how to add your own.

## Method

1. **Title variants first.** The same job shows up under many titles. "Cloud Engineer", "DevOps Engineer", "Platform Engineer" and "SRE" overlap heavily, and so do "Help Desk Technician", "Service Desk Analyst" and "IT Support Specialist". Each profile lists the variants to search for, plus seniority words to skip (`exclude_titles`), so a junior-to-mid search doesn't fill up with Director roles.
2. **Group the skills by category.** Keywords are grouped by what they describe (cloud, IaC, containers, CI/CD, observability; or endpoints, identity, networking, service desk). Grouping shows coverage at a glance: a posting can match five cloud keywords and still have a gap in CI/CD.
3. **Weight by how often postings require it.**
   - **3:** a core requirement that appears in most postings for the role
   - **2:** common, and a strong plus
   - **1:** nice to have, or appears in a minority of postings
4. **Aliases catch different spellings.** `Kubernetes` also matches `k8s`. `Microsoft 365` also matches `Office 365` and `M365`. A term can only belong to one keyword; the loader rejects duplicates, so nothing gets counted twice.
5. **Validate against real postings.** These weights are a starting point. Ticket 1 adds a keyword-frequency report over fetched listings, so the weights can be checked and adjusted against what employers actually ask for.

## Profiles

| Profile | Focus | Keywords |
|---|---|---|
| `cloud-devops` | AWS, Terraform, Kubernetes, CI/CD, observability | see [`role.yml`](../profiles/cloud-devops/role.yml) |
| `it-support` | Windows, Active Directory, Microsoft 365, networking basics, service desk | see [`role.yml`](../profiles/it-support/role.yml) |

```bash
jobtrail profiles                       # list and validate every profile
jobtrail profiles --show cloud-devops   # titles and weighted keywords
```

## Adding a role

Copy `profiles/example/` to `profiles/<your-role>/` and edit `role.yml`. Run `jobtrail profiles` and fix anything it reports. Errors name the exact field, for example `keywords.cloud[2].weight: must be a whole number from 1 to 3 (got 5)`. No code changes are needed.

Your resume bullets are **not** part of a profile. They're personal, so they live in the git-ignored `profiles/local/` folder (Ticket 2).
