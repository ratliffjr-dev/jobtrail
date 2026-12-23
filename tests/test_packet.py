import pytest

from jobtrail import cli, http, packet
from jobtrail.bullets import Bullet
from jobtrail.models import Job
from jobtrail.profiles import load_profile
from jobtrail.store import Store
from jobtrail.tracker import move

PROFILE = load_profile("cloud-devops")
BANK = [
    Bullet("Wrote Terraform modules for 3 VPCs."),
    Bullet("Automated patching for 40 Linux servers with Ansible."),
    Bullet("Answered phones."),
]
POSTING = "Kubernetes on AWS with Terraform. Linux and Ansible. CI/CD."


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "t.db")
    s.save("cloud-devops", [Job("rss", "Intermedia", "a", "DevOps Engineer - AWS", "https://jobs.example/a",
                                remote=True, description=POSTING, posted_at="2026-12-08")])
    yield s
    s.close()


def test_build_scores_coverage_and_gaps(store):
    p = packet.build(store.by_ref(1), PROFILE, BANK)
    assert [k.term for k in p.gaps] == ["AWS", "CI/CD", "Kubernetes"]
    assert {k.term for k in p.covered} == {"Terraform", "Linux", "Ansible"}
    assert p.percent == p.ats.hard_skills == 47              # 8 of 17 keyword weight (no "required" wording)
    assert p.ats.required == (0, 0)
    assert [b.pick.bullet.text[:5] for b in p.bullets] == ["Autom", "Wrote"]     # 5 beats 3; phones dropped
    assert all(b.review is None for b in p.bullets)


def test_markdown_links_the_posting_and_never_submits(store):
    md = packet.to_markdown(packet.build(store.by_ref(1), PROFILE, BANK))
    assert md.startswith("# Review packet: DevOps Engineer - AWS at Intermedia (#1)")
    assert "jobtrail never submits applications" in md and "https://jobs.example/a" in md
    assert "**Your original:** Wrote Terraform modules for 3 VPCs." in md
    assert "## ATS view" in md and "**Hard skills:** 47%" in md
    assert "| · mentioned | Kubernetes | 3 | ➖ |" in md and "| · mentioned | Terraform | 3 | ✅ |" in md
    assert "**Gaps**" in md and "Only add a bullet for a gap if you have the real experience." in md
    for item in packet.CHECKLIST:
        assert f"- [ ] {item}" in md
    assert '`jobtrail move 1 applied --note "..."`' in md


def test_every_ai_suggestion_sits_next_to_its_original(store):
    rewrites = {"Wrote": "Wrote Terraform modules for 30 VPCs.",                     # blocked: new number
                "Autom": "Automated patching for 40 Linux servers with Ansible."}     # unchanged
    p = packet.build(store.by_ref(1), PROFILE, BANK, rephrase=lambda b, f: rewrites[b[:5]])
    md = packet.to_markdown(p)
    assert md.index("**Your original:** Wrote Terraform") < md.index("**AI suggestion** (🛑 blocked)")
    assert "adds the number 30" in md and "→ Using your original, word for word." in md
    assert "The AI kept this bullet as is. Your original stands." in md
    assert "AI review: 1 ✅ use · 0 ⚠️ check · 1 🛑 blocked" in md
    assert "Use: ☐ original ☐ suggestion" not in md          # nothing left to choose between


def test_a_checked_suggestion_offers_a_choice(store):
    p = packet.build(store.by_ref(1), PROFILE, BANK[:1],
                     rephrase=lambda b, f: "Wrote Terraform modules for 3 VPCs, seamlessly.")
    md = packet.to_markdown(p)
    assert "(⚠️ check)" in md and "Use: ☐ original ☐ suggestion" in md


def test_ai_down_keeps_originals_and_says_why(store):
    def down(b, f):
        raise http.FetchError("URLError: refused")
    p = packet.build(store.by_ref(1), PROFILE, BANK, rephrase=down)
    assert p.ai_note.startswith("Local AI unavailable") and all(b.review is None for b in p.bullets)
    assert "> Local AI unavailable" in packet.to_markdown(p)


@pytest.mark.parametrize("start, steps, final", [
    ("found", ["found → 🧵 tailoring", "tailoring → 👀 ready_for_review"], "ready_for_review"),
    ("tailoring", ["tailoring → 👀 ready_for_review"], "ready_for_review"),
    ("ready_for_review", ["already 👀 ready_for_review"], "ready_for_review"),
    ("applied", ["left at 📨 applied (packet refreshed, status unchanged)"], "applied"),
])
def test_to_ready_moves_forward_only(store, start, steps, final):
    for status in ["tailoring", "ready_for_review", "applied"][: ["found", "tailoring", "ready_for_review",
                                                                  "applied"].index(start)]:
        move(store, 1, status)
    assert packet.to_ready(store, 1) == steps
    assert store.by_ref(1)["status"] == final


def test_write_uses_a_safe_readable_filename(store, tmp_path):
    p = packet.build(store.by_ref(1), PROFILE, BANK)
    path = packet.write(p, tmp_path / "packets")
    assert path.name == "1-intermedia-devops-engineer-aws.md"
    assert path.read_text().startswith("# Review packet")
    assert packet.slug("../../etc/passwd") == "etc-passwd" and packet.slug("!!!") == "job"


# ---- CLI ---------------------------------------------------------------------

@pytest.fixture
def cli_env(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("JOBTRAIL_DATA", str(data))
    s = Store(data / "jobtrail.db")
    s.save("cloud-devops", [Job("rss", "Intermedia", "a", "DevOps Engineer - AWS", "https://jobs.example/a",
                                description=POSTING)])
    s.close()
    bank = tmp_path / "bullets.yml"
    bank.write_text("bullets:\n  - Wrote Terraform modules for 3 VPCs.\n")
    return {"data": data, "bank": str(bank)}


def test_cli_packet_writes_file_and_marks_ready(cli_env, capsys):
    assert cli.main(["packet", "1", "--bullets", cli_env["bank"]]) == 0
    out = capsys.readouterr().out
    assert "✓ Packet for #1 DevOps Engineer - AWS at Intermedia" in out
    assert "status: found → 🧵 tailoring" in out and "status: tailoring → 👀 ready_for_review" in out
    assert (cli_env["data"] / "packets" / "1-intermedia-devops-engineer-aws.md").is_file()
    assert "jobtrail move 1 applied" in out


def test_cli_packet_ai_without_url_and_errors(cli_env, capsys, tmp_path):
    assert cli.main(["packet", "1", "--bullets", cli_env["bank"], "--ai"]) == 0
    assert "AI needs OLLAMA_URL" in capsys.readouterr().out
    assert cli.main(["packet", "9", "--bullets", cli_env["bank"]]) == 1
    assert "No job #9" in capsys.readouterr().out
    assert cli.main(["packet", "1", "--bullets", str(tmp_path / "none.yml")]) == 1
    assert "No bullet bank" in capsys.readouterr().out


def test_cli_packet_with_ai(cli_env, capsys, monkeypatch):
    from jobtrail import ai
    monkeypatch.setenv("OLLAMA_URL", "http://localhost:11434")
    monkeypatch.setattr(ai, "rephrase", lambda b, f, u, m: "Built Terraform modules for 3 VPCs.")
    assert cli.main(["packet", "1", "--bullets", cli_env["bank"], "--ai"]) == 0
    assert "Asking local AI" in capsys.readouterr().out
    md = (cli_env["data"] / "packets" / "1-intermedia-devops-engineer-aws.md").read_text()
    assert "**AI suggestion** (✅ use): Built Terraform modules for 3 VPCs." in md
