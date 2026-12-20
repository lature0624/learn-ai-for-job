# 用途：Alembic 遷移環境；數據庫地址取自 pathpilot.config（.secrets/db.env）。日期：2026-11-30（M0-3）。
from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

from pathpilot import models  # noqa: F401  確保模型已註冊到 metadata
from pathpilot.config import get_settings
from pathpilot.db import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """離線模式：只輸出 SQL。"""
    context.configure(
        url=get_settings().db_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """在線模式：連庫執行。"""
    engine = create_engine(get_settings().db_url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
