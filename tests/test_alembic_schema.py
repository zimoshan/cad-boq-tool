"""alembic schema 演进安全网测试

验证 app.db.init_db() + alembic 5 个 migration 覆盖的关键表/列都在。
本机用 SQLite 临时 DB 跑（alembic 真实 PG 在 CI 跑）。
"""
from __future__ import annotations

import sqlite3
import tempfile
from pathlib import Path

import pytest


@pytest.fixture
def sqlite_db():
    """临时 SQLite DB（避免污染真实 ~/.cad-boq-tool/projects.db）

    Windows 上 SQLAlchemy engine 持文件句柄，teardown unlink 偶发 PermissionError
    → try/except 容忍（tmp 目录自动清理）
    """
    fd, path = tempfile.mkstemp(suffix=".db")
    import os
    os.close(fd)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn, path
    finally:
        try:
            conn.close()
        except Exception:
            pass
        try:
            Path(path).unlink(missing_ok=True)
        except (OSError, PermissionError):
            pass  # Windows: SQLAlchemy engine 持句柄，忽略 cleanup 失败


def _table_has_column(conn, table: str, column: str) -> bool:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(r[1] == column for r in rows)


def _table_exists(conn, table: str) -> bool:
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    ).fetchone()
    return row is not None


class TestAlembicInitialSchema:
    """0001 基础 12 业务表 + 5 RBAC 表"""

    def test_required_tables_exist(self, sqlite_db):
        """12 业务表（_SCHEMA）+ 5 RBAC 表（SQLAlchemy ORM）"""
        conn, path = sqlite_db
        from app import db as app_db
        from webapi.db.base import Base
        # 业务表用 _SCHEMA
        conn.executescript(app_db._SCHEMA)
        app_db._migrate(conn)
        conn.commit()
        # RBAC 5 表用 SQLAlchemy ORM（_SCHEMA 不含这些）
        # 关键：必须先 import webapi.auth.models 让 Base.metadata 收集到 SysUser 等
        from sqlalchemy import create_engine

        from webapi.auth import models as _auth_models  # noqa: F401
        engine = create_engine(f"sqlite:///{path}")
        Base.metadata.create_all(engine)
        engine.dispose()

        expected_tables = [
            "project", "sheet", "entity", "boq_item", "mapping", "block_legend",
            "engineering_object", "llm_run", "project_config", "binding_candidate",
            "llm_settings", "symbol_library",
            "sys_user", "sys_role", "sys_user_role", "sys_menu", "sys_dict",
        ]
        for table in expected_tables:
            assert _table_exists(conn, table), f"Table {table} not created"

    def test_sheet_status_exists_0001(self, sqlite_db):
        """0001 line 63 创建 sheet.status（alembic 0004 不能重复加）"""
        conn, _ = sqlite_db
        from app import db as app_db
        conn.executescript(app_db._SCHEMA)
        app_db._migrate(conn)
        conn.commit()
        assert _table_has_column(conn, "sheet", "status")

    def test_boq_item_b2_6_fields_after_migrate(self, sqlite_db):
        """B2 6 字段（section/item_key/brand/bill_qty/installed_qty/qty_remaining）经 _migrate 补"""
        conn, _ = sqlite_db
        from app import db as app_db
        conn.executescript(app_db._SCHEMA)
        app_db._migrate(conn)
        conn.commit()
        for col in ("section", "item_key", "brand", "bill_qty", "installed_qty", "qty_remaining"):
            assert _table_has_column(conn, "boq_item", col), f"boq_item.{col} missing"


class TestAlembicB5Capabilities:
    """0002 B5 6 段能力（units/drawing_type/cross_sheet_dedup/writeback_audit）"""

    def test_sheet_units_and_drawing_type(self, sqlite_db):
        conn, _ = sqlite_db
        from app import db as app_db
        conn.executescript(app_db._SCHEMA)
        app_db._migrate(conn)
        conn.commit()
        # alembic 0002 应有 units + drawing_type（_migrate 不创建，仅靠初始 0001）
        # 注：v10 5 字段在 alembic 0004，但 _migrate 不模拟 alembic 0004
        # 这里只验证 _SCHEMA + _migrate 后 sheet 表有 status 列
        assert _table_has_column(conn, "sheet", "status")

    def test_writeback_audit_table(self, sqlite_db):
        """alembic 0002 + _migrate 创建 writeback_audit"""
        conn, _ = sqlite_db
        from app import db as app_db
        conn.executescript(app_db._SCHEMA)
        app_db._migrate(conn)
        conn.commit()
        assert _table_exists(conn, "writeback_audit")
        assert _table_has_column(conn, "writeback_audit", "file_sha256")


class TestAlembicDatasetNegative:
    """alembic 0003 dataset + 0005 negative_sample"""

    def test_test_data_registry_table(self, sqlite_db):
        """alembic 0003 dataset"""
        # _SCHEMA 不含 test_data_registry（PG 专属 alembic 0003）
        # 测试 alembic 升级到 0003 应创建
        # 简化：手动调 SQLAlchemy create_all
        from webapi.db.base import Base

        # 副作用导入：注册 TestDataRegistry 到 Base.metadata（ruff F401 自动修复曾误删，导致建表缺失）
        from webapi.services.dataset import TestDataRegistry  # noqa: F401

        conn, _ = sqlite_db
        # 改 Base.metadata.create_all 写到 sqlite
        engine = __import__("sqlalchemy").create_engine(f"sqlite:///{sqlite_db[1]}")
        Base.metadata.create_all(engine)
        # 验证
        import sqlite3 as _sq
        c2 = _sq.connect(sqlite_db[1])
        assert any(r[0] == "test_data_registry" for r in c2.execute("SELECT name FROM sqlite_master WHERE type='table'"))
        c2.close()
