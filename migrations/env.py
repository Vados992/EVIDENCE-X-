"""Alembic migration entry; DATABASE_URL supplied by deployment environment."""
from logging.config import fileConfig
import os
from alembic import context
from sqlalchemy import engine_from_config, pool
from app.db import Base
from app import national_v3, reconcile_v3, lineage_v6, courts_v6, intelligence_v12, semantic_v13, eie_cycle_v15, discovery_v17  # noqa: F401: model registration

config=context.config
if config.config_file_name:
    fileConfig(config.config_file_name)
url=os.getenv('DATABASE_URL')
if url:
    config.set_main_option('sqlalchemy.url',url.replace('%','%%'))
target_metadata=Base.metadata

def run_migrations_offline():
    context.configure(url=config.get_main_option('sqlalchemy.url'), target_metadata=target_metadata,
                      literal_binds=True, dialect_opts={'paramstyle':'named'})
    with context.begin_transaction(): context.run_migrations()

def run_migrations_online():
    connectable=engine_from_config(config.get_section(config.config_ini_section,pool.NullPool),
                                   prefix='sqlalchemy.',poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(connection=connection,target_metadata=target_metadata,compare_type=True)
        with context.begin_transaction(): context.run_migrations()
if context.is_offline_mode():run_migrations_offline()
else:run_migrations_online()
