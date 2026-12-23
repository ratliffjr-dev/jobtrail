import pytest

from jobtrail import ai, cli, http
from jobtrail.bullets import Bullet, BulletError, load_bullets, parse_bullets
from jobtrail.models import Job
from jobtrail.profiles import Keyword
from jobtrail.review import review
from jobtrail.store import Store
from jobtrail.tailor import tailor

TF = Keyword("Terraform", 3, "iac")
K8S = Keyword("Kubernetes", 3, "containers", ("k8s",))
DOCKER = Keyword("Docker", 3, "containers", ("containers",))
MON = Keyword("monitoring", 2, "obs")
AWS = Keyword("AWS", 3, "cloud")
KWS = [TF, K8S, DOCKER, MON, AWS]

BANK = [
    Bullet("Wrote Terraform modules and ran workloads on k8s."),      # TF 3 + K8S 3 = 6
    Bullet("Set up monitoring for 12 services."),                       # MON 2
    Bullet("Packaged apps in containers."),                             # DOCKER 3 (via alias)
    Bullet("Answered phones."),                                         # 0
]
POSTING = "We use Terraform, Kubernetes, Docker, AWS and Grafana monitoring."


# ---- bullet bank -------------------------------------------------------------

def test_parse_bullets_accepts_text_or_mapping_and_tidies_spaces():
    got = parse_bullets({"bullets": ["Did  a\nthing.", {"text": "Did more.", "from": "Acme"}]})
    assert got == [Bullet("Did a thing."), Bullet("Did more.", "Acme")]


def test_parse_bullets_lists_every_problem():
    with pytest.raises(BulletError) as err:
        parse_bullets({"bullets": [{"text": ""}, 42, {"text": "ok", "from": 5}]})
    msg = str(err.value)
    assert "3 problem(s)" in msg and "bullets[0].text" in msg and "bullets[1]" in msg and "bullets[2].from" in msg


@pytest.mark.parametrize("data", [None, {}, {"bullets": []}, {"bullets": "nope"}])
def test_parse_bullets_needs_a_list(data):
    with pytest.raises(BulletError, match="'bullets:' list"):
        parse_bullets(data)


def test_missing_bank_explains_how_to_start(tmp_path):
    with pytest.raises(BulletError, match="cp profiles/example/bullets.yml"):
        load_bullets(tmp_path / "nope.yml")


def test_example_bank_is_valid():
    from jobtrail.profiles import PROFILES_ROOT
    assert len(load_bullets(PROFILES_ROOT / "example" / "bullets.yml")) >= 3


# ---- scoring and gaps --------------------------------------------------------

def test_tailor_scores_by_posting_keyword_weight():
    t = tailor(POSTING, KWS, BANK)
    assert [k.term for k in t.asked] == ["AWS", "Docker", "Kubernetes", "Terraform", "monitoring"]
    assert [(p.bullet.text[:5], p.score) for p in t.picks] == [("Wrote", 6), ("Packa", 3), ("Set u", 2)]
    assert [k.term for k in t.picks[0].covers] == ["Kubernetes", "Terraform"]


def test_tailor_drops_zero_score_bullets_and_respects_top():
    assert all(p.score > 0 for p in tailor(POSTING, KWS, BANK).picks)
    assert len(tailor(POSTING, KWS, BANK, top=1).picks) == 1


def test_tailor_only_counts_keywords_the_posting_asks_for():
    t = tailor("We need Terraform.", KWS, BANK)
    assert [(p.score, [k.term for k in p.covers]) for p in t.picks] == [(3, ["Terraform"])]


def test_gaps_are_asked_keywords_no_bullet_shows():
    assert [k.term for k in tailor(POSTING, KWS, BANK).gaps] == ["AWS"]


# ---- the reviewer: blocking (fabrication) -----------------------------------

ORIGINAL = "Wrote Terraform modules for 3 environments at Acme."


def _blocks(candidate, original=ORIGINAL):
    return review(original, candidate, KWS).blocks


def test_honest_reword_gets_a_green_light():
    r = review(ORIGINAL, "Built Terraform modules covering 3 environments at Acme.", KWS, [TF])
    assert r.verdict == "use" and r.emoji == "✅" and r.findings == ()
    assert r.text == "Built Terraform modules covering 3 environments at Acme."
    assert r.advice == "Same facts, new wording. Safe to use."


