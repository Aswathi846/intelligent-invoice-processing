"""Runtime configuration. Secrets are never stored in the repository."""
from dataclasses import dataclass, field
from pathlib import Path
import os

@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("DATA_DIR", "var")))
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", ""))
    api_token: str = field(default_factory=lambda: os.getenv("API_TOKEN", ""))
    max_bytes: int = 12 * 1024 * 1024
    max_pages: int = 8
    max_attempts: int = 3
    lease_seconds: int = 300
    poll_seconds: float = 1.0
    llm_enabled: bool = field(default_factory=lambda: os.getenv("LLM_ENABLED", "false").lower() == "true")
    llm_key: str = field(default_factory=lambda: os.getenv("LLM_API_KEY", ""))
    llm_url: str = field(default_factory=lambda: os.getenv("LLM_API_URL", "https://api.openai.com/v1/chat/completions"))
    llm_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", "gpt-4.1-mini"))

    def __post_init__(self):
        self.data_dir = Path(self.data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        (self.data_dir / "uploads").mkdir(exist_ok=True)
        if self.llm_enabled and not self.llm_key:
            raise ValueError("LLM_ENABLED requires LLM_API_KEY")
