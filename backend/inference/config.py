from __future__ import annotations

from functools import lru_cache

from pydantic_settings import SettingsConfigDict

from app.core.config import BACKEND_DIR, REPO_ROOT, Settings


class InferenceSettings(Settings):
    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT / ".env"), str(BACKEND_DIR / ".env")), env_file_encoding="utf-8", extra="ignore"
    )
    inference_host: str = "127.0.0.1"
    inference_port: int = 8100
    stt_languages: str = "vi,en"  # restrict language ID to these (avoids zh/ja misdetections on short clips)
    stt_vi_prompt: str = "Cuộc trò chuyện tiếng Việt, đôi khi xen tiếng Anh như deploy, meeting, project, deadline."
    tts_watermark: bool = True
    inference_preload: str = "stt,tts,embed"  # which engines to load at startup
    embedding_device: str = "auto"


@lru_cache
def get_inference_settings() -> InferenceSettings:
    return InferenceSettings()
