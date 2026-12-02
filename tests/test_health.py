from fastapi.testclient import TestClient

from legaloo.main import app


def test_health() -> None:
    with TestClient(app) as c:
        assert c.get("/health").json() == {"status": "ok"}


def test_settings_strip_pasted_whitespace_and_quotes() -> None:
    from legaloo.core.config import Settings

    s = Settings(
        gemini_api_key=' "abc123"\n', llm_model="gemini-x \n", jwt_secret="s\n"
    )
    assert (s.gemini_api_key, s.llm_model, s.jwt_secret) == ("abc123", "gemini-x", "s")
