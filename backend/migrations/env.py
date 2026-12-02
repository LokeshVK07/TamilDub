from alembic import context

from app.core.config import Settings
from app.database import Database
from app.dubbing import models as dubbing_models  # noqa: F401
from app.models import Base
from app.translation import models as translation_models  # noqa: F401
from app.workflow import Workflow  # noqa: F401

settings = Settings()
target_metadata = Base.metadata

if context.is_offline_mode():
    context.configure(
        url=settings.database_url, target_metadata=target_metadata, literal_binds=True
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    settings.initialize()
    database = Database(settings)
    with database.engine.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata, render_as_batch=True
        )
        with context.begin_transaction():
            context.run_migrations()
