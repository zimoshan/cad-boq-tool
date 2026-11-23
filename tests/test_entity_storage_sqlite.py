"""P0-3 回归：图纸实体在真实 SQLite 上的写入 / 读回 / 视口查询（不 mock）

背景（2026-11-23 代码审查 P0-3）：
- replace_entities 主路径写 min_x..max_y/geometry 列，但 schema 从未建这些列 → 必定失败；
- 失败后的回退分支 executemany 用法错误 → ProgrammingError；
- 342 个既有测试全部通过，却没有一个覆盖到这条路径。

本文件每个用例都使用 tmp_path 下的独立 SQLite 文件，不触碰 ~/.cad-boq-tool/projects.db。
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from app import db
from app.models import Entity

# ---------------------------------------------------------------------------
# fixtures / helpers
# ---------------------------------------------------------------------------


@pytest.fixture
def db_path(tmp_path, monkeypatch) -> Path:
    """把业务层 DB_PATH 指向临时文件（不初始化 schema，由用例决定）。"""
    path = tmp_path / "projects.db"
    db._close_thread_conn()  # 丢弃当前线程指向旧库的连接
    monkeypatch.setattr(db, "DB_PATH", path)
    yield path
    db._close_thread_conn()  # 先关连接，monkeypatch 随后还原 DB_PATH


@pytest.fixture
def fresh_db(db_path) -> Path:
    """R-1 默认场景：全新 SQLite 库 + init_db()。"""
    db.init_db()
    return db_path


def _make_sheet(path: Path) -> int:
    conn = sqlite3.connect(str(path))
    try:
        conn.execute("INSERT INTO project(name) VALUES('p0-3')")
        pid = conn.execute("SELECT max(id) FROM project").fetchone()[0]
        conn.execute("INSERT INTO sheet(project_id, filename) VALUES(?, 'a.dxf')", (pid,))
        sid = conn.execute("SELECT max(id) FROM sheet").fetchone()[0]
        conn.commit()
        return sid
    finally:
        conn.close()


def _entity(handle: str, bbox: tuple, layer: str = "E-CABLE") -> Entity:
    return Entity(
        handle=handle,
        dxf_type="LINE",
        layer=layer,
        block_name="",
        bbox=bbox,
        geom_json=json.dumps({"type": "line", "start": list(bbox[:2]), "end": list(bbox[2:])}),
        length=1.0,
        area=0.0,
        color=(255, 0, 0),
    )


def _entity_columns(path: Path) -> set[str]:
    conn = sqlite3.connect(str(path))
    try:
        return {r[1] for r in conn.execute("PRAGMA table_info(entity)")}
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 写入 / 读回
# ---------------------------------------------------------------------------


def test_fresh_db_has_bbox_split_columns(fresh_db):
    cols = _entity_columns(fresh_db)
    assert {"bbox", "min_x", "min_y", "max_x", "max_y"} <= cols


def test_replace_entities_roundtrip(fresh_db):
    sid = _make_sheet(fresh_db)
    db.replace_entities(sid, [_entity("A1", (0.0, 0.0, 10.0, 5.0)), _entity("B2", (100.0, 100.0, 110.0, 105.0))])

    got = {e.handle: e for e in db.get_entities(sid)}
    assert set(got) == {"A1", "B2"}
    assert got["A1"].bbox == (0.0, 0.0, 10.0, 5.0)
    assert got["A1"].color == (255, 0, 0)
    assert got["A1"].layer == "E-CABLE"

    # 单条 / 批量读取同样不能因 entity 表的多余列抛 TypeError
    one = db.get_entity(sid, got["A1"].id)
    assert one is not None and one.handle == "A1"
    many = db.get_entities_by_ids(sid, [got["A1"].id, got["B2"].id])
    assert {e.handle for e in many} == {"A1", "B2"}

    # 拆分列与 bbox JSON 一致
    conn = sqlite3.connect(str(fresh_db))
    try:
        row = conn.execute("SELECT bbox, min_x, min_y, max_x, max_y FROM entity WHERE handle='A1'").fetchone()
    finally:
        conn.close()
    assert json.loads(row[0]) == [0.0, 0.0, 10.0, 5.0]
    assert row[1:] == (0.0, 0.0, 10.0, 5.0)


def test_replace_entities_replaces_previous_batch(fresh_db):
    sid = _make_sheet(fresh_db)
    db.replace_entities(sid, [_entity("A1", (0, 0, 1, 1)), _entity("A2", (0, 0, 2, 2))])
    db.replace_entities(sid, [_entity("C3", (5, 5, 6, 6))])
    assert [e.handle for e in db.get_entities(sid)] == ["C3"]


def test_replace_entities_empty_list_clears_sheet(fresh_db):
    sid = _make_sheet(fresh_db)
    db.replace_entities(sid, [_entity("A1", (0, 0, 1, 1))])
    db.replace_entities(sid, [])
    assert db.get_entities(sid) == []


# ---------------------------------------------------------------------------
# 旧库迁移：11 列 entity 表 → 补列 + 回填
# ---------------------------------------------------------------------------

_LEGACY_DDL = """
CREATE TABLE project (
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
    created_at TEXT DEFAULT '', boq_path TEXT DEFAULT ''
);
CREATE TABLE sheet (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES project(id) ON DELETE CASCADE,
    filename TEXT NOT NULL, src_path TEXT DEFAULT '', dxf_path TEXT DEFAULT '',
    status TEXT DEFAULT 'ready', scale REAL DEFAULT 1.0, entity_count INTEGER DEFAULT 0,
    layer_count INTEGER DEFAULT 0, blocks_json TEXT DEFAULT '', is_base INTEGER DEFAULT 0
);
CREATE TABLE entity (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sheet_id INTEGER NOT NULL REFERENCES sheet(id) ON DELETE CASCADE,
    handle TEXT NOT NULL, dxf_type TEXT DEFAULT '', layer TEXT DEFAULT '',
    block_name TEXT DEFAULT '', bbox TEXT DEFAULT '', geom_json TEXT DEFAULT '',
    length REAL DEFAULT 0, area REAL DEFAULT 0, color TEXT DEFAULT ''
);
INSERT INTO project(name) VALUES('legacy');
INSERT INTO sheet(project_id, filename) VALUES(1, 'old.dxf');
INSERT INTO entity(sheet_id, handle, dxf_type, layer, bbox, geom_json, color)
    VALUES(1, 'OLD1', 'LINE', 'E', '[1.5, 2.5, 3.5, 4.5]', '{}', '[1, 2, 3]');
