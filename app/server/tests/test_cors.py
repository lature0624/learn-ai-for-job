# 用途：App 跨域（2026-12-20）：只放行 App 的固定來源，其他網站不放行，不允許帶 Cookie。
from fastapi.testclient import TestClient

from pathpilot.main import APP_ORIGINS, app


def test_cors():
    c = TestClient(app)
    h = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization,content-type"}
    for o in APP_ORIGINS:
        r = c.options("/api/auth/login", headers={"Origin": o, **h})
        assert r.status_code == 200 and r.headers["access-control-allow-origin"] == o and "access-control-allow-credentials" not in r.headers
    assert "access-control-allow-origin" not in c.options("/api/auth/login", headers={"Origin": "https://evil.example", **h}).headers
