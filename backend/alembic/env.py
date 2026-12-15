import os
from alembic import context
from sqlalchemy import create_engine
from app.config import settings
from app.db import Base
from app import models  # noqa: F401  (registers tables)

url = os.environ.get("MIGRATE_DATABASE_URL") or settings().database_url
engine = create_engine(url)
with engine.connect() as conn:
    context.configure(connection=conn, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()
