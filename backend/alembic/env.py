from sqlalchemy import create_engine, pool

from alembic import context
from app.core.config import get_config
from app.models.entities import Base

if context.is_offline_mode():
    context.configure(url=get_config().database_url, target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    # Os testes informam a própria conexão; o uso normal vem do .env.
    url = context.config.attributes.get("url") or get_config().database_url
    with create_engine(url, poolclass=pool.NullPool).connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata, compare_server_default=True)
        with context.begin_transaction():
            context.run_migrations()
