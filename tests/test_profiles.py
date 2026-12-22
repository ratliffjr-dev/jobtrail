from pathlib import Path

import pytest

from jobtrail.cli import main
from jobtrail.profiles import ProfileError, list_profiles, load_profile, parse_profile

VALID = {
    "name": "demo",
    "titles": ["Demo Engineer"],
    "keywords": {"core": [{"term": "Python", "weight": 3, "aliases": ["py"]}]},
    "sources": {"greenhouse": ["acme"]},
}


@pytest.mark.parametrize("name", ["cloud-devops", "it-support"])
def test_shipped_profiles_load(name):
    p = load_profile(name)
    assert p.name == name
    assert p.titles and p.keywords
    assert all(1 <= k.weight <= 3 and k.category for k in p.keywords)


def test_example_profile_is_valid_but_not_listed():
    assert load_profile("example").name == "example-role"
    assert "example" not in list_profiles()
    assert {"cloud-devops", "it-support"} <= set(list_profiles())


def test_variants_include_aliases_lowercased():
    p = parse_profile(VALID)
    assert p.keywords[0].variants == ("python", "py")
    assert p.categories == ["core"]


@pytest.mark.parametrize(
    "change, expected",
    [
        ({"name": ""}, "name: required"),
        ({"titles": []}, "titles: must not be empty"),
        ({"keywords": {}}, "keywords: required"),
        ({"keywords": {"core": [{"term": "Python", "weight": 5}]}}, "keywords.core[0].weight"),
        ({"keywords": {"core": [{"term": "Python", "weight": True}]}}, "keywords.core[0].weight"),
        ({"keywords": {"core": [{"weight": 2}]}}, "keywords.core[0].term"),
        ({"keywords": {"core": "Python"}}, "keywords.core: must be a non-empty list"),
        ({"sources": {"linkedin": ["x"]}}, "sources.linkedin: unknown source type"),
    ],
)
def test_invalid_profiles_give_readable_errors(change, expected):
    with pytest.raises(ProfileError, match=expected.replace("[", r"\[").replace("]", r"\]")):
        parse_profile({**VALID, **change})


def test_duplicate_terms_across_categories_are_rejected():
    data = {**VALID, "keywords": {"a": [{"term": "Docker", "weight": 2}],
                                  "b": [{"term": "Containers", "weight": 1, "aliases": ["docker"]}]}}
    with pytest.raises(ProfileError, match="'docker' is already used by 'Docker'"):
        parse_profile(data)


def test_all_problems_are_reported_at_once():
    with pytest.raises(ProfileError, match=r"has 3 problem\(s\)"):
        parse_profile({"name": "", "titles": [], "keywords": {}})


def test_missing_profile_lists_available(tmp_path: Path):
    (tmp_path / "real").mkdir()
    profile = "name: real\ntitles: [X]\nkeywords: {c: [{term: y, weight: 1}]}\n"
    (tmp_path / "real" / "role.yml").write_text(profile)
    with pytest.raises(ProfileError, match="available: real"):
        load_profile("nope", root=tmp_path)


def test_bad_yaml_is_a_profile_error(tmp_path: Path):
    bad = tmp_path / "role.yml"
    bad.write_text("name: [unclosed\n")
    with pytest.raises(ProfileError, match="not valid YAML"):
        load_profile(bad)


def test_top_level_must_be_mapping():
    with pytest.raises(ProfileError, match="mapping"):
        parse_profile(["not", "a", "mapping"])


def test_cli_lists_and_shows_profiles(capsys):
    assert main(["profiles"]) == 0
    assert "✓ cloud-devops" in capsys.readouterr().out
    assert main(["profiles", "--show", "it-support"]) == 0
    out = capsys.readouterr().out
    assert "Active Directory(3)" in out and "titles:" in out


def test_cli_reports_bad_profile(capsys):
    assert main(["profiles", "--show", "does-not-exist"]) == 1
    assert "No profile" in capsys.readouterr().out
