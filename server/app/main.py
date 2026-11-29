from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi

from app import __version__
from app.api.admin import router as admin_router
from app.api.auth import ensure_bootstrap_admin
from app.api.auth import router as auth_router
from app.api.contract import router as contract_router
from app.api.errors import install_error_handlers
from app.api.extras import router as extras_router
from app.api.inventory import router as inventory_router
from app.api.messages import router as message_router
from app.api.meta import router as meta_router
from app.api.schemas import ClientChecks
from app.api.sessions import router as session_router
from app.api.trades import router as trade_router
from app.api.turns import router as turn_router
from app.observability import RequestIdMiddleware, configure_logging


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    from scripts.seed import upgrade_database
    from sqlalchemy.orm import Session

    from app.core.idempotency import fail_stale_pending
    from app.db.session import get_engine

    upgrade_database()
    from scripts.verify_models import verify

    print(verify())
    with Session(get_engine()) as database:
        ensure_bootstrap_admin(database)
        fail_stale_pending(database)
    from app.config import get_settings
    from app.net.bonjour import advertise

    settings = get_settings()
    zeroconf = advertise(settings)
    try:
        from app.providers.mlx_local import warm_local_models

        warm_local_models(settings)
        yield
    finally:
        from app.providers.mlx_local import release_local_models

        release_local_models()
        if zeroconf is not None:
            zeroconf.close()


configure_logging()
_DESCRIPTION = (
    "Wire version 1.0.0. Additive notes for the phone contract are in contracts/CHANGELOG.md."
)
app = FastAPI(
    title="MobiClues API",
    version=__version__,
    description=_DESCRIPTION,
    lifespan=lifespan,
)
app.add_middleware(RequestIdMiddleware)
install_error_handlers(app)
app.include_router(meta_router)
app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(session_router)
app.include_router(turn_router)
app.include_router(inventory_router)
app.include_router(message_router)
app.include_router(trade_router)
app.include_router(extras_router)
app.include_router(contract_router)


def custom_openapi() -> dict[str, object]:
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )
    _promote_summaries(schema)
    schemas = schema.setdefault("components", {}).setdefault("schemas", {})
    schemas["ClientChecks"] = ClientChecks.model_json_schema(
        ref_template="#/components/schemas/{model}"
    )
    app.openapi_schema = schema
    return schema


app.openapi = custom_openapi  # type: ignore[method-assign]


def _promote_summaries(schema: dict[str, object]) -> None:
    """This FastAPI build keeps the function name as the summary.

    The route docstring is the description. Swagger should show that sentence.
    """
    paths = schema.get("paths")
    if not isinstance(paths, dict):
        return
    for operations in paths.values():
        if not isinstance(operations, dict):
            continue
        for method, operation in operations.items():
            if method not in {"get", "post", "put", "patch", "delete"}:
                continue
            if not isinstance(operation, dict):
                continue
            description = operation.get("description")
            if not isinstance(description, str) or not description.strip():
                continue
            summary = description.strip().splitlines()[0]
            operation["summary"] = summary
            if description.strip() == summary:
                del operation["description"]
