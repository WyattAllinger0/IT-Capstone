from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


def repo_root() -> Path:
    env = os.environ.get("REPO_ROOT")
    if env:
        return Path(env).resolve()
    # src/film_pipeline/settings.py -> repo root
    return Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    film_stack_profile: str = "5070"
    comfyui_url: str = "http://127.0.0.1:8188"
    comfy_output_dir: str = ""
    comfy_input_dir: str = ""
    events_store_url: str = "http://127.0.0.1:8788"
    events_api_key: str = "dev-key-change-me"
    events_db_path: str = "data/events.db"
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:7b"
    vlm_model: Optional[str] = None  # Ticket B rubric/scoring; defaults to ollama_model when unset
    kulla_enabled: bool = False
    kulla_project_id: str = ""
    kulla_control_addr: str = ""  # optional control-plane HTTP address (unused in substrate-only mode)
    film_scene_max_attempts: int = 3
    film_projects_dir: str = "data/film-projects"
    ffmpeg_enabled: bool = True
    comfy_comparison_timeout_s: float = 1800.0
    comfy_comparison_poll_s: float = 5.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
