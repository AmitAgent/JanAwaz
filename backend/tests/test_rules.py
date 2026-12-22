import json
from datetime import UTC, datetime

import pytest

from app.core.config import Settings
from app.services import rules as rl

GOOD = {
    "id": "sbpdcl-l1-test",
    "discom": "SBPDCL",
    "categories": ["*"],
    "level": 1,
    "authority_name": "SBPDCL Test Office",
    "response_days": 15,
    "official_source_url": "https://example.org/rules",
    "verified_on": "2026-12-02",
    "verified_by": "tester",
    "active": True,
}


def make(**changes):
    entry = {**GOOD, **changes}
    return {k: v for k, v in entry.items() if v is not ...}


@pytest.fixture
def use(tmp_path, monkeypatch):
    def _use(*entries, app_env="development", raw=None):
        path = tmp_path / "rules.json"
        path.write_text(raw if raw is not None else json.dumps({"rules": list(entries)}))
        s = Settings(rules_file=str(path), app_env=app_env)
        monkeypatch.setattr(rl, "get_settings", lambda: s)

    return _use


def test_packaged_default_file_has_no_rules(monkeypatch):
    # Ignore a developer's own .env and variables: this test is about the packaged file.
    s = Settings(_env_file=None, rules_file="")
    monkeypatch.setattr(rl, "get_settings", lambda: s)
    assert rl.load_rules() == []
    with pytest.raises(rl.RuleUnavailable):
        rl.resolve_rule(discom="SBPDCL", category="no_power")
    assert rl.escalation_chain(discom="SBPDCL", category="no_power") == []


def test_valid_entry_is_loaded_and_resolved(use):
    use(GOOD)
    (r,) = rl.load_rules()
    assert r.response_days == 15 and r.level == 1 and r.recipient_id is None
    assert r.verified_on.isoformat() == "2026-12-02"
    assert rl.resolve_rule(discom="SBPDCL", category="billing") == r


def test_due_at_adds_calendar_days(use):
    use(GOOD)
    (r,) = rl.load_rules()
    start = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)
    assert r.due_at(start) == datetime(2026, 12, 17, 10, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    "change",
    [
        {"official_source_url": None},  # a real rule must name its official source
        {"official_source_url": "http://example.org/rules"},  # and it must be https
        {"verified_on": None},
        {"verified_on": "yesterday"},
        {"verified_by": ""},
        {"authority_name": ""},
        {"discom": "OTHER"},
        {"categories": []},
        {"categories": ["not_a_category"]},
        {"level": 0},
        {"level": 6},
        {"level": "1"},
        {"level": True},  # a boolean is not a level
        {"level": 1.5},
        {"response_days": 0},
        {"response_days": -3},
        {"response_days": 366},
        {"response_days": "15"},
        {"response_days": 7.5},
        {"response_days": True},
        {"active": False},
        {"active": "yes"},  # only a real true counts
        {"id": ""},
        {"id": "x" * 65},
    ],
)
def test_bad_entries_are_ignored_never_repaired(use, change):
    use(make(**change))
    assert rl.load_rules() == []


def test_entry_that_is_not_an_object_is_ignored(use):
    use("nope", 5, None, GOOD)
    assert [r.id for r in rl.load_rules()] == ["sbpdcl-l1-test"]


@pytest.mark.parametrize(
    "raw",
    ["", "not json", "[]", '{"rules": "x"}', '{"other": []}', "null"],
)
def test_bad_file_gives_no_rules(use, raw):
    use(raw=raw)
    assert rl.load_rules() == []


def test_missing_file_gives_no_rules(tmp_path, monkeypatch):
    s = Settings(rules_file=str(tmp_path / "absent.json"))
    monkeypatch.setattr(rl, "get_settings", lambda: s)
    assert rl.load_rules() == []


def test_duplicate_id_keeps_only_the_first(use):
    use(GOOD, make(response_days=30))
    (r,) = rl.load_rules()
    assert r.response_days == 15


def test_one_bad_entry_does_not_spoil_the_others(use):
    use(make(response_days=0, id="bad"), GOOD)
    assert [r.id for r in rl.load_rules()] == ["sbpdcl-l1-test"]


def test_test_only_rule_needs_no_source_and_works_only_in_development(use):
    entry = make(test_only=True, official_source_url=...)
    use(entry, app_env="development")
    assert len(rl.load_rules()) == 1
    use(entry, app_env="production")
    assert rl.load_rules() == []


def test_specific_category_beats_catch_all(use):
    use(make(id="any"), make(id="power", categories=["no_power"], response_days=3))
    assert rl.resolve_rule(discom="SBPDCL", category="no_power").id == "power"
    assert rl.resolve_rule(discom="SBPDCL", category="billing").id == "any"


def test_a_tie_is_unavailable_not_a_guess(use):
    use(make(id="a"), make(id="b", response_days=30))
    with pytest.raises(rl.RuleUnavailable):
        rl.resolve_rule(discom="SBPDCL", category="billing")


def test_other_discom_or_level_is_unavailable(use):
    use(GOOD)
    with pytest.raises(rl.RuleUnavailable):
        rl.resolve_rule(discom="NBPDCL", category="billing")
    with pytest.raises(rl.RuleUnavailable):
        rl.resolve_rule(discom="SBPDCL", category="billing", level=2)


def test_chain_lists_levels_in_order(use):
    use(
        make(id="l2", level=2, response_days=30, recipient_id="sbpdcl-appeal"),
        make(id="l1", level=1),
        make(id="l3", level=3, response_days=45),
    )
    chain = rl.escalation_chain(discom="SBPDCL", category="billing")
    assert [r.level for r in chain] == [1, 2, 3]
    assert chain[1].recipient_id == "sbpdcl-appeal"


def test_chain_stops_at_a_gap_and_never_skips_a_level(use):
    use(make(id="l1", level=1), make(id="l3", level=3))
    assert [r.level for r in rl.escalation_chain(discom="SBPDCL", category="billing")] == [1]


def test_chain_without_level_one_is_empty(use):
    use(make(id="l2", level=2))
    assert rl.escalation_chain(discom="SBPDCL", category="billing") == []
