import pytest

from app.services import shortener


def test_generate_code_length_and_alphabet():
    code = shortener.generate_code()
    assert len(code) == 7
    assert set(code) <= set(shortener.BASE62)


@pytest.mark.parametrize("alias", ["ab", "has space", "x" * 17, "api", "DOCS", "bad/slash"])
def test_invalid_aliases(alias):
    with pytest.raises(shortener.AliasInvalid):
        shortener.validate_alias(alias)


def test_collision_is_retried(db_session, monkeypatch):
    shortener.create_short_url(db_session, "https://a.example", alias="taken1")
    codes = iter(["taken1", "taken1", "fresh01"])
    monkeypatch.setattr(shortener, "generate_code", lambda: next(codes))
    url = shortener.create_short_url(db_session, "https://b.example")
    assert url.short_code == "fresh01"


def test_gives_up_after_max_retries(db_session, monkeypatch):
    shortener.create_short_url(db_session, "https://a.example", alias="taken1")
    monkeypatch.setattr(shortener, "generate_code", lambda: "taken1")
    with pytest.raises(shortener.CodeGenerationFailed):
        shortener.create_short_url(db_session, "https://b.example")
