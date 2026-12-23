import io

import pytest
from pypdf import PdfReader

from jobtrail import builder, cli, http, pdf
from jobtrail import resume as res
from jobtrail.bullets import Bullet
from jobtrail.models import Job
from jobtrail.profiles import load_profile
from jobtrail.store import Store
from jobtrail.web import create_app

PROFILE = load_profile("cloud-devops")
CLOUD, SUPPORT = "Acme Cloud, Cloud Engineer", "Example Consulting, IT Support Specialist"
RESUME = res.Resume(
    name="Jordan Example", email="jordan@example.com", location="Baltimore, MD", summary="Cloud engineer on AWS.",
    skills=["Docker", "Bash", "AWS (EC2, S3)", "Terraform", "PowerShell"],
    experience=[res.Role("Cloud Engineer", "Acme Cloud", "Remote", "Jan 2023 – Present"),
                res.Role("IT Support Specialist", "Example Consulting", "Laurel, MD", "Jun 2019 – Dec 2022")],
    projects=[res.Role("k8s-zero-downtime-app"), res.Role("blog"), res.Role("aws-observability-stack")],
    education=["B.S. Computer Science, Example State University"], certifications=["AWS Certified Cloud Practitioner"])
BANK = [
    Bullet("Answered phones.", CLOUD),
    Bullet("Provisioned AWS environments with Terraform.", CLOUD),
    Bullet("Built CI/CD pipelines in GitHub Actions.", CLOUD),
    Bullet("Ran Python jobs on Linux servers.", CLOUD),
    Bullet("Wrote meeting notes.", CLOUD),
    Bullet("Resolved Tier 2 escalations for 300 users.", SUPPORT),
    Bullet("Wrote PowerShell scripts for onboarding.", SUPPORT),
    Bullet("Deployed an app to Kubernetes with rolling updates.", "k8s-zero-downtime-app"),
    Bullet("Wrote posts about cooking.", "blog"),
    Bullet("Set up Prometheus monitoring on AWS.", "aws-observability-stack"),
    Bullet("Self-host Docker services.", "home lab"),
    Bullet("A bullet with no from at all."),
]
JOB = {"ref": 85, "company": "Intermedia", "title": "DevOps Engineer - AWS", "url": "https://jobs.example/85",
       "description": "Requirements: AWS, Terraform, Kubernetes, CI/CD, Python, Linux. Nice to have: Ansible."}


def _lines(section):
    return [ln.text for ln in section.lines]


# ---- picking ---------------------------------------------------------------------------------

def test_each_role_keeps_its_strongest_bullets_in_your_order_on_ties():
    t = builder.build(JOB, PROFILE, RESUME, BANK, per_role=2)
    # AWS + Terraform = 6 and Python + Linux = 6: a tie, so your own order in the bank decides
    assert _lines(t.experience[0]) == ["Provisioned AWS environments with Terraform.",
                                       "Ran Python jobs on Linux servers."]
    assert t.experience[0].left_out == 3


def test_unrelated_bullets_only_fill_a_role_up_to_two():
    t = builder.build(JOB, PROFILE, RESUME, BANK)
    assert len(t.experience[0].lines) == 3                                   # 3 match; phones/notes stay out
    assert _lines(t.experience[1]) == ["Resolved Tier 2 escalations for 300 users.",
                                       "Wrote PowerShell scripts for onboarding."]       # none match: your first 2


def test_projects_most_relevant_first_and_capped():
    t = builder.build(JOB, PROFILE, RESUME, BANK, max_projects=2)
    assert [s.role.title for s in t.projects] == ["k8s-zero-downtime-app", "aws-observability-stack"]


def test_skills_the_posting_asks_for_move_first_and_none_are_dropped():
    t = builder.build(JOB, PROFILE, RESUME, BANK)
    assert t.skills == ["AWS (EC2, S3)", "Terraform", "Docker", "Bash", "PowerShell"] and t.skills_asked == 2


def test_bullets_without_a_matching_role_are_reported_not_used():
    t = builder.build(JOB, PROFILE, RESUME, BANK)
    assert [b.text for b in t.unmatched] == ["Self-host Docker services.", "A bullet with no from at all."]


def test_the_ats_check_scores_only_what_is_on_the_page():
    full = builder.build(JOB, PROFILE, RESUME, BANK)
    assert {a.keyword.term for a in full.ats.asked if a.covered} >= {"AWS", "Linux", "Kubernetes"}
    thin = builder.build(JOB, PROFILE, RESUME, BANK, per_role=1)            # the Linux bullet still makes it
    lean = res.Resume(name="J", experience=[RESUME.experience[1]])
    none = builder.build(JOB, PROFILE, lean, BANK)
    assert none.ats.hard_skills < thin.ats.hard_skills <= full.ats.hard_skills


