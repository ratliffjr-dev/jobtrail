import io
import zipfile
from pathlib import Path

import pytest

from jobtrail import http, importer
from jobtrail import resume as res
from jobtrail.bullets import Bullet, load_bullets
from jobtrail.web import create_app

FIXTURE = Path(__file__).parent / "fixtures" / "sample_resume.pdf"
TEXT = """Jordan Example
Baltimore, MD | jordan@example.com | (410) 555-0134 | linkedin.com/in/jordan-example | github.com/jordanex

SUMMARY
Cloud engineer who builds CI/CD pipelines on AWS.

PROFESSIONAL EXPERIENCE
Cloud Engineer
Acme Cloud | Remote | Jan 2023 – Present
• Provisioned AWS environments with Terraform, cutting setup time from days to hours
• Built CI/CD pipelines in GitHub Actions that lint, test and push Docker images on every
merge, with Trivy scans as a gate.
IT Support Specialist – Example Consulting, Laurel, MD   Jun 2019 – Dec 2022
• Resolved Tier 2 escalations for 300 users.

PROJECTS
k8s-zero-downtime-app
• Deployed a containerized app to Kubernetes with rolling updates.

SKILLS
Cloud: AWS, Terraform | Docker
Languages: Python, Bash

EDUCATION
B.S. Computer Science, Example State University

CERTIFICATIONS
AWS Certified Cloud Practitioner
"""


def _docx(paragraphs, extra_xml=b""):
    """A minimal .docx: (text, is_list_item) paragraphs."""
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    numbered = '<w:pPr><w:numPr><w:ilvl w:val="0"/></w:numPr></w:pPr>'
    body = "".join(f"<w:p>{numbered if is_list else ''}<w:r><w:t>{text}</w:t></w:r></w:p>"
                   for text, is_list in paragraphs)
    xml = (extra_xml or f'<?xml version="1.0"?><w:document {w}><w:body>{body}</w:body></w:document>'.encode())
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


# ---- resume.yml ------------------------------------------------------------------------------

def test_resume_round_trip_and_backup(tmp_path):
    r = res.Resume(name="Jordan", skills=["AWS"], experience=[res.Role("Cloud Engineer", "Acme", "", "2023")])
    path = tmp_path / "resume.yml"
    res.save_resume(r, path)
    assert res.load_resume(path) == r and not (tmp_path / "resume.yml.bak").exists()
    res.save_resume(res.Resume(name="Jordan 2"), path)
    assert (tmp_path / "resume.yml.bak").exists() and res.load_resume(path).name == "Jordan 2"
    assert r.experience[0].key == "Acme, Cloud Engineer"


def test_resume_errors(tmp_path):
    with pytest.raises(res.ResumeError, match="Upload your resume in the web app"):
        res.load_resume(tmp_path / "none.yml")
    with pytest.raises(res.ResumeError, match="experience\\[0\\]"):
        res.parse_resume({"experience": ["not a mapping"]})
    assert res.load_resume(Path(__file__).parents[1] / "profiles" / "example" / "resume.yml").name


def test_merge_bullets_ignores_case_spacing_and_final_period():
    merged, added, dup = res.merge_bullets([Bullet("Built  CI/CD pipelines.")],
                                           [Bullet("built ci/cd pipelines"), Bullet("Wrote Terraform.")])
    assert (added, dup) == (1, 1) and [b.text for b in merged] == ["Built  CI/CD pipelines.", "Wrote Terraform."]


# ---- extracting text -------------------------------------------------------------------------

def test_pdf_text_comes_out():
    text = importer.extract_text("resume.pdf", FIXTURE.read_bytes())
    assert "Jordan Example" in text and "Acme Cloud" in text


def test_docx_text_keeps_list_items_as_bullets():
    data = _docx([("Jordan Example", False), ("EXPERIENCE", False), ("Cloud Engineer | Acme", False),
                  ("Built CI/CD pipelines in GitHub Actions for every service we ran.", True)])
    assert "• Built CI/CD pipelines" in importer.extract_text("cv.docx", data)


