import json

import pytest

from app.core.config import Settings
from app.services import recipients as rec

GOOD = {
    "id": "sbpdcl-test",
    "discom": "SBPDCL",
    "categories": ["*"],
    "name": "SBPDCL Test Office",
    "email": "Office@Example.org",
    "official_source_url": "https://example.org/contact",
    "verified_on": "2026-12-02",
    "verified_by": "tester",
    "active": True,
}


@pytest.fixture
def use(tmp_path, monkeypatch):
    def _use(*entries, app_env="development", raw=None):
        path = tmp_path / "recipients.json"
        path.write_text(raw if raw is not None else json.dumps({"recipients": list(entries)}))
        s = Settings(recipients_file=str(path), app_env=app_env)
        monkeypatch.setattr(rec, "get_settings", lambda: s)

    return _use


def test_packaged_default_file_has_no_recipients(monkeypatch):
    # Ignore a developer's own .env and variables: this test is about the packaged file.
    s = Settings(_env_file=None, recipients_file="")
    monkeypatch.setattr(rec, "get_settings", lambda: s)
    assert rec.load_recipients() == []
    with pytest.raises(rec.RecipientUnavailable):
        rec.resolve_recipient(discom="SBPDCL", category="no_power")


def test_valid_entry_is_loaded_and_email_is_lowercased(use):
    use(GOOD)
    (r,) = rec.load_recipients()
    assert r.email == "office@example.org" and r.verified_on.isoformat() == "2026-12-02"
    assert rec.resolve_recipient(discom="SBPDCL", category="billing") == r


@pytest.mark.parametrize(
    "change",
    [
        {"official_source_url": None},  # a real recipient must name its official source
        {"official_source_url": "http://example.org/contact"},  # and it must be https
        {"verified_on": None},
        {"verified_on": "yesterday"},
        {"verified_by": ""},
        {"email": "not-an-email"},
        {"email": "a@b.org, c@d.org"},  # never two addresses in one entry
        {"discom": "OTHER"},
        {"categories": []},
        {"categories": ["not_a_category"]},
        {"active": False},
        {"active": "yes"},  # only a real true counts
        {"name": " "},
        {"id": ""},
    ],
)
def test_incomplete_or_malformed_entries_are_never_used(use, change):
    use({**GOOD, **change})
    assert rec.load_recipients() == []


def test_test_recipient_works_only_in_development(use):
    entry = {**GOOD, "test_only": True, "official_source_url": None}
    use(entry, app_env="development")
    assert len(rec.load_recipients()) == 1
    use(entry, app_env="production")
    assert rec.load_recipients() == []


def test_duplicate_ids_keep_only_the_first(use):
    use(GOOD, {**GOOD, "email": "other@example.org"})
    (r,) = rec.load_recipients()
    assert r.email == "office@example.org"


@pytest.mark.parametrize("raw", ["not json", "[]", '{"recipients": "x"}', "{}"])
def test_unreadable_file_means_no_recipients(use, raw):
    use(raw=raw)
    assert rec.load_recipients() == []


def test_missing_file_means_no_recipients(monkeypatch, tmp_path):
    s = Settings(recipients_file=str(tmp_path / "nope.json"))
    monkeypatch.setattr(rec, "get_settings", lambda: s)
    assert rec.load_recipients() == []


def test_exact_category_beats_catch_all(use):
    specific = {**GOOD, "id": "meter-desk", "categories": ["meter"], "email": "meter@example.org"}
    use(GOOD, specific)
    assert rec.resolve_recipient(discom="SBPDCL", category="meter").id == "meter-desk"
    assert rec.resolve_recipient(discom="SBPDCL", category="billing").id == "sbpdcl-test"


def test_a_tie_is_refused_not_guessed(use):
    use(GOOD, {**GOOD, "id": "second", "email": "second@example.org"})
    with pytest.raises(rec.RecipientUnavailable):
        rec.resolve_recipient(discom="SBPDCL", category="billing")


def test_other_discom_has_no_recipient(use):
    use(GOOD)
    with pytest.raises(rec.RecipientUnavailable):
        rec.resolve_recipient(discom="NBPDCL", category="billing")


def test_level_defaults_to_one_and_a_bad_level_is_ignored(use):
    use(GOOD, {**GOOD, "id": "l2", "level": 2})
    assert {r.id: r.level for r in rec.load_recipients()} == {"sbpdcl-test": 1, "l2": 2}
    for bad in (0, 6, True, "2", 2.0, None):
        use({**GOOD, "level": bad})
        assert rec.load_recipients() == [], bad


def test_a_level_2_office_is_not_a_candidate_for_the_first_recipient(use):
    use(GOOD, {**GOOD, "id": "l2", "level": 2, "email": "l2@example.org"})
    assert rec.resolve_recipient(discom="SBPDCL", category="no_power").id == "sbpdcl-test"
    assert rec.resolve_recipient(discom="SBPDCL", category="no_power", level=2).id == "l2"
    with pytest.raises(rec.RecipientUnavailable):
        rec.resolve_recipient(discom="SBPDCL", category="no_power", level=3)


def test_a_recipient_named_by_id_must_match_discom_category_and_level(use):
    use(GOOD, {**GOOD, "id": "l2", "level": 2, "categories": ["billing"]})
    ok = {"discom": "SBPDCL", "category": "billing", "level": 2}
    assert rec.resolve_recipient_by_id("l2", **ok).id == "l2"
    for bad in (
        {**ok, "level": 1},  # not for this level
        {**ok, "discom": "NBPDCL"},  # another DISCOM
        {**ok, "category": "no_power"},  # category not covered
    ):
        with pytest.raises(rec.RecipientUnavailable):
            rec.resolve_recipient_by_id("l2", **bad)
    for missing in ("nope", None, ""):
        with pytest.raises(rec.RecipientUnavailable):
            rec.resolve_recipient_by_id(missing, **ok)