# ---- AI --------------------------------------------------------------------------------------

def test_only_green_rewrites_are_used():
    rewrites = {
        "Provisioned AWS environments with Terraform.": "Deployed AWS environments with Terraform.",        # ✅
        "Built CI/CD pipelines in GitHub Actions.": "Built CI/CD pipelines in GitHub Actions for 40 teams.",  # 🛑
        "Ran Python jobs on Linux servers.": "Ran Python jobs on Linux servers, seamlessly.",                # ⚠️
    }
    t = builder.build(JOB, PROFILE, RESUME, BANK, rephrase=lambda text, focus: rewrites.get(text, text))
    texts = _lines(t.experience[0])
    assert "Deployed AWS environments with Terraform." in texts
    assert "Built CI/CD pipelines in GitHub Actions." in texts                # blocked: original kept
    assert "Ran Python jobs on Linux servers." in texts                       # check: original kept...
    assert [ln.review.candidate for ln in t.suggestions] == ["Ran Python jobs on Linux servers, seamlessly."]
    assert t.tally["use"] >= 1 and t.tally["check"] == 1 and t.tally["blocked"] == 1


def test_ai_down_stops_asking_and_says_so():
    calls = []

    def down(text, focus):
        calls.append(text)
        raise http.FetchError("URLError: refused")
    t = builder.build(JOB, PROFILE, RESUME, BANK, rephrase=down)
    assert len(calls) == 1 and t.ai_note.startswith("Local AI unavailable")


# ---- PDF -------------------------------------------------------------------------------------

def test_plain_swaps_typography_and_flags_the_rest():
    assert pdf.plain("Jan 2023 – Present “ok” — it’s") == "Jan 2023 - Present \"ok\" - it's"
    assert pdf.plain("café") == "café" and pdf.plain("日本") == "??"


def test_pdf_has_real_text_in_standard_sections(tmp_path):
    t = builder.build(JOB, PROFILE, RESUME, BANK)
    path = pdf.write(t, tmp_path)
    assert path.name == "85-intermedia-devops-engineer-aws.pdf" and path.read_bytes()[:5] == b"%PDF-"
    reader = PdfReader(path)
    text = "\n".join(p.extract_text() for p in reader.pages)
    for expected in ("Jordan Example", "SUMMARY", "SKILLS", "EXPERIENCE", "PROJECTS", "EDUCATION",
                     "CERTIFICATIONS", "Cloud Engineer | Acme Cloud", "Jan 2023 - Present",
                     "Ran Python jobs on Linux servers."):
        assert expected in text
    assert "Answered phones" not in text and len(reader.pages) == 1
    assert reader.metadata.title == "Jordan Example - Resume"


def test_near_copies_within_a_role_are_dropped():
    bank = [Bullet("Two-tier app on Kubernetes with a GitHub Actions pipeline that lints, tests, scans and deploys "
                   "on every push.", "k8s-zero-downtime-app"),
            Bullet("Built CI/CD pipelines in GitHub Actions that lint, test, scan with Trivy and push images.",
                   "k8s-zero-downtime-app")]
    t = builder.build(JOB, PROFILE, RESUME, bank)
    k8s = next(s for s in t.projects if s.role.title == "k8s-zero-downtime-app")
    assert len(k8s.lines) == 1 and t.duplicates == [bank[1].text]


def test_bullets_are_real_text_with_one_punctuation_rule(tmp_path):
    t = builder.build(JOB, PROFILE, RESUME, BANK)
    text = PdfReader(io.BytesIO(pdf.render(t).data)).pages[0].extract_text()
    assert "· Provisioned AWS environments with Terraform" in text          # a parser sees the bullet
    assert "Provisioned AWS environments with Terraform." in text           # most end with "." -> all do
    assert pdf.ending("Did a thing.", False) == "Did a thing" and pdf.ending("Did it", True) == "Did it."


def test_long_resumes_are_fitted_to_one_page_and_say_how(tmp_path):
    many = res.Resume(name="J", skills=[f"Skill {i}" for i in range(60)] + ["AWS"],
                      experience=[res.Role(f"Role {i}", "Co", "", "2020") for i in range(9)],
                      projects=[res.Role(f"p{i}") for i in range(3)])
    topics = ["Migrated billing databases onto AWS RDS with zero downtime during a weekend cutover window",
              "Wrote Terraform modules that every product team now reuses for networking and storage setup",
              "Moved forty services onto Kubernetes, cutting monthly compute spending by roughly a third",
              "Automated nightly Python reports that replaced a manual spreadsheet process for finance staff"]
    bank = [Bullet(f"{topic} (role {i}).", f"Co, Role {i}") for i in range(9) for topic in topics]
    bank += [Bullet(f"Built project {i} on AWS with Terraform, Kubernetes and CI/CD.", f"p{i}") for i in range(3)]
    bank += [Bullet(f"Wrote Python for project {i} on Linux.", f"p{i}") for i in range(3)]
    t = builder.build(JOB, PROFILE, many, bank)
    out = pdf.render(t)
    assert out.pages == 1 and out.notes[0] == "text set at 90% size to fit one page"
    assert any("skill(s) the posting doesn't ask for" in n for n in out.notes)
    assert "AWS" in PdfReader(io.BytesIO(out.data)).pages[0].extract_text()        # asked-for skills stay


