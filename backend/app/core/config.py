"""Application settings, loaded from environment / the repo-root .env file.

No model identifiers are hardcoded elsewhere: every provider reads its model and endpoint
from here, and every default below can be overridden through the environment.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── app ──
    app_env: Literal["development", "test", "production"] = "development"
    app_secret_key: str = Field(default="insecure-dev-key", min_length=8)
    frontend_origin: str = "http://localhost:3000"
    cookie_secure: bool = False
    log_level: str = "INFO"
    log_content: bool = False
    access_token_ttl_s: int = 15 * 60
    refresh_token_ttl_s: int = 30 * 24 * 3600

    # ── datastores ──
    database_url: str = "postgresql+asyncpg://companion:companion@localhost:5433/companion"
    test_database_url: str = "postgresql+asyncpg://companion:companion@localhost:5433/companion_test"
    redis_url: str = "redis://localhost:6379/0"
    test_redis_url: str = "redis://localhost:6379/15"
    db_pool_size: int = 10

    # ── text LLM ──
    deepseek_api_key: str = ""
    llm_provider: Literal["openai_compatible", "fake"] = "openai_compatible"
    llm_base_url: str = "https://api.deepseek.com"
    llm_api_key: str = ""
    llm_model: str = "deepseek-flash"
    llm_supports_vision: bool = True
    llm_reasoning_style: Literal["deepseek", "openai", "none"] = "deepseek"
    llm_timeout_s: float = 60.0
    llm_max_tokens_text: int = 1200
    llm_max_tokens_voice: int = 300

    # ── vision ──
    vision_provider: Literal["openai_compatible", "disabled", "fake"] = "openai_compatible"
    vision_base_url: str = ""
    vision_api_key: str = ""
    vision_model: str = "deepseek-flash"

    # ── embeddings ──
    embedding_provider: Literal["inference", "openai_compatible", "hash"] = "inference"
    embedding_model: str = "BAAI/bge-m3"
    embedding_dim: int = 1024
    embedding_base_url: str = ""
    embedding_api_key: str = ""

    # ── memory ──
    memory_top_k: int = 6
    memory_min_similarity: float = 0.30
    memory_retrieval_timeout_ms: int = 600
    memory_extract_every_n_user_turns: int = 6
    memory_extract_idle_seconds: int = 120
    memory_merge_similarity: float = 0.88
    memory_conflict_similarity: float = 0.75
    working_memory_turns: int = 16
    working_memory_ttl_s: int = 24 * 3600

    # ── uploads ──
    upload_dir: str = "data/uploads"
    max_upload_mb: int = 10
    max_image_pixels: int = 40_000_000
    image_max_side: int = 2048

    # ── livekit ──
    livekit_url: str = "ws://localhost:7880"
    livekit_public_url: str = "ws://localhost:7880"
    livekit_api_key: str = "devkey"
    livekit_api_secret: str = "devsecret_change_me_at_least_32_chars"
    livekit_agent_name: str = "companion"
    agent_max_jobs: int = 4
    agent_num_idle_processes: int = 1
    console_user_email: str = "console@local.test"
    livekit_token_ttl_s: int = 2 * 3600

    # ── inference server ──
    inference_url: str = "http://localhost:8100"
    inference_api_key: str = ""
    stt_engine: Literal["mlx_whisper", "faster_whisper"] = "mlx_whisper"
    stt_model: str = "mlx-community/whisper-large-v3-turbo"
    stt_device: str = "auto"
    tts_engine: Literal["vieneu"] = "vieneu"
    tts_model_dir: str = "data/models/vieneu-v3-turbo"
    tts_default_voice: str = "Trúc Ly"
    tts_threads: int = 0

    # ── rate limits (requests per window) ──
    rate_limit_auth_per_min: int = 10
    rate_limit_messages_per_min: int = 30
    rate_limit_uploads_per_min: int = 20
    rate_limit_livekit_per_min: int = 10

    @field_validator("upload_dir", "tts_model_dir")
    @classmethod
    def _resolve_repo_relative(cls, v: str) -> str:
        p = Path(v)
        return str(p if p.is_absolute() else (REPO_ROOT / p))

    # derived
    @property
    def effective_llm_api_key(self) -> str:
        return self.llm_api_key or self.deepseek_api_key

    @property
    def effective_vision_base_url(self) -> str:
        return self.vision_base_url or self.llm_base_url

    @property
    def effective_vision_api_key(self) -> str:
        return self.vision_api_key or self.effective_llm_api_key

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