@pytest.mark.parametrize("candidate, problem", [
    ("Wrote Terraform modules for 30 environments at Acme.", "adds the number 30"),
    ("Wrote Terraform modules for 3 environments at Acme, cutting costs 40%.", "adds the number 40"),
    ("Wrote Terraform and kubernetes modules for 3 environments at Acme.", "claims Kubernetes"),
    ("Wrote Terraform modules for 3 environments at Google.", "adds 'Google', a name"),
    ("Wrote Terraform modules on AWS for 3 environments at Acme.", "claims AWS"),
    ("Led a rewrite of Terraform modules for 3 environments at Acme.", "says 'led'"),
    ("Spearheaded Terraform modules for 3 environments at Acme.", "says 'spearheaded'"),
    ("Wrote Terraform modules for 3 environments at Acme. " * 3, "much longer"),
    ("   ", "the rewrite is empty"),
])
def test_invented_facts_are_blocked(candidate, problem):
    assert any(problem in b for b in _blocks(candidate))


def test_blocked_rewrite_falls_back_to_the_original_word_for_word():
    r = review(ORIGINAL, "Led a team of 9 at Google.", KWS)
    assert r.verdict == "blocked" and r.emoji == "🛑" and r.text == ORIGINAL
    assert r.advice == "Using your original, word for word."


def test_ci_becoming_ci_cd_is_a_narrower_claim():
    cicd = Keyword("CI/CD", 3, "ci")
    r = review("Tests run in CI on every merge.", "Tests run in CI/CD on every merge.", [cicd])
    assert r.blocks == ["claims CI/CD, a skill your original doesn't show (yours says 'CI', a narrower claim)"]


def test_brand_for_a_generic_word_is_blocked():
    # "containers" counts toward Docker for scoring, but saying "Docker" is a new claim
    assert "adds 'Docker', a name that isn't in your original" in _blocks(
        "Packaged apps in Docker containers.", "Packaged apps in containers.")


def test_ownership_words_are_fine_when_the_original_has_them():
    assert _blocks("Led migration of 3 Terraform stacks.", "Led migration of 3 Terraform stacks.") == []


def test_spelled_out_acronym_is_a_note_not_a_block():
    r = review("Ran a local LLM through Ollama.", "Ran a local Large Language Model through Ollama.", KWS)
    assert r.verdict == "use" and r.notes == ["spells out LLM as 'Large Language Model' (fine)"]


# ---- the reviewer: warnings (quality) ----------------------------------------

def _warns(original, candidate, covers=()):
    return review(original, candidate, KWS, covers).warnings


def test_dropping_a_posting_keyword_is_flagged():
    w = _warns("Wrote Terraform modules.", "Wrote infrastructure modules.", [TF])
    assert "drops Terraform, which this posting asks for" in w


def test_dropping_precise_terms_is_flagged_once_each():
    w = _warns("Deployed to Kubernetes with rolling updates and self-healing pods for zero-downtime releases.",
               "Rolled out to Kubernetes with automated updates and recovering pods for smooth releases.")
    drops = [x for x in w if x.startswith("drops")]
    assert drops == ["drops 'self-healing', a precise term your original had",
                     "drops 'zero-downtime', a precise term your original had",
                     "drops 'rolling update', a precise term your original had"]


def test_precise_terms_survive_small_grammar_changes():
    assert _warns("Self-host Docker with rolling updates.", "Self-hosted Docker with a rolling update.") == []


def test_dropping_a_named_tool_is_flagged():
    assert "drops 'Trivy', a specific name from your original" in _warns(
        "Scanned images with Trivy.", "Scanned images for vulnerabilities.")


@pytest.mark.parametrize("original, candidate, change", [
    ("Push Docker images to a registry.", "Deploy Docker images to a registry.", "changes 'push' to 'deploy'"),
    ("Configured CloudWatch alarms.", "Developed CloudWatch alarms.", "changes 'configured' to 'developed'"),
    ("Monitored Linux servers.", "Managed Linux servers.", "changes 'monitored' to 'managed'"),
])
def test_verb_drift_is_flagged(original, candidate, change):
    assert any(w.startswith(change) for w in _warns(original, candidate))


@pytest.mark.parametrize("original, candidate, change", [
    ("Built a Python CLI that pulls job listings into SQLite.",
     "Pushed a Python CLI that pulls job listings into SQLite.", "undersells: 'built' became 'pushed'"),
    ("Built CI/CD pipelines in GitHub Actions.", "Configured CI/CD pipelines in GitHub Actions.",
     "undersells: 'built' became 'configured'"),
    ("Automated backups for Linux servers.", "Helped with backups for Linux servers.",
     "undersells: 'automated' became 'helped'"),
])
def test_underselling_is_flagged(original, candidate, change):
    r = review(original, candidate, KWS)
    assert any(w.startswith(change) for w in r.warnings)
    assert r.advice == "Passes the guard, but your original is probably stronger."