@pytest.mark.parametrize("name, data, message", [
    ("cv.pdf", b"", "empty"),
    ("cv.txt", b"hello there " * 10, "Upload a PDF or a Word .docx"),
    ("cv.doc", b"\xd0\xcf\x11\xe0 old word", "Old Word .doc files"),
    ("cv.docx", b"PK not really a zip", "doesn't look like a Word .docx"),
    ("cv.pdf", b"%PDF-1.7 garbage", "Couldn't read this PDF"),
    ("cv.docx", b"PK" + b"x" * 10, "doesn't look like"),
])
def test_bad_files_get_plain_messages(name, data, message):
    with pytest.raises(importer.ImportError_, match=message):
        importer.extract_text(name, data)


def test_size_and_zip_bomb_limits(monkeypatch):
    with pytest.raises(importer.ImportError_, match="the limit is 5 MB"):
        importer.extract_text("cv.pdf", b"%PDF-" + b"0" * importer.MAX_BYTES)
    monkeypatch.setattr(importer, "MAX_DOCX_XML", 100)
    with pytest.raises(importer.ImportError_, match="unusually large"):
        importer.extract_text("cv.docx", _docx([("x" * 500, False)]))


def test_docx_with_an_xml_entity_attack_is_refused():
    evil = (b'<?xml version="1.0"?><!DOCTYPE d [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
            b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">&x;</w:document>')
    with pytest.raises(importer.ImportError_, match="Couldn't read this Word file"):
        importer.extract_text("cv.docx", _docx([], extra_xml=evil))


def test_a_scanned_image_pdf_says_so(monkeypatch):
    monkeypatch.setattr(importer, "_pdf_text", lambda data: "  ")
    with pytest.raises(importer.ImportError_, match="scanned image"):
        importer.extract_text("cv.pdf", b"%PDF-1.7")


# ---- rules -----------------------------------------------------------------------------------

def test_rules_find_contact_roles_bullets_and_sections():
    d = importer.parse(TEXT)
    r = d.resume
    assert (r.name, r.email, r.phone, r.location) == ("Jordan Example", "jordan@example.com",
                                                      "(410) 555-0134", "Baltimore, MD")
    assert r.links == ["linkedin.com/in/jordan-example", "github.com/jordanex"]
    assert r.summary == "Cloud engineer who builds CI/CD pipelines on AWS."
    assert [(x.title, x.company, x.location, x.dates) for x in r.experience] == [
        ("Cloud Engineer", "Acme Cloud", "Remote", "Jan 2023 – Present"),
        ("IT Support Specialist", "Example Consulting", "Laurel, MD", "Jun 2019 – Dec 2022")]
    assert d.bullets[0][1] == ("Built CI/CD pipelines in GitHub Actions that lint, test and push Docker images "
                               "on every merge, with Trivy scans as a gate.")          # wrapped line joined
    assert len(d.bullets[0]) == 2 and len(d.bullets[1]) == 1
    assert r.projects[0].title == "k8s-zero-downtime-app" and len(d.project_bullets[0]) == 1
    assert r.skills == ["AWS", "Terraform", "Docker", "Python", "Bash"]          # labels dropped
    assert r.education == ["B.S. Computer Science, Example State University"]
    assert r.certifications == ["AWS Certified Cloud Practitioner"] and d.bullet_count == 4


def test_skills_on_one_long_line_with_labels_and_parentheses():
    # how a real PDF's Skills section came out: every category run together on one line
    line = ("Linux & Scripting: Linux administration, Python, Bash, CI/CD & Version Control: GitHub Actions, Git, "
            "Automation & Cloud: Terraform, AWS (EC2, S3, VPC, IAM, Lambda, CloudFront) | Monitoring: Prometheus")
    assert importer.split_skills(line) == ["Linux administration", "Python", "Bash", "GitHub Actions", "Git",
                                           "Terraform", "AWS (EC2, S3, VPC, IAM, Lambda, CloudFront)", "Prometheus"]


def test_skills_wrapped_across_lines_stay_whole():
    d = importer.parse("Jordan\nSKILLS\nPython, AWS (EC2, S3, VPC,\nIAM, Lambda), Docker\nLanguages: Bash")
    assert d.resume.skills == ["Python", "AWS (EC2, S3, VPC, IAM, Lambda)", "Docker", "Bash"]


def test_resumes_without_bullet_characters():
    # some PDFs (jobtrail's own, before this fix) draw bullets as shapes, so the text has no "•"
    text = ("Jordan Example\njordan@example.com\nEXPERIENCE\nCloud Engineer | Acme Cloud Jan 2023 - Present\n"
            "Washington, DC\nManage AWS network configuration in Terraform across roughly 40 instances, cutting\n"
            "errors by 30%\nBuilt CI/CD pipelines that are live today\nIT Support | Example Co Jun 2019 - Dec 2022\n"
            "Resolved Tier 2 escalations for 300 users\nPROJECTS\nk8s-zero-downtime-app\n"
            "Two-tier app on Kubernetes with a GitHub Actions pipeline that deploys on every\n"
            "push. Verified with a rolling restart\nwotd\nSelf-hosted notification service in Python")
    d = importer.parse(text)
    assert [(r.title, r.company, r.location) for r in d.resume.experience] == [
        ("Cloud Engineer", "Acme Cloud", "Washington, DC"), ("IT Support", "Example Co", "")]
    assert d.bullets == [["Manage AWS network configuration in Terraform across roughly 40 instances, cutting "
                          "errors by 30%", "Built CI/CD pipelines that are live today"],
                         ["Resolved Tier 2 escalations for 300 users"]]
    assert [r.title for r in d.resume.projects] == ["k8s-zero-downtime-app", "wotd"]
    assert d.project_bullets[0] == ["Two-tier app on Kubernetes with a GitHub Actions pipeline that deploys on "
                                    "every push. Verified with a rolling restart"]


def test_the_real_pdf_parses_the_same_way():
    d = importer.import_resume("resume.pdf", FIXTURE.read_bytes())
    assert [x.company for x in d.resume.experience] == ["Acme Cloud", "Example Consulting"] and d.bullet_count == 6


def test_no_experience_section_is_noted():
    d = importer.parse("Jordan\njordan@example.com\nSKILLS\nPython")
    assert "No Experience section" in d.notes[0]


def test_bullets_without_a_role_are_kept_not_lost():
    d = importer.parse("Jordan\nEXPERIENCE\n• Did a thing for a long time.\n• Did another.")
    assert d.loose == ["Did a thing for a long time.", "Did another."]


# ---- local AI, verbatim-checked --------------------------------------------------------------

AI_REPLY = {"name": "Jordan Example", "email": "jordan@example.com", "skills": ["AWS", "Kubernetes wizardry"],
            "experience": [{"title": "Cloud Engineer", "company": "Acme Cloud", "dates": "Jan 2023 – Present",
                            "bullets": ["Provisioned AWS environments with Terraform, cutting setup time from days to hours",
                                        "Led a team of 12 engineers",                       # invented
                                        "Resolved Tier 2 escalations for 300 users.",
                                        "Deployed a containerized app to Kubernetes with rolling updates.",
                                        "Built CI/CD pipelines in GitHub Actions that lint, test and push Docker images on every merge, with Trivy scans as a gate."]}]}


def test_ai_can_sort_but_never_invent():
    d = importer.ai_parse(TEXT, lambda prompt: AI_REPLY)
    assert d.method == "ai" and d.resume.skills == ["AWS"]
    assert "Led a team of 12 engineers" not in d.bullets[0] and len(d.bullets[0]) == 4
    assert "2 line(s) it returned weren't in your file word for word" in d.notes[0]


def test_import_uses_ai_only_when_it_keeps_as_many_bullets():
    d = importer.import_resume("resume.pdf", FIXTURE.read_bytes(), ask=lambda p: AI_REPLY)
    assert d.method == "rules" and "found fewer bullets (2) than the rules (6)" in d.notes[-1]
    rich = {"experience": [{"title": "X", "bullets": AI_REPLY["experience"][0]["bullets"] * 2}]}
    d = importer.import_resume("resume.pdf", FIXTURE.read_bytes(),
                               ask=lambda p: {"experience": [{"title": "Cloud Engineer", "bullets": [
                                   "Provisioned AWS environments with Terraform, cutting setup time from days to hours",
                                   "Set up Prometheus and Grafana monitoring with alerts and runbooks.",
                                   "Resolved Tier 2 escalations for 300 users across Windows and Active Directory.",
                                   "Wrote PowerShell scripts to automate account onboarding.",
                                   "Deployed a containerized app to Kubernetes with rolling updates for zero-downtime releases.",
                                   "Cloud engineer who builds CI/CD pipelines and observable infrastructure on AWS."]}]})
    assert d.method == "ai" and d.bullet_count == 6 and rich


def test_ai_unavailable_falls_back_to_rules():
    def down(prompt):
        raise http.FetchError("URLError: refused")
    d = importer.import_resume("resume.pdf", FIXTURE.read_bytes(), ask=down)
    assert d.method == "rules" and "Local AI unavailable" in d.notes[-1]


def test_ollama_json_asks_for_json_and_checks_the_reply():
    sent = {}

    def post(url, payload):
        sent.update(payload)
        return {"response": '{"name": "Jordan"}'}
    assert importer.ollama_json("http://localhost:11434", "m", post)("hi") == {"name": "Jordan"}
    assert sent["format"] == "json" and sent["options"]["temperature"] == 0
    with pytest.raises(http.FetchError, match="valid JSON"):
        importer.ollama_json("u", "m", lambda u, p: {"response": "not json"})("hi")
    with pytest.raises(http.FetchError, match="JSON object"):
        importer.ai_parse(TEXT, lambda p: ["a list"])


# ---- web -------------------------------------------------------------------------------------

@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBTRAIL_DATA", str(tmp_path / "data"))
    bank = tmp_path / "bullets.yml"
    bank.write_text("bullets:\n  - text: Self-host Docker services.\n    from: home lab\n")
    app = create_app(bullets_path=str(bank), resume_path=str(tmp_path / "resume.yml"))
    return {"c": app.test_client(), "csrf": app.config["CSRF_TOKEN"], "tmp": tmp_path, "bank": bank, "app": app}


def _upload(web, data=None, name="resume.pdf", **extra):
    data = FIXTURE.read_bytes() if data is None else data
    form = {"csrf": web["csrf"], "file": (io.BytesIO(data), name), **extra}
    return web["c"].post("/resume/upload", data=form, content_type="multipart/form-data", follow_redirects=True)


def test_resume_page_and_nav(web):
    page = web["c"].get("/resume").get_data(as_text=True)
    assert "No resume details yet" in page and "You already have 1 bullets" in page and "My resume</a>" in page


def test_upload_review_save_then_reupload(web):
    page = _upload(web).get_data(as_text=True)
    assert "Review your imported resume" in page and 'value="Acme Cloud"' in page and "Sorted by rules" in page
    form = {k: v for k, v in _review_form(page).items()}
    page = web["c"].post("/resume/save", data={"csrf": web["csrf"], **form}, follow_redirects=True)
    assert "6 new bullet(s) added to your bank, 0 were already there" in page.get_data(as_text=True)
    saved = res.load_resume(web["tmp"] / "resume.yml")
    assert saved.name == "Jordan Example" and saved.experience[1].company == "Example Consulting"
    bank = load_bullets(web["bank"])
    assert bank[0].context == "home lab" and len(bank) == 7                    # existing bullet kept
    assert {b.context for b in bank[1:]} >= {"Acme Cloud, Cloud Engineer", "k8s-zero-downtime-app"}
    _upload(web)
    page = web["c"].post("/resume/save", data={"csrf": web["csrf"], **form}, follow_redirects=True)
    assert "0 new bullet(s) added to your bank, 6 were already there" in page.get_data(as_text=True)
    assert (web["tmp"] / "bullets.yml.bak").exists()


def _review_form(page):
    """Pull every input/textarea value out of the rendered review form, like a browser would."""
    import html
    import re
    fields = {m.group(1): html.unescape(m.group(2)) for m in re.finditer(r'name="([^"]+)" value="([^"]*)"', page)}
    fields.update({m.group(1): html.unescape(m.group(2))
                   for m in re.finditer(r'<textarea name="([^"]+)"[^>]*>(.*?)</textarea>', page, re.S)})
    fields.pop("csrf", None)
    return fields


def test_saving_keeps_skills_with_commas_in_parentheses_whole(web):
    page = _upload(web).get_data(as_text=True)
    form = {**_review_form(page), "skills": "AWS (EC2, S3, VPC), Terraform\nPython"}
    web["c"].post("/resume/save", data={"csrf": web["csrf"], **form})
    assert res.load_resume(web["tmp"] / "resume.yml").skills == ["AWS (EC2, S3, VPC)", "Terraform", "Python"]


def test_edit_mode_is_the_truth_for_the_roles_it_shows(web):
    page = _upload(web).get_data(as_text=True)
    web["c"].post("/resume/save", data={"csrf": web["csrf"], **_review_form(page)})
    page = web["c"].get("/resume/edit", follow_redirects=True).get_data(as_text=True)
    assert "Edit your details" in page
    form = _review_form(page)
    assert "Provisioned AWS environments" in form["exp0_bullets"]
    form["exp0_bullets"] = form["exp0_bullets"].splitlines()[0]                 # delete the second bullet
    web["c"].post("/resume/save", data={"csrf": web["csrf"], **form})
    bank = load_bullets(web["bank"])
    acme = [b for b in bank if b.context == "Acme Cloud, Cloud Engineer"]
    assert len(acme) == 1 and any(b.context == "home lab" for b in bank)        # other roles untouched


def test_upload_problems(web):
    assert web["c"].get("/resume/review").status_code == 302                    # nothing to review yet
    assert "Choose a PDF" in web["c"].post("/resume/upload", data={"csrf": web["csrf"]},
                                           follow_redirects=True).get_data(as_text=True)
    assert "Upload a PDF or a Word .docx" in _upload(web, b"hello " * 20, "cv.txt").get_data(as_text=True)
    assert "AI sorting needs OLLAMA_URL" in _upload(web, ai="on").get_data(as_text=True)
    r = web["c"].post("/resume/upload", data={"file": (io.BytesIO(b"x"), "a.pdf")}, content_type="multipart/form-data")
    assert r.status_code == 400                                                 # no CSRF token
    big = {"csrf": web["csrf"], "file": (io.BytesIO(b"0" * (7 * 1024 * 1024)), "big.pdf")}
    assert web["c"].post("/resume/upload", data=big, content_type="multipart/form-data").status_code == 413


def test_nothing_from_the_upload_is_kept_on_disk(web):
    _upload(web)
    names = {p.name for p in web["tmp"].rglob("*") if p.is_file()}
    assert "resume.pdf" not in names and not any(n.endswith(".pdf") for n in names)


def test_a_form_with_no_roles_never_silently_wipes_saved_ones(web):
    page = _upload(web).get_data(as_text=True)
    form = _review_form(page)
    web["c"].post("/resume/save", data={"csrf": web["csrf"], **form})
    emptied = {k: ("" if k.startswith(("exp", "proj")) and not k.endswith("_count") else v) for k, v in form.items()}
    _upload(web)                                               # back on a review page, as a person would be
    page = web["c"].post("/resume/save", data={"csrf": web["csrf"], **emptied}, follow_redirects=True)
    text = page.get_data(as_text=True)
    assert "Not saved: this would remove all 3 roles and projects" in text and "Yes, remove all" in text
    assert len(res.load_resume(web["tmp"] / "resume.yml").experience) == 2          # untouched
    web["c"].post("/resume/save", data={"csrf": web["csrf"], **emptied, "confirm_empty": "on"})
    assert res.load_resume(web["tmp"] / "resume.yml").experience == []              # only when confirmed
