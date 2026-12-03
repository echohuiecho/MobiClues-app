from __future__ import annotations

import os
import tomllib
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field

SERVER_ROOT = Path(__file__).resolve().parents[1]


class TierBand(BaseModel):
    name: str
    low: float
    high: float


class SimilarityConfig(BaseModel):
    weight: float = Field(default=0.85, ge=0, le=1)
    identity_centre: float = 0.6
    identity_steepness: float = 12.0
    profile_centre: float = 0.40
    profile_steepness: float = 10.0
    win_identity: float = 0.75
    win_fuzzy: float = 0.80


class ScoringConfig(BaseModel):
    conceptual: float
    cultural: float
    visual: float
    tiers: list[TierBand]
    similarity: SimilarityConfig = Field(default_factory=SimilarityConfig)

    def weight_sum(self) -> float:
        return self.conceptual + self.cultural + self.visual


class LearningScoring(BaseModel):
    version: str
    conceptual: float
    cultural: float
    visual: float
    cutoffs: tuple[float, float, float, float]


class VectorConfig(BaseModel):
    collection: str
    text_model: str
    text_dimensions: int
    vision_model: str
    visual_query_model: str
    visual_dimensions: int
    timeout_s: int
    limit: int


class OpenAIChatConfig(BaseModel):
    send_sampling: bool = True
    input_per_million: float = Field(ge=0)
    output_per_million: float = Field(ge=0)


class Settings(BaseModel):
    openai_chat: dict[str, OpenAIChatConfig] = Field(default_factory=dict)
    vectors: VectorConfig
    qdrant_url: str = ""
    qdrant_api_key: str = ""
    env: str
    host: str
    port: int
    database_url: str
    blob_dir: Path
    blob_store: str = "local"
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_jwt_secret: str = ""
    storage_bucket: str = "mobiclues-blobs"
    bonjour: bool
    gemini_api_key: str = ""
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    providers: dict[str, str]
    models: dict[str, str]
    prompts: dict[str, str]
    temperatures: dict[str, float]
    daily_usd_cap: float
    input_per_million: float
    output_per_million: float
    image_usd: float
    text_timeout_s: float
    image_timeout_s: float
    turn_timeout_s: float
    max_rounds: int
    near_miss_aggregate: float
    certain_aggregate: float
    max_upload_bytes: int
    max_long_side: int
    max_megapixels: int
    jpeg_quality: int
    assessor_samples: int
    assessor_extra_samples: int
    assessor_spread: float
    score_cache: bool
    chat_per_minute: int
    face_score_threshold: float
    face_min_px: int
    quiz_enabled: bool
    progress_stream: bool
    admin_friend_codes: set[str] = Field(default_factory=set)
    admin_emails: set[str] = Field(default_factory=set)
    bootstrap_admin_email: str = ""
    bootstrap_admin_name: str = ""
    bootstrap_admin_password: str = ""
    scoring: ScoringConfig = Field(
        default_factory=lambda: ScoringConfig(conceptual=0.4, cultural=0.35, visual=0.25, tiers=[])
    )
    learning_scoring: LearningScoring

    def provider(self, role: str) -> str:
        return self.providers[role]

    def model_for(self, role: str) -> str:
        provider = self.provider(role)
        category = "image" if role == "image" else "text"
        if provider == "mock":
            return f"mock-{category}"
        return self.models.get(f"{provider}_{role}", self.models[f"{provider}_{category}"])

    def active_models(self) -> dict[str, str]:
        return {"text": self.model_for("curator"), "image": self.model_for("image")}


_cached: Settings | None = None


def normalize_database_url(url: str) -> str:
    """Point Supabase and Heroku-style Postgres URLs at the psycopg 3 driver.

    Supabase shows `postgresql://...`, which SQLAlchemy would open with psycopg2.
    """
    url = url.strip()
    if url in {"supabase", "supabase://"}:
        # The Supabase Data API with SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY. No password.
        return "supabase://"
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url.removeprefix(prefix)
    return url


def reset_settings() -> None:
    global _cached
    _cached = None


def application_database_url(url: str) -> str:
    if url.strip() not in {"supabase", "supabase://"}:
        raise RuntimeError("Set DATABASE_URL=supabase to connect to the project's Data API")
    return "supabase://"


def get_settings() -> Settings:
    global _cached
    if _cached is None:
        _cached = load_settings()
    return _cached


