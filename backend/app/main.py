from logging import ERROR
from time import monotonic
from uuid import uuid4

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError, OperationalError

from app.core.config import ROOT, settings
from app.core.observability import APP_VERSION, operation_log
from app.database import models  # noqa: F401
from app.dependencies.access import DB
from app.modules.appointments import consolidated as booking_consolidated  # noqa: F401
from app.modules.appointments import extended as booking_extended  # noqa: F401
from app.modules.appointments import public as booking_public
from app.modules.appointments import realtime as agenda_realtime
from app.modules.appointments import router as appointments
from app.modules.auth import account
from app.modules.auth import router as auth
from app.modules.backups import router as backups
from app.modules.billing import router as billing
from app.modules.commercial import router as commercial
from app.modules.communications import router as communications
from app.modules.inventory import documents as inventory_documents  # noqa: F401
from app.modules.inventory import fulfillment as inventory_fulfillment  # noqa: F401
from app.modules.inventory import historical as inventory_historical  # noqa: F401
from app.modules.inventory import payable_reports as inventory_payable_reports  # noqa: F401
from app.modules.inventory import profitability as inventory_profitability  # noqa: F401
from app.modules.inventory import reports as inventory_reports  # noqa: F401
from app.modules.inventory import router as inventory
from app.modules.inventory import vendor_returns as inventory_vendor_returns  # noqa: F401
from app.modules.notifications import router as notifications
from app.modules.operations import appointments_prep as operation_prep  # noqa: F401
from app.modules.operations import customers as operation_customers  # noqa: F401
from app.modules.operations import media as operation_media  # noqa: F401
from app.modules.operations import public as operation_public
from app.modules.operations import references as operation_references  # noqa: F401
from app.modules.operations import scheduling as operation_scheduling  # noqa: F401
from app.modules.operations.router import router as operations
from app.modules.pos import approvals as pos_approvals  # noqa: F401
from app.modules.pos import cash as pos_cash  # noqa: F401
from app.modules.pos import finance as pos_finance  # noqa: F401
from app.modules.pos import funds as pos_funds  # noqa: F401
from app.modules.pos import insights as pos_insights  # noqa: F401
from app.modules.pos import pricing as pos_pricing  # noqa: F401
from app.modules.pos import reconciliation as pos_reconciliation  # noqa: F401
from app.modules.pos import router as pos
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
    revision_head = ScriptDirectory.from_config(
        Config(str(ROOT / "alembic.ini"))
    ).get_current_head()
    application = FastAPI(
        title="Raíz Beauty",
        version=APP_VERSION,
        docs_url=None if config.secure else "/docs",
        redoc_url=None if config.secure else "/redoc",
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[config.app_origin],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
        allow_headers=[
            "Content-Type",
            "X-Raiz-Request",
            "X-Raiz-Workspace",
            "Idempotency-Key",
            "X-Booking-Session",
            "X-Booking-Token",
        ],
        expose_headers=["X-Request-ID"],
    )

    @application.middleware("http")
    async def request_policy(request: Request, call_next):
        if request.url.path.startswith("/api/v1/"):
            started = monotonic()
            request_id = str(uuid4())
            request.state.request_id = request_id
            if request.method not in {"GET", "HEAD", "OPTIONS"}:
                if (
                    request.headers.get("origin") != config.app_origin
                    or request.headers.get("x-raiz-request") != "1"
                ):
                    response = error(403, "La solicitud no proviene de un origen autorizado.")
                else:
                    response = await dispatch(request, call_next)
            else:
                response = await dispatch(request, call_next)
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Request-ID"] = request_id
            operation_log(
                "http_request",
                request_id=request_id,
                method=request.method,
                route=getattr(request.scope.get("route"), "path", None),
                status=response.status_code,
                duration_ms=round((monotonic() - started) * 1000),
            )
            return response
        return await call_next(request)

    async def dispatch(request, next_handler):
        try:
            return await next_handler(request)
        except Exception as failure:
            operation_log(
                "http_error",
                level=ERROR,
                request_id=request.state.request_id,
                error_type=type(failure).__name__,
            )
            return error(500, "Ocurrió un error inesperado. Inténtalo de nuevo.")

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
        if revision != revision_head:
            raise HTTPException(503, "La base de datos requiere actualizar su esquema.")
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
        platform_settings.public,
        operations,
        operation_public.public,
        appointments.router,
        booking_public.router,
        agenda_realtime.router,
        pos.router,
        inventory.router,
    ):
        application.include_router(router, prefix="/api/v1")
    return application


app = create_app()
