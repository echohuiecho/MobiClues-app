from fastapi import APIRouter, Response

from app import __version__
from app.api.schemas import HealthStatus, ServerMeta, UploadLimits
from app.config import get_settings
from app.db.session import database_ok

router = APIRouter()


def providers_ok() -> bool:
    settings = get_settings()
    keys = {
        "gemini": settings.gemini_api_key,
        "openai": settings.openai_api_key,
        "anthropic": settings.anthropic_api_key,
    }
    for name in settings.providers.values():
        if name in {"mock", "mlx"}:
            continue
        if not keys.get(name, ""):
            return False
    return True


@router.get("/healthz", response_model=HealthStatus)
def health(response: Response) -> HealthStatus:
    """Report whether the database and the configured providers are up."""
    database = "ok" if database_ok() else "down"
    providers = "ok" if providers_ok() else "down"
    status = "ok" if database == "ok" and providers == "ok" else "down"
    response.status_code = 200 if status == "ok" else 503
    return HealthStatus(status=status, database=database, providers=providers)


@router.get("/v1/meta", response_model=ServerMeta)
def meta() -> ServerMeta:
    """Return the wire version, active models, and upload limits."""
    settings = get_settings()
    return ServerMeta(
        api_version=__version__,
        providers=settings.providers,
        models=settings.active_models(),
        prompt_versions=settings.prompts,
        upload_limits=UploadLimits(
            max_bytes=settings.max_upload_bytes,
            max_long_side=settings.max_long_side,
        ),
    )
