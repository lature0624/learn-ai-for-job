# 用途：配置讀取單元測試（不觸碰真實密鑰）。日期：2026-11-30（M0-3）。
from pathlib import Path

from pathpilot.config import Settings, load_secrets, normalize_db_url, parse_env_file


def test_parse_env_file(tmp_path: Path) -> None:
    f = tmp_path / "a.env"
    f.write_text('# c\n\nexport A=1\nB="two"\nC=x=y\nbad line\n', encoding="utf-8")
    assert parse_env_file(f) == {"A": "1", "B": "two", "C": "x=y"}


def test_parse_missing_file(tmp_path: Path) -> None:
    assert parse_env_file(tmp_path / "none.env") == {}


def test_load_secrets_merges_sorted(tmp_path: Path) -> None:
    (tmp_path / "a.env").write_text("K=1\nX=a\n")
    (tmp_path / "b.env").write_text("K=2\n")
    (tmp_path / "c.txt").write_text("K=3\n")
    assert load_secrets(tmp_path) == {"K": "2", "X": "a"}


def test_normalize_db_url() -> None:
    assert normalize_db_url("postgresql://u:p@h/d") == "postgresql+psycopg://u:p@h/d"
    assert normalize_db_url("postgres://u@h/d") == "postgresql+psycopg://u@h/d"
    assert normalize_db_url("sqlite://") == "sqlite://"


def test_secret_not_in_repr() -> None:
    s = Settings(DATABASE_URL="postgresql://u:topsecret@h/d", DEEPSEEK_API_KEY="sk-xyz")
    assert "topsecret" not in repr(s) and "sk-xyz" not in repr(s)
    assert s.db_url == "postgresql+psycopg://u:topsecret@h/d"
