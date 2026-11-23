"""pytest 全局 fixture + 环境变量注入 + autouse 状态隔离

P0-1（2026-11-23）：
- 业务库隔离：CAD_BOQ_DATA_DIR 强制指向临时目录。app.config 在 import 时据此确定 DB_PATH，
  原实现先 import app.db 再设 env，init_db() 写的是真实的 ~/.cad-boq-tool/projects.db。
- 数据源对齐 R-1：不再 setdefault 一个并不存在的 PG。未显式设置 DATABASE_URL 时，
  webapi（aiosqlite）与业务层共用同一个临时 SQLite 文件，与生产默认配置一致。
  PG 回归由 CI 的 backend-tests-pg job 显式设置 DATABASE_URL。
- 需要复用固定目录排查问题时，可设置 CAD_BOQ_TEST_DATA_DIR。

autouse fixture 隔离 test 间状态：
- webapi.config.get_settings lru_cache 清（避免 env 污染）
- webapi.jobs.manager.job_manager 单例重置（避免 lifespan 残留）
- Casbin enforcer 重置（避免策略缓存污染）
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

# ---------------------------------------------------------------------------
# 环境变量：必须在任何 app / webapi 模块导入之前设置
# ---------------------------------------------------------------------------
_TEST_DATA_DIR = Path(os.environ.get("CAD_BOQ_TEST_DATA_DIR") or tempfile.mkdtemp(prefix="cadboq-test-"))
_TEST_DATA_DIR.mkdir(parents=True, exist_ok=True)
_TEST_CACHE_DIR = _TEST_DATA_DIR / "cache"

os.environ["CAD_BOQ_DATA_DIR"] = str(_TEST_DATA_DIR)  # 强制：绝不写真实业务库
os.environ.setdefault("AUTH_MODE", "no_login")
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-pytest")
os.environ.setdefault("LOG_DIR", str(_TEST_DATA_DIR / "logs"))
os.environ.setdefault("DRAWING_CACHE_DIR", str(_TEST_CACHE_DIR))
os.environ.setdefault("EMBEDDING_CACHE_DIR", str(_TEST_CACHE_DIR))
os.environ.setdefault("BLOCK_GEOMETRY_DIR", str(_TEST_CACHE_DIR / "block_geometry"))
# Phase 1.2 dataset 通路默认 /var/lib/cad-boq（Linux），CI runner 无写权限 → 指到临时目录
os.environ.setdefault("TEST_DATA_REGISTRY_PATH", str(_TEST_CACHE_DIR / "test_data_registry.json"))
# DATABASE_URL / DATABASE_URL_SYNC 故意不设：走 R-1 默认（与 app 同一 SQLite）

_USING_PG = os.environ.get("DATABASE_URL", "").startswith("postgresql")

# module-level：初始化 app.db schema（collection 阶段，所有 test 模块 import 前），
# 避免 "no such table: llm_settings" 等表缺失错误
from app import db as _app_db_init  # noqa: E402

_app_db_init.init_db()

# Phase 0 桌面端废弃（#15）后，部分旧测试引用已删的 app.ui 路径：
# - test_canvas_lod.py: from app.ui import canvas
# ezdwg 0.5.0 在 Windows 上对部分 DWG 文件解码失败（库限制，非代码问题）：
# - test_dwg_first.py: test_reparse_prefers_direct_dwg_read / test_reparse_reports_conversion_failure
collect_ignore = [
    "test_canvas_lod.py",  # 引用 app.ui.canvas（Phase 0 已删）
    "test_dwg_first.py",  # ezdwg 0.5.0 Windows 解码限制（库问题）→ R-4 升级 ezdwg 后恢复
]
if not _USING_PG:
    # alembic 迁移是 PostGIS 方言，只在 PG job 中运行（原实现无条件忽略，CI 实际从未跑过）
    collect_ignore.append("test_alembic_cli.py")


@pytest.fixture
def client():
    """FastAPI TestClient（跨测试文件共享）"""
    from fastapi.testclient import TestClient

    from webapi.main import app

    return TestClient(app)


@pytest.fixture(autouse=True)
def _reset_singletons():
    """每个 test 前重置 webapi 单例缓存，避免 test 间状态污染

    - webapi.config.get_settings lru_cache 清（env 注入用 setdefault 一次性生效）
    - webapi.jobs.manager.job_manager 单例重置（清 jobs 数据）
    - webapi.auth.casbin_rbac.rbac._enforcer 清（策略缓存）
    """
    yield
    # 清理（在 test 后）
    try:
        from webapi.config import get_settings

        get_settings.cache_clear()
    except Exception:
        pass
    try:
        from webapi.jobs.manager import job_manager

        # 清空 jobs（不重启 worker，避免干扰后续 test）
        job_manager._jobs.clear()
    except Exception:
        pass
    try:
        from webapi.auth.casbin_rbac import rbac

        rbac._enforcer = None
    except Exception:
        pass
