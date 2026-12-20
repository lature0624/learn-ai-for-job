# 用途：SQLAlchemy 引擎、會話與 ORM 基類。日期：2026-11-30（M0-3）。
# 低內存配置：連接池小（PostgreSQL max_connections=30，與其他任務共用）。
from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    """全部 ORM 模型的基類。"""


@lru_cache
def get_engine() -> Engine:
    """建立（並緩存）數據庫引擎。"""
    return create_engine(
        get_settings().db_url,
        pool_size=3,
        max_overflow=2,
        pool_pre_ping=True,
        pool_recycle=1800,
        connect_args={"connect_timeout": 3},
    )


def get_session() -> Iterator[Session]:
    """FastAPI 依賴：每個請求一個會話。"""
    factory = sessionmaker(bind=get_engine(), expire_on_commit=False)
    with factory() as session:
        yield session


def ping_db() -> bool:
    """數據庫可連通則返回 True。"""
    try:
        with get_engine().connect() as conn:
            conn.execute(text("select 1"))
        return True
    except Exception:
        return False
