# 用途：工具包測試（M17-2，2026-12-20）：清單完整、所屬技能存在、版本核對、失敗累計和告警退出碼。
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete

from pathpilot import radar, skill_seed, toolkits
from pathpilot.db import get_engine
from pathpilot.models import ToolkitCheck

NOW = datetime(2026, 12, 21, 4, 15, tzinfo=timezone.utc)
NO_TOOLS = {"A1-3", "B0-3", "B0-4", "B0-5"}  # 改動前就沒有列工具的 A、B 技能


class Resp:
    """假的 HTTP 回應。"""

    def __init__(self, text="", status=200, tag=None):
        self.text, self.status_code, self.tag = text, status, tag

    def json(self):
        return {"tag_name": self.tag} if self.tag else {}


class Web:
    """按函數返回回應的假客戶端。"""

    def __init__(self, fn):
        self.fn, self.urls = fn, []

    def get(self, url):
        self.urls.append(url)
        return self.fn(url)


def good(url):
    """所有工具都核對得過的回應。"""
    if "api.github.com" in url:
        return Resp(tag="v1.2.3")
    return Resp(" ".join(i["check"]["expect"] for i in toolkits.items() if "expect" in i.get("check", {}))
                + ' KiCad 9.0.1 class="version">\n2.50.1 Download Python 3.14.1')


@pytest.fixture()
def clean():
    def wipe():
        with get_engine().begin() as c:
            c.execute(delete(ToolkitCheck))
    wipe()
    yield
    wipe()


def test_catalog_valid():
    """key 不重複，技能代碼存在，check 寫法正確，開放技能沒有漏掉工具。"""
    codes, keys = {s["code"] for s in skill_seed.SKILLS}, [i["key"] for i in toolkits.items()]
    assert len(keys) == len(set(keys)) and all(len(k) <= 40 for k in keys)
    for i in toolkits.items():
        assert set(i["skills"]) == set(skill_seed.REGIONS) and any(i["skills"].values()), i["key"]
        assert all(set(v) <= codes and len(v) == len(set(v)) for v in i["skills"].values()), i["key"]
        c = i.get("check")
        assert c is None or set(c) == {"repo"} or {"url", "expect"} <= set(c) <= {"url", "expect", "version"}, i["key"]
        if i.get("ai"):  # M15-2：兩地的 AI 工具一致
            assert i["skills"]["mainland"] == i["skills"]["hk"], i["key"]
    assert {c for c in codes if c[0] in "AB" and not toolkits.tools_for(c, "mainland")} == NO_TOOLS


def test_gap_filled_and_renamed():
    """雷達列出的缺口已補，改名的帶舊名；雷達詞庫的代碼與工具包一致。"""
    for code, tool, term in (("A0-2", "Figma", "Figma"), ("A1-1", "ComfyUI", "ComfyUI"), ("B1-2", "數字人（即夢、剪映）", "數字人")):
        assert tool in toolkits.tools_for(code, "mainland") and tool in toolkits.tools_for(code, "hk")
        assert code in radar.TERMS[term][1]
    assert "TRAE 編程輕量版（原扣子）" in toolkits.tools_for("D1-3", "mainland")
    assert not any("扣子" in t for t in toolkits.tools_for("D1-3", "hk"))


def test_check_records_version_then_failure(clean):
    """通過記版本和日期；之後不過時保留上次結果，一天內重跑不重複累計，恢復後清零。"""
    web = Web(good)
    assert toolkits.check(get_engine(), web, NOW) == {}
    assert len(web.urls) == sum(bool(i.get("check")) for i in toolkits.items())

    def row(key):
        with get_engine().connect() as c:
            return c.execute(ToolkitCheck.__table__.select().where(ToolkitCheck.key == key)).one()
    assert (row("Dify").version, row("KiCad").version, row("Git").version, row("Python").version) == ("v1.2.3", "9.0.1", "2.50.1", "3.14.1")
    assert row("豆包").version is None and row("豆包").verified_at == NOW

    def broken(url):
        if "dify" in url:
            raise TimeoutError("slow")
        return Resp("全新品牌") if "doubao" in url else good(url)
    for days, want in ((7, 1), (7.5, 1), (14, 2)):
        bad = toolkits.check(get_engine(), Web(broken), NOW + timedelta(days=days))
        assert {k: v[0] for k, v in bad.items()} == {"Dify": want, "豆包": want}
    assert "改名或停服" in bad["豆包"][1] and "TimeoutError" in bad["Dify"][1]
    assert row("Dify").version == "v1.2.3" and row("Dify").verified_at == NOW
    assert toolkits.check(get_engine(), Web(good), NOW + timedelta(days=21)) == {}
    assert (row("Dify").fails, row("Dify").error) == (0, None)


@pytest.mark.parametrize("resp,want", [(Resp(status=403), "HTTP 403"), (Resp(tag=None), "KeyError")])
def test_probe_repo_errors(resp, want):
    """GitHub 限流或沒有發佈版時記錯誤，不拋異常。"""
    v, e = toolkits.probe({"check": {"repo": "a/b"}}, Web(lambda u: resp))
    assert v is None and want in e


def test_exit_code(monkeypatch, capsys):
    """單次不過不告警，連續 2 次才退出碼 1。"""
    for n, want in ((1, 0), (2, 1)):
        monkeypatch.setattr(toolkits, "check", lambda e, n=n: {"豆包": (n, "x")})
        assert toolkits.main(["check"]) == want
    assert "不過：豆包" in capsys.readouterr().out
    assert toolkits.main(["nope"]) == 2