def test_empty_sections_are_left_out(tmp_path):
    t = builder.build(JOB, PROFILE, res.Resume(name="J", skills=["AWS"]), [])
    text = PdfReader(io.BytesIO(pdf.render(t).data)).pages[0].extract_text()
    assert "SKILLS" in text and "EXPERIENCE" not in text and "PROJECTS" not in text


# ---- CLI and web -----------------------------------------------------------------------------

@pytest.fixture
def env(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("JOBTRAIL_DATA", str(data))
    s = Store(data / "jobtrail.db")
    s.save("cloud-devops", [Job("rss", "Intermedia", "a", JOB["title"], JOB["url"], description=JOB["description"])])
    s.close()
    details, bank = tmp_path / "resume.yml", tmp_path / "bullets.yml"
    res.save_resume(RESUME, details)
    res.save_bullets(BANK, bank)
    return {"tmp": tmp_path, "data": data, "resume": str(details), "bank": str(bank)}


def _cli(env, *extra):
    return cli.main(["resume", "1", "--resume", env["resume"], "--bullets", env["bank"], *extra])


def test_cli_resume_builds_a_pdf_and_explains_it(env, capsys):
    assert _cli(env) == 0
    out = capsys.readouterr().out
    assert "✓ Tailored resume for #1 DevOps Engineer - AWS at Intermedia" in out
    assert "ATS on the finished resume: hard skills" in out and "Cloud Engineer: 3 bullet(s) (2 left out)" in out
    assert "skills: 2 the posting asks for moved to the front" in out and "one page:" not in out
    assert "2 bullet(s) aren't tied to a role or project" in out and "(from: home lab)" in out
    assert (env["data"] / "resumes" / "1-intermedia-devops-engineer-aws.pdf").is_file()


def test_cli_resume_problems(env, capsys, tmp_path):
    assert cli.main(["resume", "1", "--resume", str(tmp_path / "none.yml"), "--bullets", env["bank"]]) == 1
    assert "No resume details" in capsys.readouterr().out
    assert cli.main(["resume", "7", "--resume", env["resume"], "--bullets", env["bank"]]) == 1
    assert "No job #7" in capsys.readouterr().out
    assert _cli(env, "--ai") == 0
    assert "AI needs OLLAMA_URL" in capsys.readouterr().out


def test_cli_resume_with_ai_reports_the_tally(env, capsys, monkeypatch):
    from jobtrail import ai
    monkeypatch.setenv("OLLAMA_URL", "http://localhost:11434")
    monkeypatch.setattr(ai, "rephrase", lambda b, f, u, m: b + " seamlessly")
    assert _cli(env, "--ai") == 0
    out = capsys.readouterr().out
    assert "⚠️ kept your original" in out and "⚠️  suggestion:" in out


def test_web_build_preview_and_download(env):
    app = create_app(bullets_path=env["bank"], resume_path=env["resume"])
    c, csrf = app.test_client(), app.config["CSRF_TOKEN"]
    assert "Build tailored resume" in c.get("/job/1").get_data(as_text=True)
    assert "No tailored resume yet" in c.get("/job/1/resume", follow_redirects=True).get_data(as_text=True)
    assert c.get("/job/1/resume.pdf").status_code == 404
    page = c.post("/job/1/resume", data={"csrf": csrf}, follow_redirects=True).get_data(as_text=True)
    assert "Tailored resume: DevOps Engineer - AWS at Intermedia" in page and "ATS check on the finished resume" in page
    assert "2 bullet(s) weren" in page and "Ran Python jobs on Linux servers." in page
    dl = c.get("/job/1/resume.pdf")
    assert dl.status_code == 200 and dl.mimetype == "application/pdf" and dl.data[:5] == b"%PDF-"
    assert c.post("/job/1/resume", data={}).status_code == 400                   # CSRF


def test_web_build_without_details_points_to_my_resume(env, tmp_path):
    app = create_app(bullets_path=env["bank"], resume_path=str(tmp_path / "none.yml"))
    page = app.test_client().post("/job/1/resume", data={"csrf": app.config["CSRF_TOKEN"]},
                                  follow_redirects=True).get_data(as_text=True)
    assert "Add your resume details first" in page