def load_settings(root: Path | None = None) -> Settings:
    base = root or SERVER_ROOT
    load_dotenv(base / ".env", override=False)
    with (base / "config" / "default.toml").open("rb") as handle:
        raw = tomllib.load(handle)
    with (base / "config" / "scoring.toml").open("rb") as handle:
        scoring_raw = tomllib.load(handle)
    server = raw["server"]
    env = os.environ.get("MOBICLUES_ENV", server["env"])
    database_url = application_database_url(os.environ.get("DATABASE_URL", server["database_url"]))
    blob_dir = Path(os.environ.get("MOBICLUES_BLOB_DIR", server["blob_dir"]))
    if not blob_dir.is_absolute():
        blob_dir = (base / blob_dir).resolve()
    scoring = ScoringConfig(
        conceptual=float(scoring_raw["weights"]["conceptual"]),
        cultural=float(scoring_raw["weights"]["cultural"]),
        visual=float(scoring_raw["weights"]["visual"]),
        tiers=[TierBand.model_validate(band) for band in scoring_raw["tiers"]],
        similarity=SimilarityConfig.model_validate(scoring_raw.get("similarity", {})),
    )
    bonjour = _env_bool("MOBICLUES_BONJOUR", bool(server["bonjour"]))
    supabase_url = os.environ.get("SUPABASE_URL", "").strip()
    service_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    blob_store = os.environ.get("MOBICLUES_BLOB_STORE", "").strip().lower()
    if not blob_store:
        blob_store = "supabase" if supabase_url and service_key else "local"
    if blob_store not in {"local", "supabase"}:
        raise RuntimeError("MOBICLUES_BLOB_STORE must be local or supabase")
    if blob_store == "supabase" and not (supabase_url and service_key):
        raise RuntimeError("Supabase storage needs SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY")
    if env != "dev" and not (supabase_url and service_key):
        # Learners sign in with Supabase Auth; without it nobody can use a hosted server.
        raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required outside dev")
    if database_url == "supabase://" and not (supabase_url and service_key):
        raise RuntimeError("DATABASE_URL=supabase needs SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY")
    return Settings(
        openai_chat=raw.get("openai_chat", {}),
        vectors=VectorConfig.model_validate(raw["vectors"]),
        qdrant_url=os.getenv("QDRANT_URL", "").strip(),
        qdrant_api_key=os.getenv("QDRANT_API_KEY", "").strip(),
        env=env,
        host=str(server["host"]),
        port=int(server["port"]),
        database_url=database_url,
        learning_scoring=LearningScoring.model_validate(scoring_raw["learning"]),
        blob_dir=blob_dir,
        blob_store=blob_store,
        supabase_url=supabase_url,
        supabase_service_role_key=service_key,
        supabase_jwt_secret=os.environ.get("SUPABASE_JWT_SECRET", "").strip(),
        storage_bucket=os.environ.get("MOBICLUES_STORAGE_BUCKET", "mobiclues-blobs").strip(),
        bonjour=bonjour,
        gemini_api_key=os.environ.get("GEMINI_API_KEY", ""),
        openai_api_key=os.environ.get("OPENAI_API_KEY", ""),
        anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY", ""),
        providers=_providers(raw["providers"]),
        models={str(key): str(value) for key, value in raw["models"].items()},
        prompts={str(key): str(value) for key, value in raw["prompts"].items()},
        temperatures={str(key): float(value) for key, value in raw["temperatures"].items()},
        daily_usd_cap=float(raw["budget"]["daily_usd_cap"]),
        input_per_million=float(raw["prices"]["input_per_million"]),
        output_per_million=float(raw["prices"]["output_per_million"]),
        image_usd=float(raw["prices"]["image_usd"]),
        text_timeout_s=float(raw["timeouts"]["text_s"]),
        image_timeout_s=float(raw["timeouts"]["image_s"]),
        turn_timeout_s=float(raw["timeouts"]["turn_s"]),
        max_rounds=int(raw["session"]["max_rounds"]),
        near_miss_aggregate=float(raw["session"]["near_miss_aggregate"]),
        certain_aggregate=float(raw["session"]["certain_aggregate"]),
        max_upload_bytes=int(raw["upload"]["max_bytes"]),
        max_long_side=int(raw["upload"]["max_long_side"]),
        max_megapixels=int(raw["upload"]["max_megapixels"]),
        jpeg_quality=int(raw["upload"]["jpeg_quality"]),
        assessor_samples=int(raw["assessor"]["samples"]),
        assessor_extra_samples=int(raw["assessor"]["extra_samples"]),
        assessor_spread=float(raw["assessor"]["spread"]),
        score_cache=bool(raw["assessor"]["cache"]),
        chat_per_minute=int(raw["rate_limit"]["chat_per_minute"]),
        face_score_threshold=float(raw["face"]["score_threshold"]),
        face_min_px=int(raw["face"]["min_px"]),
        quiz_enabled=bool(raw["features"]["quiz"]),
        progress_stream=bool(raw["features"]["progress_stream"]),
        scoring=scoring,
        admin_friend_codes=_admin_codes(),
        admin_emails=_admin_emails(),
        bootstrap_admin_email=os.environ.get("MOBICLUES_ADMIN_EMAIL", "").strip().lower(),
        bootstrap_admin_name=os.environ.get("MOBICLUES_ADMIN_NAME", "").strip(),
        bootstrap_admin_password=os.environ.get("MOBICLUES_ADMIN_PASSWORD", ""),
    )


def _providers(configured: dict[str, object]) -> dict[str, str]:
    """Providers from default.toml, overridden by the environment.

    MOBICLUES_PROVIDERS=openai sets every role; MOBICLUES_PROVIDER_IMAGE=mock then changes one.
    A hosted server sets these instead of editing the committed config.
    """
    providers = {str(key): str(value) for key, value in configured.items()}
    everyone = os.environ.get("MOBICLUES_PROVIDERS", "").strip()
    if everyone:
        providers = dict.fromkeys(providers, everyone)
    for role in list(providers):
        single = os.environ.get(f"MOBICLUES_PROVIDER_{role.upper()}", "").strip()
        if single:
            providers[role] = single
    return providers


def _admin_emails() -> set[str]:
    raw = os.environ.get("MOBICLUES_ADMIN_EMAILS", "")
    return {part.strip().lower() for part in raw.split(",") if part.strip()}


def _admin_codes() -> set[str]:
    raw = os.environ.get("MOBICLUES_ADMIN_FRIEND_CODES", "")
    return {part.strip().upper() for part in raw.split(",") if part.strip()}


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.lower() in {"1", "true", "yes", "on"}
