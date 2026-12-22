from alembic import context
from sqlalchemy import create_engine, pool

from newsrouter.config import settings
from newsrouter.models import Base

url = context.config.attributes.get("url") or settings.database_url

with create_engine(url, poolclass=pool.NullPool).connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
