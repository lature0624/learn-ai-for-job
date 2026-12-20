# 用途：市場依據預算測試（2026-12-20）：預算後各路線都在緩存裡；緩存新鮮時不等鎖；只有正式環境啟動背景線程。
import threading

from fastapi.testclient import TestClient

from pathpilot import main, skills
from pathpilot.db import get_engine


def test_warm_and_no_wait():
    skills.clear_cache()
    skills.warm()
    assert set(skills._bcache) == set(skills.ROUTES)
    got = []
    with get_engine().connect() as c, skills._block:      # 有別的路線正在重算
        t = threading.Thread(target=lambda: got.append(skills._basis_load(c, "A")), daemon=True)
        t.start()
        t.join(5)
        assert got and got[0][0] is skills._bcache["A"][1]


def test_only_prod_starts_thread(monkeypatch):
    ran = threading.Event()
    monkeypatch.setattr(skills, "keep_warm", ran.set)
    with TestClient(main.app):
        assert not ran.wait(.3)
    s = main.get_settings().model_copy(update={"APP_ENV": "prod"})
    monkeypatch.setattr(main, "get_settings", lambda: s)
    with TestClient(main.app):
        assert ran.wait(5)
