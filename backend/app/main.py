from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError, OperationalError

from app.core.config import settings
from app.database import models  # noqa: F401
from app.dependencies.access import DB
from app.modules.auth import account
from app.modules.auth import router as auth
from app.modules.backups import router as backups
from app.modules.billing import router as billing
from app.modules.commercial import router as commercial
from app.modules.communications import router as communications
from app.modules.notifications import router as notifications
from app.modules.reports import router as reports
from app.modules.roles import router as roles
from app.modules.settings import router as platform_settings
from app.modules.support import router as support
from app.modules.tenants import platform
from app.modules.tenants import router as tenant
from app.modules.users import platform as platform_users
from app.modules.users import router as users


def error(status, message, **fields):
    return JSONResponse({"detail": message, **fields}, status_code=status)


def create_app():
    config = settings()
    application = FastAPI(
        title="Raíz Beauty",
        version="2.0",
        docs_url=None if config.secure else "/docs",
        redoc_url=None if config.secure else "/redoc",
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[config.app_origin],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=["Content-Type", "X-Raiz-Request", "X-Raiz-Workspace"],
    )

    @application.middleware("http")
    async def request_policy(request: Request, call_next):
        if request.url.path.startswith("/api/v1/"):
            if request.method not in {"GET", "HEAD", "OPTIONS"}:
                if (
                    request.headers.get("origin") != config.app_origin
                    or request.headers.get("x-raiz-request") != "1"
                ):
                    return error(403, "La solicitud no proviene de un origen autorizado.")
            response = await call_next(request)
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Content-Type-Options"] = "nosniff"
            return response
        return await call_next(request)

    @application.exception_handler(RequestValidationError)
    async def invalid(_request, exc):
        return error(
            422,
            "Revisa los datos del formulario.",
            fields=[
                {"path": ".".join(map(str, item["loc"])), "message": item["msg"]}
                for item in exc.errors()
            ],
        )

    @application.exception_handler(IntegrityError)
    async def conflict(_request, _exc):
        return error(409, "Ya existe un registro con estos datos o la relación no es válida.")

    @application.exception_handler(OperationalError)
    async def database_busy(_request, _exc):
        return error(503, "La base de datos no está disponible. Inténtalo de nuevo.")

    @application.get("/api/v1/health", tags=["Sistema"])
    def health():
        return {"status": "ok"}

    @application.get("/api/v1/ready", tags=["Sistema"])
    def ready(db: DB):
        try:
            revision = db.scalar(text("SELECT version_num FROM alembic_version"))
        except DBAPIError:
            raise HTTPException(503, "La base de datos no está lista.") from None
        if not revision:
            raise HTTPException(503, "Ejecuta las migraciones.")
        return {"status": "ready"}

    for router in (
        auth.router,
        account.router,
        platform.router,
        tenant.router,
        users.router,
        platform_users.platform,
        platform_users.auth,
        roles.router,
        tenant.public,
        commercial.platform,
        commercial.tenant,
        billing.platform,
        billing.tenant,
        communications.router,
        notifications.platform,
        notifications.tenant,
        support.platform,
        support.tenant,
        backups.router,
        reports.router,
        platform_settings.router,
    ):
        application.include_router(router, prefix="/api/v1")
    return application


app = create_app()
