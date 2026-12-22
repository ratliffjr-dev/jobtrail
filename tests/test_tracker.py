import itertools
import re
import sqlite3
from pathlib import Path

import pytest

from jobtrail import cli, tracker
from jobtrail.models import Job
from jobtrail.store import Store
from jobtrail.tracker import STATUSES, TRANSITIONS, TrackerError, check_status, move


def _clock():
    """A fake clock: each call returns the next minute, so history order is predictable."""
    minutes = itertools.count()
    return lambda: f"2026-12-22T15:{next(minutes):02d}:00+00:00"


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "t.db", now=_clock())
    s.save("cloud-devops", [Job("rss", "Intermedia", "a", "DevOps Engineer - AWS", "https://x/a"),
                            Job("greenhouse", "elastic", "b", "SRE", "https://x/b")])
    s.save("it-support", [Job("lever", "acme", "c", "Help Desk", "https://x/c")])
    yield s
    s.close()


# ---- the rules ---------------------------------------------------------------

def test_every_status_has_rules_and_every_target_exists():
    assert set(TRANSITIONS) == set(STATUSES)
    for targets in TRANSITIONS.values():
        assert set(targets) <= set(STATUSES)
    assert set(tracker.ICONS) == set(STATUSES)


def test_rejected_is_final_and_nothing_jumps_straight_to_offer():
    assert TRANSITIONS["rejected"] == ()
    assert [s for s, targets in TRANSITIONS.items() if "offer" in targets] == ["interview"]


def test_no_going_back_once_applied():
    for status in ("applied", "interview", "offer"):
        assert not {"found", "tailoring", "ready_for_review"} & set(TRANSITIONS[status])


@pytest.mark.parametrize("typed, expected", [
    ("applied", "applied"), ("Ready for review", "ready_for_review"), ("ready-for-review", "ready_for_review"),
])
def test_status_names_are_forgiving_about_spacing_and_case(typed, expected):
    assert check_status(typed) == expected


def test_unknown_status_suggests_the_closest_one():
    with pytest.raises(TrackerError, match="Did you mean 'interview'"):
        check_status("interviewing")
    with pytest.raises(TrackerError, match="Statuses: found, tailoring"):
        check_status("zzz")


# ---- moves and history -------------------------------------------------------

def test_a_job_starts_as_found(store):
    assert store.by_ref(1)["status"] == "found"


def test_full_pipeline_records_every_step_with_time_and_note(store):
    for status, note in [("tailoring", ""), ("ready_for_review", ""), ("applied", "via referral"),
                         ("interview", "recruiter call"), ("offer", "")]:
        move(store, 1, status, note)
    job = store.by_ref(1)
    assert job["status"] == "offer"
    steps = [(h["from_status"], h["to_status"], h["note"], h["at"]) for h in store.history(job["id"])]
    assert steps == [
        ("found", "tailoring", "", "2026-12-22T15:02:00+00:00"),        # :00 and :01 were the two saves
        ("tailoring", "ready_for_review", "", "2026-12-22T15:03:00+00:00"),
        ("ready_for_review", "applied", "via referral", "2026-12-22T15:04:00+00:00"),
        ("applied", "interview", "recruiter call", "2026-12-22T15:05:00+00:00"),
        ("interview", "offer", "", "2026-12-22T15:06:00+00:00"),
    ]
    assert job["updated_at"] == "2026-12-22T15:06:00+00:00"


def test_invalid_move_is_refused_with_the_allowed_options_and_records_nothing(store):
    with pytest.raises(TrackerError) as err:
        move(store, 1, "offer")
    assert str(err.value) == "Can't move #1 from found to offer. From found you can go to: tailoring, withdrawn."
    assert store.history(store.by_ref(1)["id"]) == []


def test_final_status_says_so(store):
    move(store, 1, "tailoring")
    move(store, 1, "ready_for_review")
    move(store, 1, "applied")
    move(store, 1, "rejected")
    with pytest.raises(TrackerError, match="nothing \\(it's final\\)"):
        move(store, 1, "interview")


def test_same_status_and_unknown_job_are_refused(store):
    with pytest.raises(TrackerError, match="already found"):
        move(store, 1, "found")
    with pytest.raises(TrackerError, match="No job #99"):
        move(store, 99, "tailoring")


