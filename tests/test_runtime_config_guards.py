"""P0-1 / P0-2 回归：测试环境隔离与运行时配置护栏（2026-11-23 代码审查）

- P0-2：Dockerfile 只按 requirements.txt 安装，而 R-1 默认驱动 aiosqlite 只写进了 pyproject
  → 容器启动即失败。这里断言 pyproject 的运行时依赖在 requirements.txt 中全部出现。
- P0-1：测试曾写真实业务库、并连接一个不存在的 PG。这里断言测试库已隔离，
  且未显式指定 DATABASE_URL 时 webapi 与业务层指向同一个 SQLite 文件（R-1 验收①）。
"""

from __future__ import annotations

import os
import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _norm(spec: str) -> str:
    """'SQLAlchemy[asyncio]==2.0.32' → 'sqlalchemy'（PEP 503 名称归一）"""
    name = re.split(r"[\[<>=!~;\s]", spec.strip(), maxsplit=1)[0]
    return re.sub(r"[-_.]+", "-", name).lower()


def _requirements() -> set[str]:
    lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    return {_norm(line) for line in lines if line.strip() and not line.lstrip().startswith(("#", "-"))}


def test_requirements_txt_covers_pyproject_dependencies():
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    declared = {_norm(d) for d in data["project"]["dependencies"]}
    missing = sorted(declared - _requirements())
    assert not missing, f"requirements.txt 缺少 pyproject 运行时依赖（Dockerfile 只装 requirements.txt）: {missing}"


def test_default_async_driver_is_installed_by_requirements():
    from webapi.config import _default_sqlite_url

    assert _default_sqlite_url(async_driver=True).startswith("sqlite+aiosqlite:")
    assert "aiosqlite" in _requirements()


def test_tests_never_touch_real_business_db():
    from app.config import DB_PATH

    real_dir = (Path.home() / ".cad-boq-tool").resolve()
    db_path = Path(DB_PATH).resolve()
    assert real_dir not in db_path.parents, f"测试正在使用真实业务库: {db_path}"
    assert db_path.parent == Path(os.environ["CAD_BOQ_DATA_DIR"]).resolve()


@pytest.mark.skipif(bool(os.environ.get("DATABASE_URL")), reason="显式指定了 DATABASE_URL（如 PG CI job）")
def test_webapi_engine_shares_business_sqlite_file():
    """R-1 验收①：未设 DATABASE_URL 时，webapi 与 app/db.py 指向同一个 SQLite 文件"""
    from app.config import DB_PATH
    from webapi.db import engine

    assert engine.url.drivername == "sqlite+aiosqlite"
    assert Path(engine.url.database).resolve() == Path(DB_PATH).resolve()
