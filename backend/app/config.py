from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Values come from the environment, then from .env at the repository root."""

    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", extra="ignore", hide_input_in_errors=True
    )

    nebius_api_key: SecretStr = SecretStr("")
    nebius_base_url: str = "https://api.tokenfactory.nebius.com/v1"
    nebius_model: str = "nvidia/Nemotron-3.5-Super-VL"
    cost_limit_usd: float = Field(default=5.0, ge=0, allow_inf_nan=False)
    # List prices and context size from the Nebius model page. Change them with the model.
    price_input_usd_per_million: float = Field(default=0.30, ge=0, allow_inf_nan=False)
    price_output_usd_per_million: float = Field(default=0.90, ge=0, allow_inf_nan=False)
    model_context_tokens: int = Field(default=1_048_576, gt=0)
    database_path: Path = Path("data/app.sqlite3")
    ffmpeg_path: str = ""
    # S is used until the technical test has decided. S makes one call, D makes three.
    detection_method: Literal["S", "D"] = "S"
    media_input: Literal["video", "frames"] = "video"
    # Protection for a public server. The saved example keeps working after these are used up.
    live_runs_per_day: int = Field(default=20, ge=0)
    max_upload_mb: int = Field(default=500, ge=1)
    # Delete tasks after this many days, except those with a test. 0 keeps them.
    task_days: int = Field(default=0, ge=0)

    @property
    def has_api_key(self) -> bool:
        return bool(self.nebius_api_key.get_secret_value().strip())

    @property
    def database_file(self) -> Path:
        # Joining an absolute path replaces REPO_ROOT, so both forms work.
        return REPO_ROOT / self.database_path

    @property
    def media_folder(self) -> Path:
        return self.database_file.parent / "media"
