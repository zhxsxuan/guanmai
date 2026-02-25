"""Application configuration using Pydantic Settings."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    _ENV_FILE = Path(__file__).resolve().parent.parent / ".env"

    model_config = SettingsConfigDict(
        env_file=str(_ENV_FILE),
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # Application
    app_name: str = "观麦 AI 智能订单助手"
    app_version: str = "0.1.0"
    debug: bool = False

    # Database
    database_url: str = "postgresql+asyncpg://guanmai:guanmai_dev_2026@localhost:5432/guanmai_order"

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # CORS
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]

    # JWT
    jwt_secret_key: str = "dev-secret-key-change-in-production"
    jwt_expire_minutes: int = 1440  # 24 hours

    # LLM (OpenAI-compatible API — for text parsing)
    llm_api_base_url: str = "https://api.deepseek.com/v1"
    llm_api_key: str = ""
    llm_model: str = "deepseek-chat"

    # OCR (pluggable: vision_llm | paddleocr | tencent | baidu)
    ocr_provider: str = "vision_llm"
    # Vision LLM OCR settings (defaults to same as LLM if empty)
    ocr_api_base_url: str = ""  # Falls back to llm_api_base_url
    ocr_api_key: str = ""       # Falls back to llm_api_key
    ocr_model: str = ""         # Falls back to llm_model

    # Guanmai OpenAPI
    gm_appid: str = ""
    gm_secret: str = ""

    # Operator (wxbot) — for sending messages back to WeChat groups
    operator_url: str = "http://127.0.0.1:8765"  # operator HTTP API base URL

    # SKU matching
    sku_match_threshold: float = 0.7  # Below this → needs human review

    # Dify (fetch user chat history for context-aware parsing)
    dify_api_base_url: str = ""       # e.g. http://network.jancsitech.net:1210/v1
    dify_api_key: str = ""            # Dify app secret key (app-xxxx)
    use_dify: bool = False            # True=fetch Dify context, False=stateless


settings = Settings()