def test_keeping_the_strong_verb_is_not_underselling():
    assert _warns("Built and configured CI/CD pipelines.", "Built and configured pipelines for CI/CD.") == []


def test_identical_rewrite_is_noted_as_unchanged():
    r = review("Deployed to Kubernetes with rolling updates.", "Deployed to Kubernetes with rolling updates.", KWS)
    assert r.verdict == "use" and r.unchanged
    assert r.notes == ["unchanged: the AI returned your bullet as is"]
    assert r.advice == "Unchanged. Your original stands."


def test_buzzwords_and_padding_are_flagged():
    w = _warns("Released the billing app to production every week.",
               "Released the billing app to production every week, ensuring seamless and robust delivery.")
    assert "adds 'seamless', a buzzword that says less than your own words" in w
    assert "adds 'robust', a buzzword that says less than your own words" in w
    assert any(x.endswith("longer without adding facts") for x in w)


def test_warning_verdict_and_advice():
    r = review("Built pods for zero-downtime releases.", "Built pods for smooth releases.", KWS)
    assert r.verdict == "check" and r.emoji == "⚠️" and r.text == "Built pods for smooth releases."
    assert r.advice == "Passes the guard, but your original is probably stronger."
    r = review("Released apps fast.", "Released apps fast, seamlessly.", KWS)
    assert r.advice == "Passes the guard. Read it before you use it."


# ---- local AI ----------------------------------------------------------------

@pytest.mark.parametrize("reply, expected", [
    ("Built Terraform modules.", "Built Terraform modules."),
    ('"Built Terraform modules."', "Built Terraform modules."),
    ("Here is the rewritten bullet:\n- Built Terraform modules.", "Built Terraform modules."),
    ("Rewritten bullet: Built Terraform modules.", "Built Terraform modules."),
    ("", ""),
])
def test_clean_strips_model_chatter(reply, expected):
    assert ai.clean(reply) == expected


def test_rephrase_sends_only_the_bullet_and_focus():
    sent = {}

    def post(url, payload):
        sent.update(url=url, **payload)
        return {"response": "Built Terraform modules."}

    out = ai.rephrase("Wrote Terraform modules.", ["Terraform"], "http://localhost:11434", "m", post=post)
    assert out == "Built Terraform modules."
    assert sent["url"] == "http://localhost:11434/api/generate" and sent["model"] == "m"
    assert sent["stream"] is False and sent["options"]["temperature"] == 0
    assert "Original: Wrote Terraform modules." in sent["prompt"] and "emphasizes: Terraform" in sent["prompt"]


def test_rephrase_rejects_odd_replies():
    with pytest.raises(http.FetchError):
        ai.rephrase("x", [], "http://localhost:1", "m", post=lambda u, p: {"oops": 1})


def test_post_json_allows_plain_http_only_to_localhost():
    with pytest.raises(http.FetchError, match="refusing"):
        http.post_json("http://example.com/api", {})
    with pytest.raises(http.FetchError) as err:                 # allowed through, then nothing listens
        http.post_json("http://127.0.0.1:9/api", {}, timeout=2)
    assert "refusing" not in str(err.value)


# ---- CLI ---------------------------------------------------------------------

@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBTRAIL_DATA", str(tmp_path / "data"))
    monkeypatch.delenv("OLLAMA_URL", raising=False)
    bank = tmp_path / "bullets.yml"
    bank.write_text("bullets:\n  - Wrote Terraform modules for 3 VPCs.\n  - Answered phones.\n")
    posting = tmp_path / "posting.txt"
    posting.write_text("Cloud Engineer. Terraform, AWS and Kubernetes required.")
    return {"bank": str(bank), "posting": str(posting), "tmp": tmp_path}


def _tailor(setup, *extra):
    return cli.main(["tailor", "--profile", "cloud-devops", "--bullets", setup["bank"], *extra])


