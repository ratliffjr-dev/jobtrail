import pytest

from jobtrail import cli
from jobtrail.models import Job
from jobtrail.store import Store
from jobtrail.web import HOST, create_app

POSTING = "Kubernetes on AWS with Terraform. Linux and Ansible."


@pytest.fixture
def env(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("JOBTRAIL_DATA", str(data))
    s = Store(data / "jobtrail.db")
    s.save("cloud-devops", [
        Job("rss", "Intermedia", "a", "DevOps Engineer - AWS", "https://jobs.example/a", remote=True,
            description=POSTING),
        Job("greenhouse", "evil", "b", "<script>alert(1)</script> Engineer", "https://jobs.example/b"),
    ])
    s.close()
    bank = tmp_path / "bullets.yml"
    bank.write_text("bullets:\n  - Wrote Terraform modules for 3 VPCs.\n")
    app = create_app(bullets_path=str(bank))
    app.config["TESTING"] = True
    return {"app": app, "client": app.test_client(), "csrf": app.config["CSRF_TOKEN"], "data": data}


def _page(resp):
    return resp.get_data(as_text=True)


# ---- safety ------------------------------------------------------------------

def test_binds_to_127_0_0_1_only(monkeypatch, tmp_path):
    from flask import Flask
    monkeypatch.setenv("JOBTRAIL_DATA", str(tmp_path))
    seen = {}
    monkeypatch.setattr(Flask, "run", lambda self, **kw: seen.update(kw))
    assert cli.main(["web", "--port", "5123"]) == 0
    assert HOST == "127.0.0.1" and seen["host"] == "127.0.0.1" and seen["port"] == 5123
    assert seen["debug"] is False                      # the debugger would allow running code


@pytest.mark.parametrize("host", ["evil.example", "192.168.1.20", "attacker.localhost.example"])
def test_requests_for_other_hostnames_are_refused(env, host):
    assert env["client"].get("/", headers={"Host": host}).status_code == 400


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1:5000", "localhost:5000"])
def test_local_hostnames_are_served(env, host):
    assert env["client"].get("/", headers={"Host": host}).status_code == 200


def test_forms_without_the_token_are_refused(env):
    c = env["client"]
    assert c.post("/job/1/move", data={"status": "tailoring"}).status_code == 400
    assert c.post("/job/1/move", data={"status": "tailoring", "csrf": "wrong"}).status_code == 400
    assert c.post("/job/1/packet", data={}).status_code == 400


def test_page_text_is_escaped(env):
    page = _page(env["client"].get("/"))
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page


# ---- pages -------------------------------------------------------------------

def test_jobs_page_lists_filters_and_searches(env):
    c = env["client"]
    page = _page(c.get("/"))
    assert "DevOps Engineer - AWS" in page and "🔍 found <b>2</b>" in page
    assert "Intermedia" not in _page(c.get("/?q=evil"))
    assert "No jobs here yet" in _page(c.get("/?status=applied"))
    assert "DevOps Engineer - AWS" in _page(c.get("/?status=nonsense"))     # bad filter is ignored


def test_job_page_shows_match_moves_and_history(env):
    page = _page(env["client"].get("/job/1"))
    assert "Open the real posting" in page and 'href="https://jobs.example/a"' in page
    assert "of the posting's keyword weight is covered" in page
    assert "✅ Terraform" in page and "➖ AWS" in page
    assert 'value="tailoring"' in page and 'value="withdrawn"' in page
    assert env["client"].get("/job/99").status_code == 404


def test_move_with_token_records_and_flashes(env):
    c = env["client"]
    r = c.post("/job/1/move", data={"status": "offer", "csrf": env["csrf"]}, follow_redirects=True)
    assert "Can&#39;t move #1 from found to offer" in _page(r)
    r = c.post("/job/1/move", data={"status": "tailoring", "note": "picked", "csrf": env["csrf"]},
               follow_redirects=True)
    page = _page(r)
    assert "#1: found → 🧵 tailoring" in page and "“picked”" in page


def test_packet_flow(env):
    c = env["client"]
    r = c.get("/job/1/packet", follow_redirects=True)
    assert "No packet yet in this session" in _page(r)
    r = c.post("/job/1/packet", data={"csrf": env["csrf"]}, follow_redirects=True)
    page = _page(r)
    assert "Review packet: DevOps Engineer - AWS at Intermedia" in page
    assert "#1: found → 🧵 tailoring" in page and "#1: tailoring → 👀 ready_for_review" in page
    assert "jobtrail never submits applications" in page and "I applied (on their site)" in page
    assert (env["data"] / "packets" / "1-intermedia-devops-engineer-aws.md").is_file()
    dl = c.get("/job/1/packet.md")
    assert dl.status_code == 200 and "attachment" in dl.headers["Content-Disposition"]
    assert dl.get_data(as_text=True).startswith("# Review packet")
    assert c.get("/job/2/packet.md").status_code == 404


def test_packet_with_ai_and_missing_url(env, monkeypatch):
    from jobtrail import ai
    c = env["client"]
    page = _page(c.post("/job/1/packet", data={"csrf": env["csrf"], "ai": "on"}, follow_redirects=True))
    assert "AI needs OLLAMA_URL" in page
    monkeypatch.setenv("OLLAMA_URL", "http://localhost:11434")
    monkeypatch.setattr(ai, "rephrase", lambda b, f, u, m: "Wrote Terraform modules for 30 VPCs.")
    page = _page(c.post("/job/1/packet", data={"csrf": env["csrf"], "ai": "on"}, follow_redirects=True))
    assert "🛑 blocked" in page and "adds the number 30" in page


def test_missing_bank_is_explained(env, tmp_path):
    app = create_app(bullets_path=str(tmp_path / "missing.yml"))
    c = app.test_client()
    assert "No bullet bank" in _page(c.get("/job/1"))
    r = c.post("/job/1/packet", data={"csrf": app.config["CSRF_TOKEN"]}, follow_redirects=True)
    assert "No bullet bank" in _page(r)


def test_download_works_with_a_relative_data_folder(env, monkeypatch, tmp_path):
    # .env.example uses JOBTRAIL_DATA=./data. A relative path once made Flask look for the
    # packet inside the jobtrail/web package (500 error). data_dir() now resolves it.
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("JOBTRAIL_DATA", "./data")
    c = env["client"]
    c.post("/job/1/packet", data={"csrf": env["csrf"]})
    dl = c.get("/job/1/packet.md")
    assert dl.status_code == 200 and dl.get_data(as_text=True).startswith("# Review packet")


def test_pages_have_a_favicon(env):
    assert 'rel="icon"' in _page(env["client"].get("/"))