def test_backward_before_applying_and_reopening_after_withdrawing(store):
    move(store, 1, "tailoring")
    move(store, 1, "found")                 # put it back
    move(store, 1, "withdrawn")
    move(store, 1, "found")                 # changed your mind
    assert store.by_ref(1)["status"] == "found"
    assert len(store.history(store.by_ref(1)["id"])) == 4


def test_counts_and_filters(store):
    move(store, 1, "tailoring")
    move(store, 3, "withdrawn")
    assert store.counts() == {"found": 1, "tailoring": 1, "withdrawn": 1}
    assert store.counts("cloud-devops") == {"found": 1, "tailoring": 1}
    assert [r["ref"] for r in store.tracked(status="withdrawn")] == [3]
    assert [r["ref"] for r in store.tracked("cloud-devops", "found")] == [2]


# ---- storage -----------------------------------------------------------------

def test_an_existing_ticket_1_database_upgrades_itself(tmp_path):
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE jobs (id TEXT PRIMARY KEY, profile TEXT NOT NULL, source TEXT NOT NULL,"
                " company TEXT NOT NULL, title TEXT NOT NULL, url TEXT NOT NULL, location TEXT,"
                " remote INTEGER NOT NULL DEFAULT 0, description TEXT, posted_at TEXT,"
                " first_seen TEXT NOT NULL, last_seen TEXT NOT NULL)")
    old.execute("INSERT INTO jobs VALUES ('rss:a:1','p','rss','a','T','https://x',NULL,0,'','','t','t')")
    old.commit()
    old.close()
    store = Store(path)
    assert store.by_ref(1)["status"] == "found"          # old jobs keep working
    move(store, 1, "tailoring")
    assert store.by_ref(1)["status"] == "tailoring"
    store.close()


def test_tracker_data_lives_in_the_git_ignored_data_folder():
    gitignore = (Path(__file__).resolve().parents[1] / ".gitignore").read_text().splitlines()
    assert "data/" in gitignore


# ---- CLI ---------------------------------------------------------------------

@pytest.fixture
def cli_store(tmp_path, monkeypatch):
    monkeypatch.setenv("JOBTRAIL_DATA", str(tmp_path / "data"))
    (tmp_path / "data").mkdir()
    s = Store(tmp_path / "data" / "jobtrail.db")
    s.save("cloud-devops", [Job("rss", "Intermedia", "a", "DevOps Engineer - AWS", "https://x/a")])
    s.close()


def test_cli_move_list_history_status(cli_store, capsys):
    assert cli.main(["move", "1", "offer"]) == 1
    assert "✗ Can't move #1 from found to offer" in capsys.readouterr().out

    assert cli.main(["move", "1", "tailoring"]) == 0
    out = capsys.readouterr().out
    assert "✓ #1 DevOps Engineer - AWS at Intermedia: found → 🧵 tailoring" in out
    assert "next: ready_for_review, found, withdrawn" in out

    cli.main(["move", "1", "ready_for_review"])
    assert cli.main(["move", "1", "applied", "--note", "via referral"]) == 0
    assert 'note: "via referral"' in capsys.readouterr().out

    assert cli.main(["list"]) == 0
    out = capsys.readouterr().out
    assert re.search(r"#1 +📨 applied +\d{4}-\d{2}-\d{2} \d{2}:\d{2}  Intermedia", out) and "1 job(s)" in out

    assert cli.main(["history", "1"]) == 0
    out = capsys.readouterr().out
    assert "now: 📨 applied" in out and "🔍 found (fetched from rss)" in out
    assert out.index("found → 🧵 tailoring") < out.index('ready_for_review → 📨 applied   "via referral"')

    assert cli.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "Pipeline for all profiles (1 jobs)" in out and re.search(r"📨 applied +1", out)


def test_cli_final_status_and_typos(cli_store, capsys):
    assert cli.main(["move", "1", "withdrawn"]) == 0
    assert "next: found" in capsys.readouterr().out
    assert cli.main(["list", "--status", "withdrawm"]) == 1
    assert "Did you mean 'withdrawn'" in capsys.readouterr().out


def test_cli_empty_states(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("JOBTRAIL_DATA", str(tmp_path / "empty"))
    assert cli.main(["status"]) == 0
    assert "No jobs stored" in capsys.readouterr().out
    assert cli.main(["list"]) == 0
    assert "No jobs tracked yet" in capsys.readouterr().out
    assert cli.main(["history", "5"]) == 1
    assert "No job #5" in capsys.readouterr().out
