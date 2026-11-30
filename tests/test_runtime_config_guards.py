"""P0-1 / P0-2 / R-6 回归：测试环境隔离与运行时配置护栏（2026-11-23 代码审查）

- P0-2：Dockerfile 只按 requirements.txt 安装，而 R-1 默认驱动 aiosqlite 只写进了 pyproject
  → 容器启动即失败。这里断言 pyproject 的运行时依赖在 requirements.txt 中全部出现。
- R-6：requirements.txt 与 uv.lock 曾长期漂移（starlette 0.38.6，CVE-2024-47874）。
  requirements.txt 现在是 `uv export` 的生成产物，这里按包名逐一对账版本；
  CI 另有「重新 export + git diff」步骤兜底整个文件（含 marker / 传递依赖）。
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


def _lock_versions() -> dict[str, set[str]]:
    """uv.lock → {归一包名: {版本, ...}}。同名可多条（分属不同 resolution-marker，如 numpy）。"""
    text = (ROOT / "uv.lock").read_text(encoding="utf-8")
    versions: dict[str, set[str]] = {}
    for block in re.findall(r"\[\[package\]\]\n(.*?)(?=\[\[package\]\]|\Z)", text, re.S):
        name = re.search(r'^name = "([^"]+)"', block, re.M)
        ver = re.search(r"^version = \"([^\"]+)\"", block, re.M)
        if name and ver:
            versions.setdefault(_norm(name.group(1)), set()).add(ver.group(1))
    return versions


def _pinned_versions(path: Path) -> dict[str, set[str]]:
    """requirements.txt → {归一包名: {版本, ...}}（`pkg[extra]==1.2 ; marker` → pkg / 1.2）。"""
    versions: dict[str, set[str]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith(("#", "-")):
            continue
        m = re.match(r"^([A-Za-z0-9._-]+)(?:\[[^\]]*\])?==([^;\s]+)", line)
        if m:
            versions.setdefault(_norm(m.group(1)), set()).add(m.group(2))
    return versions


def test_requirements_txt_matches_uv_lock():
    """R-6 验收①：requirements.txt（uv export 产物）与 uv.lock 逐包版本一致，漂移即红。

    只比对两文件都出现的包；export 多出的是传递依赖（由 lock 决定，CI 的
    「重新 export + git diff」步骤整文件兜底，不在此逐包断言）。
    """
    lock = _lock_versions()
    reqs = _pinned_versions(ROOT / "requirements.txt")
    assert reqs, "requirements.txt 未解析出任何钉死版本"

    mismatched = {
        name: {"uv.lock": lock[name], "requirements.txt": reqs[name]}
        for name in reqs
        if name in lock and reqs[name] != lock[name]
    }
    assert not mismatched, f"requirements.txt 与 uv.lock 版本漂移（R-6）: {mismatched}"


def test_requirements_txt_starlette_above_cve():
    """R-6 安全红线：starlette 受 CVE-2024-47874 影响的版本 <0.40.0，Docker/CI 装出的必须 ≥0.40.0。

    starlette 不在 pyproject（fastapi 传递依赖），这里直接对生成产物断言，不依赖传递关系。
    """
    candidates = _pinned_versions(ROOT / "requirements.txt").get("starlette", set())
    assert candidates, "requirements.txt 未钉死 starlette"

    def _key(v: str) -> tuple[int, ...]:
        return tuple(int(x) for x in re.findall(r"\d+", v))

    low = sorted(v for v in candidates if _key(v) < (0, 40, 0))
    assert not low, f"starlette {low} < 0.40.0，受 CVE-2024-47874（multipart 无大小限制 DoS）影响"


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
