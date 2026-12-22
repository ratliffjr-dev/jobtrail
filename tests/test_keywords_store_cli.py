import pytest

from jobtrail import cli, config, http, sources
from jobtrail.keywords import frequency, keywords_in
from jobtrail.models import Job
from jobtrail.profiles import Keyword
from jobtrail.store import Store

AD = Keyword("Active Directory", 3, "identity", ("AD",))
CICD = Keyword("CI/CD", 3, "ci", ("continuous integration",))
K8S = Keyword("Kubernetes", 3, "containers", ("k8s",))
TCP = Keyword("TCP/IP", 2, "net")


@pytest.mark.parametrize("text, expected", [
    ("Manage users in Active Directory (AD).", ["Active Directory"]),
    ("We sell advertising and admin tools.", []),               # 'ad' inside words must NOT match
    ("Own our CI/CD pipelines.", ["CI/CD"]),
    ("Experience with continuous integration.", ["CI/CD"]),
    ("Run workloads on k8s clusters.", ["Kubernetes"]),
    ("Understand TCP/IP and DNS.", ["TCP/IP"]),
])
def test_keywords_match_on_word_boundaries(text, expected):
    assert [k.term for k in keywords_in(text, [AD, CICD, K8S, TCP])] == expected


def test_frequency_counts_and_suggests_weights():
    texts = ["k8s and CI/CD"] * 6 + ["CI/CD only"] * 4
    freq = {f.keyword.term: f for f in frequency(texts, [CICD, K8S, AD, TCP])}
    assert freq["CI/CD"].postings == 10 and freq["CI/CD"].percent == 100
    assert freq["Active Directory"].suggestion == "rare: consider weight 1-2"     # weight 3, in 0% of postings
    assert freq["TCP/IP"].suggestion == ""                                        # weight 2, rare is fine
    common_low = frequency(texts, [Keyword("Kubernetes", 1, "c", ("k8s",))])[0]
    assert common_low.suggestion == "common: consider weight 3"


def test_frequency_needs_enough_postings_to_suggest():
    assert frequency(["CI/CD"], [K8S])[0].suggestion == ""


def _job(n):
    return Job("greenhouse", "acme", str(n), f"DevOps Engineer {n}", f"https://example.com/{n}",
               description="Terraform")


def test_store_prevents_duplicates(tmp_path):
    store = Store(tmp_path / "t.db")
    assert store.save("p", [_job(1), _job(2)]) == (2, 0)
    assert store.save("p", [_job(1), _job(2), _job(3)]) == (1, 2)
    assert len(store.jobs("p")) == 3
    store.close()


def test_http_refuses_plain_http():
    with pytest.raises(http.FetchError, match="non-HTTPS"):
        http.get_text("http://example.com")


def test_http_get_json_rejects_non_json(monkeypatch):
    monkeypatch.setattr(http, "get_text", lambda url: "<html>nope</html>")
    with pytest.raises(http.FetchError, match="not JSON"):
        http.get_json("https://example.com")


def test_dotenv_does_not_override_real_env(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("# comment\nJOBTRAIL_TEST_A=from_file\nJOBTRAIL_TEST_B='quoted'\n")
    monkeypatch.setenv("JOBTRAIL_TEST_A", "from_env")
    monkeypatch.delenv("JOBTRAIL_TEST_B", raising=False)
    config.load_dotenv(env)
    import os
    assert os.environ["JOBTRAIL_TEST_A"] == "from_env"
    assert os.environ["JOBTRAIL_TEST_B"] == "quoted"


@pytest.fixture
def offline(tmp_path, monkeypatch):
    """Run CLI commands against a temp data dir and fake boards (no network)."""
    monkeypatch.setenv("JOBTRAIL_DATA", str(tmp_path / "data"))
    board = {"jobs": [{"id": 1, "title": "Cloud Engineer", "absolute_url": "https://x/1",
                       "location": {"name": "Remote"}, "content": "AWS IAM Terraform CI/CD"}]}

    def get_json(url):
        if "datadog" in url:
            return board
        raise http.FetchError("HTTP Error 404: Not Found")

    real = sources.fetch_all
    monkeypatch.setattr(sources, "fetch_all", lambda p: real(p, get_json=get_json,
                                                              get_text=lambda u: "<rss><channel/></rss>"))


def test_cli_fetch_jobs_keywords_end_to_end(offline, capsys):
    assert cli.main(["fetch", "--profile", "cloud-devops"]) == 0
    out = capsys.readouterr().out
    assert "✓ greenhouse/datadog" in out and "1 new jobs" in out and "skipped" in out

    assert cli.main(["fetch", "--profile", "cloud-devops"]) == 0
    assert "0 new jobs, 1 already seen" in capsys.readouterr().out

    assert cli.main(["jobs", "--profile", "cloud-devops"]) == 0
    assert "Cloud Engineer" in capsys.readouterr().out

    assert cli.main(["keywords", "--profile", "cloud-devops"]) == 0
    out = capsys.readouterr().out
    assert "across 1 Cloud / DevOps Engineer postings" in out and "Terraform" in out


def test_cli_empty_store_messages(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("JOBTRAIL_DATA", str(tmp_path / "d"))
    assert cli.main(["jobs", "--profile", "it-support"]) == 0
    assert "No jobs stored" in capsys.readouterr().out
    assert cli.main(["keywords", "--profile", "it-support"]) == 0
    assert "No jobs stored yet" in capsys.readouterr().out


def test_cli_unknown_profile_exits_cleanly(capsys):
    with pytest.raises(SystemExit):
        cli.main(["fetch", "--profile", "nope"])
    assert "No profile" in capsys.readouterr().out
