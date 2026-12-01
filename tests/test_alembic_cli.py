"""alembic upgrade/downgrade 集成测试（R-8 重写，2026-12-01）

迁移链是 PostGIS 方言（CREATE EXTENSION / gist）→ 只在 PG（postgis）job 收集运行
（tests/conftest.py 按 _USING_PG 控制）。原实现向 subprocess 传 ALEMBIC_SQLALCHEMY_URL
但 alembic/env.py 从不读取，实际连的是 job 已迁移过的真库（upgrade 空操作），
断言却检查从未写入的临时 SQLite 文件 → 假红。

现方案：在 DATABASE_URL_SYNC 指向的 PG 服务器上建一次性临时库 →
env.py 经 ALEMBIC_SQLALCHEMY_URL 显式指向它 → upgrade head 验证建表 →
downgrade base 验证回滚 → 删除临时库。三条 case 全部硬性断言，不再 skip 兜底。
"""

import os
import subprocess
import uuid

import pytest


def _run_alembic(db_url: str, *args: str) -> subprocess.CompletedProcess:
    """在指定数据库 URL 上跑 alembic 命令（env.py R-8 起优先读 ALEMBIC_SQLALCHEMY_URL）"""
    alembic = ".venv/Scripts/alembic.exe" if os.name == "nt" else "alembic"
    return subprocess.run(
        [alembic, *args],
        cwd=os.getcwd(),
        env={**os.environ, "ALEMBIC_SQLALCHEMY_URL": db_url},
        capture_output=True,
        text=True,
    )


def _sync_url_with_database(new_db: str) -> str:
    """从 DATABASE_URL_SYNC 派生指向 new_db 的连接串（同主机/凭据）。"""
    from sqlalchemy.engine import make_url

    base = make_url(os.environ["DATABASE_URL_SYNC"])
    return base.set(database=new_db).render_as_string(hide_password=False)


@pytest.fixture(scope="module")
def tmp_pg_db():
    """在 job 的 PG 服务器上创建一次性数据库，测试后删除。"""
    if not os.environ.get("DATABASE_URL_SYNC", "").startswith("postgresql"):
        pytest.skip("需要 PG 环境（postgis job）")
    from sqlalchemy import create_engine, text

    db_name = f"alembic_cli_test_{uuid.uuid4().hex[:8]}"
    url = _sync_url_with_database(db_name)
    maintenance_url = os.environ["DATABASE_URL_SYNC"]

    eng = create_engine(maintenance_url, isolation_level="AUTOCOMMIT")
    with eng.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{db_name}"'))
    eng.dispose()

    yield url

    eng = create_engine(maintenance_url, isolation_level="AUTOCOMMIT")
    with eng.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)'))
    eng.dispose()


def test_alembic_upgrade_head(tmp_pg_db):
    """upgrade head：5 个 migration 在一次性空库上全部成功，关键表落库"""
    result = _run_alembic(tmp_pg_db, "upgrade", "head")
    assert result.returncode == 0, f"upgrade head 失败：{result.stdout[-800:]}\n{result.stderr[-800:]}"

    from sqlalchemy import create_engine, inspect

    eng = create_engine(tmp_pg_db)
    try:
        names = set(inspect(eng).get_table_names())
    finally:
        eng.dispose()
    for table in ("alembic_version", "entity", "boq_item", "sys_user", "negative_sample"):
        assert table in names, f"upgrade head 后缺表 {table}，实际：{sorted(names)}"


def test_alembic_downgrade_base(tmp_pg_db):
    """upgrade head → downgrade base：业务表全部撤销"""
    up = _run_alembic(tmp_pg_db, "upgrade", "head")
    assert up.returncode == 0, f"upgrade head 失败：{up.stderr[-800:]}"
    down = _run_alembic(tmp_pg_db, "downgrade", "base")
    assert down.returncode == 0, f"downgrade base 失败：{down.stderr[-800:]}"

    from sqlalchemy import create_engine, inspect

    eng = create_engine(tmp_pg_db)
    try:
        names = set(inspect(eng).get_table_names())
    finally:
        eng.dispose()
    assert "entity" not in names and "boq_item" not in names, f"downgrade base 后仍残留表：{sorted(names)}"


def test_alembic_current_equals_head(tmp_pg_db):
    """upgrade head 后 current == head"""
    result = _run_alembic(tmp_pg_db, "upgrade", "head")
    assert result.returncode == 0, f"upgrade head 失败：{result.stderr[-800:]}"
    current = _run_alembic(tmp_pg_db, "current")
    assert current.returncode == 0, f"alembic current 失败：{current.stderr[-800:]}"
    head = _run_alembic(tmp_pg_db, "heads")
    assert head.returncode == 0, f"alembic heads 失败：{head.stderr[-800:]}"
    assert current.stdout.strip() == head.stdout.strip()
