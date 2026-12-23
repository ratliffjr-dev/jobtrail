import pytest

from jobtrail import ats
from jobtrail.bullets import Bullet
from jobtrail.keywords import keywords_in
from jobtrail.profiles import ProfileError, load_profile, parse_profile
from jobtrail.tailor import tailor

PROFILE = load_profile("cloud-devops")
K = PROFILE.keywords


def terms(text):
    return [k.term for k in keywords_in(text, K)]


# ---- word forms --------------------------------------------------------------

@pytest.mark.parametrize("text, term", [
    ("Automated patching", "automation"), ("automating builds", "automation"), ("we automate it", "automation"),
    ("monitored 40 servers", "monitoring"), ("alerts fired at night", "alerting"), ("wrote runbooks", "runbooks"),
])
def test_plain_words_match_their_other_forms(text, term):
    assert term in terms(text)


@pytest.mark.parametrize("text, absent", [
    ("GitHub Actions", "Git"),            # names and acronyms stay exact
    ("Pythonic code", "Python"),
    ("advertising", "AWS"),
])
def test_names_and_acronyms_stay_exact(text, absent):
    assert absent not in terms(text)


# ---- implies -----------------------------------------------------------------

def _profile(**extra):
    data = {"name": "t", "titles": ["Engineer"],
            "keywords": {"c": [{"term": "Terraform", "weight": 3, **extra},
                               {"term": "infrastructure as code", "weight": 3}]}}
    return parse_profile(data)


def test_implies_is_parsed_and_checked():
    assert _profile(implies=["infrastructure as code"]).keyword("Terraform").implies == ("infrastructure as code",)
    with pytest.raises(ProfileError, match="implies 'Pulumi', which isn't a keyword here"):
        _profile(implies=["Pulumi"])
    with pytest.raises(ProfileError, match="implies itself"):
        _profile(implies=["Terraform"])


def test_the_cloud_profile_implications_are_sound():
    assert PROFILE.keyword("EC2").implies == ("AWS",)
    assert set(PROFILE.keyword("GitHub Actions").implies) == {"CI/CD", "Git"}
    assert PROFILE.keyword("Terraform").implies == ("infrastructure as code",)


def test_implied_keywords_count_and_close_gaps_but_are_labeled():
    posting = "We need AWS, infrastructure as code and Git."
    bank = [Bullet("Wrote Terraform modules for a VPC, EC2 and S3 setup."),
            Bullet("Built pipelines in GitHub Actions.")]
    t = tailor(posting, K, bank)
    assert t.gaps == ()
    first = t.picks[0]
    assert first.covers == () and [(k.term, v.term) for k, v in first.implied] == [
        ("AWS", "EC2"), ("infrastructure as code", "Terraform")]
    assert first.score == 6


def test_implication_only_flows_from_your_bullets_not_the_posting():
    # a posting asking for Terraform doesn't ask for AWS
    t = tailor("Terraform experience.", K, [Bullet("Ran things on AWS.")])
    assert [k.term for k in t.asked] == ["Terraform"] and t.picks == ()


# ---- levels ------------------------------------------------------------------

POSTING = """About the role: you'll run Kubernetes and build monitoring.
Requirements: 3+ years of experience with AWS and Terraform. Strong Linux skills.
Nice to have: Ansible. Helm is a plus.
You'll also write Python."""


def test_levels_from_sections_and_sentences():
    lv = {k.term: v for k, v in ats.levels(POSTING, K).items()}
    assert lv["Kubernetes"] == "mentioned" and lv["monitoring"] == "mentioned"
    assert lv["AWS"] == lv["Terraform"] == lv["Linux"] == "required"
    assert lv["Ansible"] == lv["Helm"] == "preferred"


@pytest.mark.parametrize("heading", [
    "What You Will Bring to the Role", "What you'll bring", "What you’ll need", "What we're looking for",
    "About you", "You should have", "Your skills", "Minimum Qualifications",
])
def test_common_requirement_headings(heading):
    # Intermedia's real posting, after HTML is stripped: the heading runs straight into the list
    text = f"Automate routine and repetitive tasks {heading} 4+ years of experience with AWS. Strong Linux."
    lv = {k.term: v for k, v in ats.levels(text, K).items()}
    assert lv["AWS"] == "required" and lv["Linux"] == "required"


def test_same_sentence_wording_and_strongest_level_wins():
    lv = {k.term: v for k, v in ats.levels("Terraform required. Docker is a plus. Must have Docker.", K).items()}
    assert lv == {"Terraform": "required", "Docker": "required"}


# ---- title -------------------------------------------------------------------

@pytest.mark.parametrize("title, expected", [
    ("Senior Site Reliability Engineer II", ("strong", "Site Reliability Engineer")),
    ("Sr. DevOps Engineer - AWS", ("strong", "DevOps Engineer")),
    ("Cloud Infrastructure Architect", ("partial", "Cloud Engineer")),
    ("Customer Success Architect", ("none", "")),
])
def test_title_match_ignores_seniority(title, expected):
    tm, target = ats.title_match(title, PROFILE.titles)
    assert tm == expected[0]
    if expected[1]:
        assert target == expected[1]


# ---- knockouts ---------------------------------------------------------------

def test_knockouts_quote_whole_sentences():
    text = ("We've been around for 12 years. Requirements: 3+ years of experience with AWS. "
            "Must be authorized to work in the U.S.; we are unable to sponsor visas. "
            "Bachelor's degree in CS or equivalent. Hybrid, 3 days on-site in Austin. Travel up to 10%. "
            "Active Secret clearance required. AWS certification required.")
    got = {(k.kind, k.quote) for k in ats.knockouts(text)}
    assert ("years", "Requirements: 3+ years of experience with AWS.") in got
    assert ("authorization", "Must be authorized to work in the U.S.; we are unable to sponsor visas.") in got
    assert ("degree", "Bachelor's degree in CS or equivalent.") in got
    assert ("on-site", "Hybrid, 3 days on-site in Austin.") in got
    assert ("travel", "Travel up to 10%.") in got
    assert ("clearance", "Active Secret clearance required.") in got
    assert ("certification", "AWS certification required.") in got
    assert not any("12 years" in q for _, q in got)          # company age isn't a requirement
    assert len(got) == 7                                     # one quote per sentence per kind


def test_a_clean_remote_posting_has_no_knockouts():
    assert ats.knockouts("Fully remote. Kubernetes and Terraform. We love learners.") == []


# ---- the report --------------------------------------------------------------

def test_report_counts_required_double_and_marks_coverage():
    bank = [Bullet("Wrote Terraform modules for a VPC, EC2 and S3 setup."), Bullet("Linux admin work.")]
    result = tailor("Senior SRE\n" + POSTING, K, bank)
    r = ats.report("Senior Site Reliability Engineer", POSTING, K, result, PROFILE.titles)
    by = {a.keyword.term: a for a in r.asked}
    assert by["AWS"].covered == "implied" and by["AWS"].via == "EC2" and by["AWS"].mark == "🔗"
    assert by["Terraform"].mark == "✅" and by["Helm"].mark == "➖"
    assert r.required == (3, 3)
    # required: AWS3 + Terraform3 + Linux3, doubled = 18 covered; others: Kubernetes3, monitoring2,
    # Python3, Ansible2, Helm2 = 12 uncovered -> 18 / 30
    assert r.hard_skills == 60
    assert [a.level for a in r.asked][:3] == ["required"] * 3 and r.asked[-1].level == "preferred"
    assert r.title_match == "strong" and r.knockouts and r.knockouts[0].kind == "years"
