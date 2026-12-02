from alembic import context
from app.core.config import settings
from app.database import models  # noqa: F401
from app.database.base import Base
from app.database.connection import engine

if context.is_offline_mode():
    context.configure(url=settings().db_url(), target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    with engine().begin() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()
