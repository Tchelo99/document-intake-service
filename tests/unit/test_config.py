from decimal import Decimal

import pytest

from app.config import Settings

REQUIRED_ENV = {
    "DATABASE_URL": "postgresql+psycopg://u:p@db:5432/intake",
    "LLM_MODEL": "deepseek-flash",
    "LLM_PRICE_INPUT_CACHE_HIT_PER_MTOK": "0.07",
    "LLM_PRICE_INPUT_CACHE_MISS_PER_MTOK": "0.27",
    "LLM_PRICE_OUTPUT_PER_MTOK": "1.10",
}


@pytest.fixture
def required_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for field in Settings.model_fields:
        monkeypatch.delenv(field.upper(), raising=False)
    for name, value in REQUIRED_ENV.items():
        monkeypatch.setenv(name, value)


@pytest.mark.usefixtures("required_env")
def test_prices_are_decimals_from_env() -> None:
    settings = Settings()

    assert settings.llm_price_input_cache_hit_per_mtok == Decimal("0.07")
    assert settings.llm_price_input_cache_miss_per_mtok == Decimal("0.27")
    assert settings.llm_price_output_per_mtok == Decimal("1.10")


@pytest.mark.usefixtures("required_env")
def test_defaults_match_the_prd() -> None:
    settings = Settings()

    assert settings.llm_base_url == "https://api.deepseek.com"
    assert settings.llm_timeout_seconds == 30
    assert settings.llm_max_tokens == 2000
    assert settings.prompt_version == "v1"
    assert settings.max_invoice_chars == 20000
    assert settings.langfuse_host == ""
    assert settings.langfuse_ui_url == "http://localhost:3001"
    assert settings.git_sha == "nogit"


@pytest.mark.usefixtures("required_env")
def test_secrets_are_not_shown_in_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_API_KEY", "sk-test-value")

    settings = Settings()

    assert settings.llm_api_key.get_secret_value() == "sk-test-value"
    assert "sk-test-value" not in repr(settings)


def test_missing_required_variable_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in REQUIRED_ENV:
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(ValueError, match="database_url"):
        Settings()
