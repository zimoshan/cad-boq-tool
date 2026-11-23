"""P0-4 回归：SQLite 连接打开时绝不删除 -wal/-shm、绝不降级日志模式（2026-11-23 代码审查）

原 app/db.py::_open_db 在 `PRAGMA journal_mode=WAL` 抛 OperationalError（典型原因：另一连接持锁）时，
会删除 projects.db-wal / -shm 并把库降级为 DELETE 模式。-wal 中可能有已提交、尚未 checkpoint 的事务，
R-1 之后 webapi 与业务层同时打开同一个库，这条路径会直接丢数据。
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app import db

_REAL_CONNECT = sqlite3.connect


class _WalPragmaFailsConn(sqlite3.Connection):
    """模拟「设置 WAL 时 database is locked」，并记录执行过的 SQL。"""

    executed: list[str] = []

    def execute(self, sql, *args):
        norm = "".join(str(sql).split()).lower()
        type(self).executed.append(norm)
        if norm.startswith("pragmajournal_mode=wal"):
            raise sqlite3.OperationalError("database is locked")
        return super().execute(sql, *args)


@pytest.fixture
def db_path(tmp_path, monkeypatch) -> Path:
    path = tmp_path / "projects.db"
    db._close_thread_conn()
    monkeypatch.setattr(db, "DB_PATH", path)
    yield path
    db._close_thread_conn()


@pytest.fixture
def removed(monkeypatch) -> list[str]:
    """拦截 app.db 内的 os.remove：记录调用、不真正删除。"""
    calls: list[str] = []
    monkeypatch.setattr(db.os, "remove", lambda p, *a, **k: calls.append(str(p)))
    return calls


def _wal_with_uncheckpointed_rows(path: Path, n: int = 50) -> sqlite3.Connection:
    """建一个 WAL 库并写入 n 行、关闭自动 checkpoint：提交的数据此时只在 -wal 里。保持连接打开。"""
    holder = _REAL_CONNECT(str(path))
    assert holder.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
    holder.execute("PRAGMA wal_autocheckpoint=0")
    holder.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
    holder.executemany("INSERT INTO t(v) VALUES (?)", [(f"row{i}",) for i in range(n)])
    holder.commit()
    assert Path(str(path) + "-wal").stat().st_size > 0
    return holder


def test_open_db_enables_wal_on_fresh_db(db_path, removed):
    conn = db._open_db()
    try:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        conn.close()
    assert removed == []


def test_open_db_keeps_wal_files_and_mode_when_wal_pragma_fails(db_path, removed, monkeypatch):
    holder = _wal_with_uncheckpointed_rows(db_path)
    try:
        _WalPragmaFailsConn.executed = []
        monkeypatch.setattr(db.sqlite3, "connect", lambda *a, **k: _REAL_CONNECT(*a, factory=_WalPragmaFailsConn, **k))

        conn = db._open_db()  # 不应抛错
        try:
            # 1) 没有删除任何辅助文件
            assert removed == [], f"_open_db 试图删除: {removed}"
            assert Path(str(db_path) + "-wal").exists()
            # 2) 没有降级日志模式
            assert not any(s.startswith("pragmajournal_mode=delete") for s in _WalPragmaFailsConn.executed)
            # 3) -wal 中已提交的数据仍然可读
            assert conn.execute("SELECT count(*) FROM t").fetchone()[0] == 50
            assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        finally:
            conn.close()

        monkeypatch.setattr(db.sqlite3, "connect", _REAL_CONNECT)
        assert holder.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert holder.execute("SELECT count(*) FROM t").fetchone()[0] == 50
    finally:
        holder.close()


def test_get_conn_does_not_downgrade_journal_mode(db_path, removed):
    db.init_db()
    with db.get_conn() as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    other = _REAL_CONNECT(str(db_path))
    try:
        assert other.execute("PRAGMA journal_mode").fetchone()[0] == "wal"  # 持久属性
    finally:
        other.close()
    assert removed == []
