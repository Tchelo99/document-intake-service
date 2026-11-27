from decimal import Decimal
from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore")

    database_url: str

    llm_base_url: str = "https://api.deepseek.com"
    llm_api_key: SecretStr = SecretStr("")
    llm_model: str
    llm_timeout_seconds: float = 30
    llm_max_tokens: int = 2000
    llm_price_input_cache_hit_per_mtok: Decimal
    llm_price_input_cache_miss_per_mtok: Decimal
    llm_price_output_per_mtok: Decimal

    prompt_version: str = "v1"
    max_invoice_chars: int = 20000

    api_bearer_token: SecretStr = SecretStr("")

    langfuse_host: str = ""
    langfuse_public_key: str = ""
    langfuse_secret_key: SecretStr = SecretStr("")
    langfuse_ui_url: str = "http://localhost:3001"
    langfuse_project_id: str = ""

    git_sha: str = "nogit"


@lru_cache
def get_settings() -> Settings:
    return Settings()
