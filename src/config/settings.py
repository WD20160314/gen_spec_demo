"""Application settings loaded from .env file."""
import os
from pathlib import Path
from dotenv import load_dotenv
from pydantic import BaseModel, Field


def _find_env() -> Path:
    """Find .env file: look up from current dir, then project root."""
    for start in [Path.cwd(), Path(__file__).resolve().parent.parent.parent]:
        env_file = start / ".env"
        if env_file.exists():
            return env_file
    return Path(__file__).resolve().parent.parent.parent / ".env"


load_dotenv(_find_env())


class Settings(BaseModel):
    """Application configuration."""
    # LLM
    llm_base_url: str = Field(default_factory=lambda: os.getenv("LLM_BASE_URL", "https://api.deepseek.com/v1"))
    llm_api_key: str = Field(default_factory=lambda: os.getenv("LLM_API_KEY", ""))
    llm_model: str = Field(default_factory=lambda: os.getenv("LLM_MODEL", "deepseek-chat"))

    # Generation
    max_chars_per_chapter: int = int(os.getenv("MAX_CHARS_PER_CHAPTER", "80000"))
    temperature: float = float(os.getenv("TEMPERATURE", "0.3"))
    max_tokens: int = int(os.getenv("MAX_TOKENS", "16000"))

    # Output
    default_output_dir: str = os.getenv("DEFAULT_OUTPUT_DIR", "./output")


settings = Settings()