def test_cli_tailor_from_file_keyword_only(setup, capsys):
    assert _tailor(setup, "--file", setup["posting"]) == 0
    out = capsys.readouterr().out
    assert "★ required  ➖ AWS, ➖ Kubernetes, ✅ Terraform" in out
    assert "required 1/3" in out and "🎯 strong match" in out
    assert "1. [3] Wrote Terraform modules for 3 VPCs." in out and "Answered phones" not in out
    assert "Gaps:" in out and "AWS(3), Kubernetes(3)" in out and "🤖" not in out


def test_cli_tailor_stored_job_by_number(setup, capsys):
    (setup["tmp"] / "data").mkdir()
    store = Store(setup["tmp"] / "data" / "jobtrail.db")
    store.save("cloud-devops", [Job("greenhouse", "acme", "1", "DevOps Engineer", "https://x/1",
                                    description="Terraform please")])
    store.close()
    assert cli.main(["jobs", "--profile", "cloud-devops"]) == 0
    assert "#1 " in capsys.readouterr().out
    assert _tailor(setup, "--job", "1") == 0
    out = capsys.readouterr().out
    assert "DevOps Engineer at acme (#1)" in out and "No gaps" in out


def test_cli_tailor_unknown_job_and_unreadable_file(setup, capsys):
    assert _tailor(setup, "--job", "99") == 1
    assert "No job #99" in capsys.readouterr().out
    assert _tailor(setup, "--file", str(setup["tmp"] / "missing.txt")) == 1
    assert "Can't read" in capsys.readouterr().out


def test_cli_tailor_without_bank_explains(setup, capsys, tmp_path):
    rc = cli.main(["tailor", "--profile", "cloud-devops", "--bullets", str(tmp_path / "x.yml"),
                   "--file", setup["posting"]])
    assert rc == 1 and "No bullet bank" in capsys.readouterr().out


def test_cli_tailor_off_topic_posting(setup, capsys, tmp_path):
    other = tmp_path / "chef.txt"
    other.write_text("Line cook. Knife skills.")
    assert _tailor(setup, "--file", str(other)) == 0
    assert "none of this profile's keywords" in capsys.readouterr().out


def test_cli_ai_needs_url(setup, capsys):
    assert _tailor(setup, "--file", setup["posting"], "--ai") == 0
    out = capsys.readouterr().out
    assert "needs OLLAMA_URL" in out and "🤖" not in out


def test_cli_ai_accepted_and_rejected(setup, capsys, monkeypatch):
    monkeypatch.setenv("OLLAMA_URL", "http://localhost:11434")
    monkeypatch.setattr(ai, "rephrase", lambda *a, **k: "Built Terraform modules for 3 VPCs.")
    assert _tailor(setup, "--file", setup["posting"], "--ai") == 0
    out = capsys.readouterr().out
    assert "🤖 Built Terraform modules for 3 VPCs." in out and "✅ use" in out
    assert "🤖 AI review: 1 ✅ use · 0 ⚠️ check · 0 🛑 blocked" in out

    monkeypatch.setattr(ai, "rephrase", lambda *a, **k: "Built Terraform modules for 30 VPCs on AWS.")
    assert _tailor(setup, "--file", setup["posting"], "--ai") == 0
    out = capsys.readouterr().out
    assert "🛑 blocked: adds the number 30, which isn't in your original" in out
    assert "claims AWS, a skill your original doesn't show" in out
    assert "→ Using your original, word for word." in out and "0 ✅ use · 0 ⚠️ check · 1 🛑 blocked" in out


def test_cli_ai_warning_lists_every_finding(setup, capsys, monkeypatch):
    monkeypatch.setenv("OLLAMA_URL", "http://localhost:11434")
    monkeypatch.setattr(ai, "rephrase", lambda *a, **k: "Built Terraform modules for 3 VPCs, seamlessly and robustly.")
    assert _tailor(setup, "--file", setup["posting"], "--ai") == 0
    out = capsys.readouterr().out
    assert "⚠️ check: adds 'seamlessly'" in out and "adds 'robust" not in out.split("check:")[0]
    assert "→ Passes the guard. Read it before you use it." in out


def test_cli_ai_down_falls_back_to_keyword_only(setup, capsys, monkeypatch):
    monkeypatch.setenv("OLLAMA_URL", "http://localhost:11434")

    def down(*a, **k):
        raise http.FetchError("URLError: Connection refused")

    monkeypatch.setattr(ai, "rephrase", down)
    assert _tailor(setup, "--file", setup["posting"], "--ai") == 0
    out = capsys.readouterr().out
    assert "Local AI unavailable" in out and "Continuing keyword-only" in out and "Gaps:" in out