INSERT INTO entity(sheet_id, handle, dxf_type, layer, bbox, geom_json, color)
    VALUES(1, 'OLD2', 'LINE', 'E', '', '{}', '');
"""


def test_migrate_legacy_entity_table(db_path):
    conn = sqlite3.connect(str(db_path))
    conn.executescript(_LEGACY_DDL)
    conn.close()
    assert "min_x" not in _entity_columns(db_path)

    db.init_db()  # 走 _migrate
    db.init_db()  # 幂等：第二次不应报错

    assert {"min_x", "min_y", "max_x", "max_y"} <= _entity_columns(db_path)
    conn = sqlite3.connect(str(db_path))
    try:
        sql = "SELECT handle, min_x, min_y, max_x, max_y FROM entity"
        rows = {h: (a, b, c, d) for h, a, b, c, d in conn.execute(sql)}
    finally:
        conn.close()
    assert rows["OLD1"] == (1.5, 2.5, 3.5, 4.5)  # 从 bbox JSON 回填
    assert rows["OLD2"] == (None, None, None, None)  # 空 bbox 不回填、不报错

    got = {e.handle: e for e in db.get_entities(1)}
    assert got["OLD1"].bbox == (1.5, 2.5, 3.5, 4.5)
    assert got["OLD2"].bbox == (0, 0, 0, 0)

    # 迁移后的旧库可以正常重灌
    db.replace_entities(1, [_entity("NEW1", (0, 0, 1, 1))])
    assert [e.handle for e in db.get_entities(1)] == ["NEW1"]


# ---------------------------------------------------------------------------
# 端到端：业务层写入 → webapi 视口查询读回（R-1 单库）
# ---------------------------------------------------------------------------


async def test_query_viewport_reads_entities_written_by_business_layer(fresh_db):
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

    from webapi.services.cad import query_viewport

    sid = _make_sheet(fresh_db)
    db.replace_entities(sid, [_entity("IN", (0.0, 0.0, 10.0, 5.0)), _entity("OUT", (100.0, 100.0, 110.0, 105.0))])

    engine = create_async_engine(f"sqlite+aiosqlite:///{fresh_db.as_posix()}")
    try:
        async with AsyncSession(engine) as session:
            rows = await query_viewport(session, sid, (-1.0, -1.0, 20.0, 20.0), limit=100, include_geom=True)
            overview = await query_viewport(session, sid, (-1.0, -1.0, 200.0, 200.0), limit=100, include_geom=False)
    finally:
        await engine.dispose()

    assert [r["handle"] for r in rows] == ["IN"]
    assert rows[0]["bbox"] == [0.0, 0.0, 10.0, 5.0]
    assert rows[0]["geom"]["type"] == "line"
    assert {r["handle"] for r in overview} == {"IN", "OUT"}
    assert all(r["geom"] == {} for r in overview)  # LOD0 不回几何
