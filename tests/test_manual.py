import io

import pytest

from jobtrail import cli, manual, packet
from jobtrail.bullets import Bullet
from jobtrail.profiles import load_profile
from jobtrail.store import Store
from jobtrail.web import create_app

URL = "https://weworkremotely.com/remote-jobs/gitlab-customer-success-architect"
DESC = "Practical understanding of Git.\n\n\n   Working knowledge of CI/CD and DevSecOps.   \n"


# ---- cleaning and validation -------------------------------------------------

def test_clean_url_drops_tracking_but_keeps_the_rest():
    raw = URL + "?utm_source=rss&utm_medium=feed&ref=abc&UTM_Campaign=x#apply"
    assert manual.clean_url(raw) == URL + "?ref=abc"
    assert manual.clean_url(URL) == URL


def test_clean_text_tidies_a_paste():
    assert manual.clean_text(DESC) == "Practical understanding of Git.\n\nWorking knowledge of CI/CD and DevSecOps."


def test_make_job_builds_a_manual_job():
    job = manual.make_job("  Customer Success  Architect ", "GitLab", URL + "?utm_source=x", DESC, "Remote, US")
    assert job.source == "manual" and job.title == "Customer Success Architect" and job.company == "GitLab"
    assert job.url == URL and job.remote is True and job.posted_at          # date added
    assert "DevSecOps" in job.description


def test_same_link_means_same_job_even_with_different_tracking():
    a = manual.make_job("T", "C", URL + "?utm_source=rss")
    b = manual.make_job("T", "C", URL + "?utm_campaign=mail")
    assert a.id == b.id


@pytest.mark.parametrize("url", ["", "weworkremotely.com/x", "ftp://x.com/a", "javascript:alert(1)", "https://"])
def test_bad_links_are_refused(url):
    with pytest.raises(manual.ManualError, match="url: required"):
        manual.make_job("T", "C", url)


def test_every_problem_is_listed_at_once():
    with pytest.raises(manual.ManualError) as err:
        manual.make_job(" ", "", "nope", "x" * (manual.MAX_DESCRIPTION + 1))
    msg = str(err.value)
    assert "title: required" in msg and "company: required" in msg and "url: required" in msg and "too long" in msg


def test_remote_flag_wins_over_guessing():
    assert manual.make_job("T", "C", URL, location="Baltimore, MD").remote is False
    assert manual.make_job("T", "C", URL, location="Baltimore, MD", remote=True).remote is True


# ---- storing -----------------------------------------------------------------

def test_add_then_add_again_returns_the_same_number(tmp_path):
    s = Store(tmp_path / "t.db")
    job = manual.make_job("Customer Success Architect", "GitLab", URL, DESC)
    assert manual.add(s, "cloud-devops", job) == (1, True)
    assert manual.add(s, "cloud-devops", job) == (1, False)
    assert s.by_ref(1)["status"] == "found" and s.by_ref(1)["source"] == "manual"
    with pytest.raises(manual.ManualError, match="No profile"):
        manual.add(s, "nope", job)
    s.close()


def test_a_manual_job_works_with_packets(tmp_path):
    s = Store(tmp_path / "t.db")
    ref, _ = manual.add(s, "cloud-devops", manual.make_job("Customer Success Architect", "GitLab", URL, DESC))
    p = packet.build(s.by_ref(ref), load_profile("cloud-devops"), [Bullet("Built CI/CD pipelines with Git.")])
    assert [k.term for k in p.covered] == ["CI/CD", "Git"] and p.percent == 100
    s.close()


# ---- CLI ---------------------------------------------------------------------

@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBTRAIL_DATA", str(tmp_path / "data"))
    return tmp_path


def _add(*extra):
    return cli.main(["add", "--profile", "cloud-devops", "--title", "Customer Success Architect",
                     "--company", "GitLab", "--url", URL + "?utm_source=rss", *extra])


def test_cli_add_with_description_then_duplicate(data, capsys):
    assert _add("--description", DESC, "--remote") == 0
    out = capsys.readouterr().out
    assert "✓ Added #1 Customer Success Architect at GitLab (manual, cloud-devops)" in out
    assert f"link: {URL}\n" in out and "jobtrail tailor --profile cloud-devops --job 1" in out
    assert _add("--description", DESC) == 0
    assert "• Already stored as #1" in capsys.readouterr().out


def test_cli_add_from_file_and_from_a_pipe(data, capsys, monkeypatch):
    f = data / "posting.txt"
    f.write_text(DESC)
    assert _add("--file", str(f)) == 0
    assert "✓ Added #1" in capsys.readouterr().out
    monkeypatch.setattr("sys.stdin", io.StringIO(DESC))
    assert cli.main(["add", "--profile", "cloud-devops", "--title", "Other", "--company", "GitLab",
                     "--url", URL + "/other"]) == 0
    assert "✓ Added #2" in capsys.readouterr().out


def test_cli_add_errors(data, capsys):
    assert _add("--file", str(data / "missing.txt")) == 1
    assert "Can't read" in capsys.readouterr().out
    assert cli.main(["add", "--profile", "cloud-devops", "--title", "T", "--company", "C", "--url", "nope",
                     "--description", ""]) == 1
    assert "url: required" in capsys.readouterr().out
    assert _add("--description", "") == 0
    assert "No description saved" in capsys.readouterr().out


# ---- web ---------------------------------------------------------------------

@pytest.fixture
def web(data):
    app = create_app(bullets_path=str(data / "none.yml"))
    return app.test_client(), app.config["CSRF_TOKEN"]


def test_web_add_form(web):
    client, csrf = web
    page = client.get("/add").get_data(as_text=True)
    assert "Add a job" in page and '<option value="cloud-devops"' in page and "never downloads the page" in page
    assert "＋ Add a job" in client.get("/").get_data(as_text=True)


def test_web_add_saves_and_opens_the_job(web):
    client, csrf = web
    form = {"csrf": csrf, "profile": "cloud-devops", "title": "Customer Success Architect", "company": "GitLab",
            "url": URL + "?utm_source=x", "description": DESC, "remote": "on"}
    r = client.post("/add", data=form)
    assert r.status_code == 302 and r.headers["Location"].endswith("/job/1")
    page = client.get("/job/1").get_data(as_text=True)
    assert "Added #1 Customer Success Architect at GitLab." in page and f'href="{URL}"' in page


def test_web_add_shows_problems_and_keeps_what_you_typed(web):
    client, csrf = web
    form = {"csrf": csrf, "profile": "cloud-devops", "title": "Kept title", "company": "", "url": "javascript:alert(1)"}
    page = client.post("/add", data=form).get_data(as_text=True)
    assert "company: required" in page and "url: required" in page and 'value="Kept title"' in page
    assert client.post("/add", data={**form, "csrf": "bad"}).status_code == 400
