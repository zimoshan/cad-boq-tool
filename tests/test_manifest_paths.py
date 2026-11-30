"""manifest 读写路径一致性（2026-11-24）

问题：load_manifest 从 `registry.parent/manifest.json` 读，而 update_manifest_field 经
_resolve_manifest_path 写入时没有这个候选，最后落到 `cwd/datasets/<id>/manifest.json`。
后果：在仓库根目录跑测试，tests/test_webapi_routers.py::test_dataset_manifest_update_field
每次都改写仓库里被跟踪的 datasets/lbh/manifest.json（generated_at 变化）。
"""

import json

import pytest


@pytest.fixture
def isolated_manifest(tmp_path, monkeypatch):
    ds = tmp_path / "datasets" / "lbh"
    ds.mkdir(parents=True)
    manifest = ds / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "dataset_id": "LBH-TEST",
                "project": "LBH",
                "schema_version": "cad-1.0",
                "parser_version": "v2",
                "source_revision": "R4",
                "generated_at": "2000-01-01T00:00:00",
            }
        ),
        encoding="utf-8",
    )
    # cwd 指向一个空目录：如果写入路径错误地落到 cwd/datasets/...，这里能看出来
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    monkeypatch.setenv("TEST_DATA_REGISTRY_PATH", str(manifest))
    from webapi.config import get_settings

    get_settings.cache_clear()
    yield manifest, elsewhere
    get_settings.cache_clear()


def test_update_writes_same_file_it_reads(isolated_manifest):
    manifest, elsewhere = isolated_manifest
    from webapi.services.dataset import load_manifest, update_manifest_field

    assert load_manifest("lbh")["dataset_id"] == "LBH-TEST"
    update_manifest_field("lbh", "schema_version", "cad-2.0")

    on_disk = json.loads(manifest.read_text(encoding="utf-8"))
    assert on_disk["schema_version"] == "cad-2.0"
    assert on_disk["generated_at"] != "2000-01-01T00:00:00"
    assert load_manifest("lbh")["schema_version"] == "cad-2.0"
    # 没有在别处新建 manifest
    assert not list(elsewhere.rglob("manifest.json"))
    assert not (manifest.parent / "lbh" / "manifest.json").exists()
