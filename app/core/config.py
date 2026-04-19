from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
FRAME_DIR = DATA_DIR / "frames"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "SentinelMark"
    database_url: str = Field(
        default="postgresql+psycopg2://postgres:sentinel@localhost:5432/sentinelmark", alias="DATABASE_URL"
    )
    video_upload_dir: Path = Field(default=UPLOAD_DIR, alias="VIDEO_UPLOAD_DIR")
    frame_output_dir: Path = Field(default=FRAME_DIR, alias="FRAME_OUTPUT_DIR")
    faiss_index_path: Path = Field(default=DATA_DIR / "faiss_index", alias="FAISS_INDEX_PATH")
    frame_interval_sec: float = Field(default=2.0, alias="FRAME_INTERVAL_SEC")
    clip_model_name: str = Field(default="openai/clip-vit-large-patch14", alias="CLIP_MODEL_NAME")
    redis_url: str = Field(default="redis://localhost:6379/0", alias="REDIS_URL")
    celery_task_always_eager: bool = Field(default=False, alias="CELERY_TASK_ALWAYS_EAGER")
    gcs_bucket_name: str | None = Field(default=None, alias="GCS_BUCKET_NAME")
    gcs_prefix: str = Field(default="sentinelmark", alias="GCS_PREFIX")
    web3_provider_url: str | None = Field(default="https://rpc-amoy.polygon.technology/", alias="WEB3_PROVIDER_URL")
    blockchain_chain_id: int = Field(default=80002, alias="BLOCKCHAIN_CHAIN_ID")
    blockchain_chain_name: str = Field(default="polygon-amoy", alias="BLOCKCHAIN_CHAIN_NAME")
    blockchain_explorer_base_url: str | None = Field(
        default="https://amoy.polygonscan.com/tx/", alias="BLOCKCHAIN_EXPLORER_BASE_URL"
    )
    blockchain_private_key: str | None = Field(default=None, alias="BLOCKCHAIN_PRIVATE_KEY")
    blockchain_contract_address: str | None = Field(default=None, alias="BLOCKCHAIN_CONTRACT_ADDRESS")
    blockchain_anchor_recipient: str | None = Field(default=None, alias="BLOCKCHAIN_ANCHOR_RECIPIENT")
    youtube_api_key: str | None = Field(default=None, alias="YOUTUBE_API_KEY")
    crawler_query_count: int = Field(default=15, alias="CRAWLER_QUERY_COUNT")
    crawler_max_results_per_query: int = Field(default=10, alias="CRAWLER_MAX_RESULTS_PER_QUERY")
    crawler_generic_search_urls_raw: str = Field(default="", alias="CRAWLER_GENERIC_SEARCH_URLS")
    gemini_api_key: str | None = Field(default=None, alias="GEMINI_API_KEY")
    gemini_model_name: str = Field(default="gemini-1.5-flash", alias="GEMINI_MODEL_NAME")
    enable_gemini_verification: bool = Field(default=True, alias="ENABLE_GEMINI_VERIFICATION")
    enable_audio: bool = Field(default=True, alias="ENABLE_AUDIO")
    enable_suppression: bool = Field(default=True, alias="ENABLE_SUPPRESSION")

    @property
    def crawler_generic_search_urls(self) -> list[str]:
        return [part.strip() for part in self.crawler_generic_search_urls_raw.split(",") if part.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.video_upload_dir.mkdir(parents=True, exist_ok=True)
    settings.frame_output_dir.mkdir(parents=True, exist_ok=True)
    return settings
