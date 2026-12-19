from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", env_prefix="DEC_", extra="ignore"
    )

    environment: str = "dev"
    log_level: str = "INFO"

    openai_api_key: SecretStr | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    openai_base_url: str | None = Field(default=None, validation_alias="OPENAI_API_BASE")
    gen_model: str = "gpt-4o-mini"
    eval_model: str = "gpt-4o"
    llm_timeout_sec: int = 30
    llm_max_retries: int = 3
    max_revision_loops: int = 2

    data_dir: Path = PROJECT_ROOT / "data"
    delivery_logs_path: Path = PROJECT_ROOT / "data" / "delivery_logs.csv"
    customers_db_path: Path = PROJECT_ROOT / "data" / "customers.db"
    playbook_pdf_path: Path = PROJECT_ROOT / "data" / "exception_resolution_playbook.pdf"
    chroma_dir: Path = PROJECT_ROOT / "chroma_db"
    embedding_model: str = "BAAI/bge-small-en-v1.5"


@lru_cache
def get_settings() -> Settings:
    return Settings()