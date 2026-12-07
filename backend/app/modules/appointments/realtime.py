from asyncio import wait_for

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.database.connection import engine
from app.dependencies.access import identity_for, tenant_context
from app.modules.appointments.models import AgendaSignal
from app.modules.commercial.service import enforce_operation
from app.modules.operations.service import branch_ids

router = APIRouter(prefix="/tenant")


def signal(db, tenant, branch, kind):
    db.add(AgendaSignal(tenant_id=tenant, branch_id=branch, kind=kind))


def read_signals(socket, scope, cursor):
    with Session(engine()) as db:
        account = identity_for(db, socket.cookies.get("rb_access"))
        ctx = tenant_context(socket, db, account)
        current = f"{ctx.id}:{account.session.branch_id or ''}"
        if current != scope:
            raise HTTPException(403)
        permission = next(
            (
                key
                for key in ("tenant.calendar.view_all", "tenant.calendar.view_own")
                if key in ctx.permissions
            ),
            None,
        )
        if permission is None:
            raise HTTPException(403)
        enforce_operation(db, ctx.id, permission)
        query = select(AgendaSignal).where(
            AgendaSignal.tenant_id == ctx.id,
            or_(AgendaSignal.branch_id.is_(None), AgendaSignal.branch_id.in_(branch_ids(ctx))),
        )
        last = db.scalar(query.with_only_columns(func.max(AgendaSignal.sequence))) or 0
        if cursor is None or cursor > last:
            return last, []
        rows = list(
            db.scalars(
                query.where(AgendaSignal.sequence > cursor)
                .order_by(AgendaSignal.sequence)
                .limit(100)
            )
        )
        events = [
            {
                "sequence": row.sequence,
                "kind": row.kind if permission.endswith("view_all") else "availability.changed",
            }
            for row in rows
        ]
        return (rows[-1].sequence if rows else cursor), events


@router.websocket("/calendar/live")
async def live(socket: WebSocket):
    if socket.headers.get("origin") != settings().app_origin:
        await socket.close(code=1008)
        return
    scope = socket.query_params.get("scope", "")
    try:
        cursor = int(socket.query_params["after"]) if "after" in socket.query_params else None
        cursor, events = await run_in_threadpool(read_signals, socket, scope, cursor)
    except (ValueError, HTTPException):
        await socket.close(code=1008)
        return
    await socket.accept()
    try:
        while True:
            await socket.send_json({"cursor": cursor, "events": events})
            try:
                await wait_for(socket.receive_text(), timeout=3)
            except TimeoutError:
                pass
            cursor, events = await run_in_threadpool(read_signals, socket, scope, cursor)
    except WebSocketDisconnect:
        return
    except HTTPException:
        await socket.close(code=1008)
