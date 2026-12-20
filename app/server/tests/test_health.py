# 用途：/api/health 測試；含真實 PostgreSQL 連通與遷移檢查。日期：2026-11-30（M0-3）。
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text

from pathpilot import main
from pathpilot.db import get_engine

client = TestClient(main.app)


def test_health_ok_with_real_db() -> None:
    r = client.get("/api/health")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "ok" and body["db"] == "ok"
    assert body["version"]


def test_health_degraded_when_db_down(monkeypatch) -> None:
    monkeypatch.setattr(main, "ping_db", lambda: False)
    r = client.get("/api/health")
    assert r.status_code == 503
    assert r.json()["db"] == "error"


def test_migrations_applied() -> None:
    eng = get_engine()
    assert "app_meta" in inspect(eng).get_table_names()
    with eng.connect() as c:
        # 庫版本須等於遷移腳本的最新版本（2026-12-01 改為讀 head，不再寫死編號）
        from pathlib import Path

        from alembic.config import Config
        from alembic.script import ScriptDirectory

        head = ScriptDirectory.from_config(Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))).get_current_head()
        assert head >= "0004"
        assert c.execute(text("select version_num from alembic_version")).scalar() == head
