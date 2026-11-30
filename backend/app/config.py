"""Central configuration (12-factor, env driven)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Lumina Agent"
    env: str = "development"
    api_prefix: str = "/api"
    cors_origins: str = "http://localhost:5173,http://localhost:8080"
    public_base_url: str = "http://localhost:8000"   # used for Instagram (needs public media URL)
    frontend_base_url: str = "http://localhost:5173"

    # --- LLM / model providers -------------------------------------------------
    anthropic_api_key: str | None = None
    claude_model: str = "claude-sonnet-5-5"           # reasoning, vision analysis, critic
    claude_fast_model: str = "claude-haiku-5-5"       # feedback parsing, captions
    use_agent_sdk: bool = True                         # Claude Agent SDK w/ project skills for Coach & Story

    gemini_api_key: str | None = None
    gemini_image_model: str = "gemini-2.5-flash-image"  # generative edit / dream-scene / persona
    gemini_text_model: str = "gemini-2.5-flash"

    # --- Privacy / ephemeral processing ---------------------------------------
    data_dir: Path = Path("/tmp/lumina")
    ephemeral_ttl_minutes: int = 15                    # RFP 6.3: delete within 15 min of last activity
    max_upload_mb: int = 40
    max_pixels: int = 50_000_000
    secret_key: str = "change-me-in-production-please-32b+"
    share_max_days: int = 7

    # --- Agent policy ---------------------------------------------------------
    identity_threshold: float = 0.85                   # FR-AIM-06
    critic_max_retries: int = 2
    max_versions: int = 40                             # FR-AIM-02 (>=20)
    router_cloud_gain_threshold: float = 0.08          # escalate to cloud only if quality gain beats this
    router_weights: str = "quality=0.40,identity=0.30,latency=0.10,cost=0.10,privacy=0.10"

    # --- Social publishing (official OAuth apps) ------------------------------
    meta_app_id: str | None = None
    meta_app_secret: str | None = None
    meta_graph_version: str = "v23.0"
    linkedin_client_id: str | None = None
    linkedin_client_secret: str | None = None
    linkedin_api_version: str = "202510"
    publish_dry_run: bool = True                       # never hits networks unless explicitly disabled

    @property
    def skills_dir(self) -> Path:
        here = Path(__file__).resolve()
        for parent in here.parents:
            cand = parent / ".claude" / "skills"
            if cand.exists():
                return cand
        return here.parents[1] / ".claude" / "skills"

    @property
    def project_root(self) -> Path:
        return self.skills_dir.parents[1]

    @property
    def has_claude(self) -> bool:
        return bool(self.anthropic_api_key)

    @property
    def has_gemini(self) -> bool:
        return bool(self.gemini_api_key)

    def weights(self) -> dict[str, float]:
        out: dict[str, float] = {}
        for pair in self.router_weights.split(","):
            k, _, v = pair.partition("=")
            out[k.strip()] = float(v)
        return out


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    return s
