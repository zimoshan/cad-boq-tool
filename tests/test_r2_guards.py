"""R-2 补测（2026-12-01，BACKLOG 验收②③）

② 长任务运行期间 /api/health 响应 <200ms（同步重函数经 run_sync 走工作线程，
   事件循环保持可调度）
③ 重启后 GET /api/jobs/{id} 可查已完成 job（JobManager 终态落 job_record +
   路由内存 miss 回落历史表）
"""

from __future__ import annotations

import asyncio
import threading
import time


class TestEventLoopNotBlocked:
    """验收②：run_sync 型长任务不阻塞事件循环"""

    async def test_health_endpoint_fast_during_long_sync_job(self):
        """worker 正在跑 1.5s 同步任务时，GET /health <200ms"""
        import httpx

        from webapi.jobs.manager import JobManager
        from webapi.jobs.models import JobStatus
        from webapi.main import app
        from webapi.services.base import run_sync

        started = threading.Event()

        async def _slow_task(job, progress_cb):
            def _blocking():  # 模拟 matcher/takeoff 的同步重函数
                started.set()
                time.sleep(1.5)
                return "done"

            return await run_sync(_blocking)

        jm = JobManager(max_workers=1)  # 独立实例：不碰单例，避免跨事件循环队列污染
        await jm.start()
        try:
            job = await jm.submit("r2-slow", _slow_task)
            assert await asyncio.get_running_loop().run_in_executor(None, started.wait, 5.0)

            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
                latencies = []
                for _ in range(5):  # 任务执行窗口（1.5s）内打 5 次 health
                    t0 = time.perf_counter()
                    r = await ac.get("/health")
                    latencies.append(time.perf_counter() - t0)
                    assert r.status_code == 200
                    await asyncio.sleep(0.2)
            assert max(latencies) < 0.2, f"/health 最大延迟 {max(latencies) * 1000:.0f}ms"

            for _ in range(100):  # 单独等待任务完成（不计延迟）
                await asyncio.sleep(0.05)
                if job.status in (JobStatus.COMPLETED, JobStatus.FAILED):
                    break
            assert job.status == JobStatus.COMPLETED
        finally:
            await jm.stop()

    async def test_run_sync_vs_direct_call_heartbeat(self):
        """心跳法双向验证：run_sync 版心跳不断（<200ms 间隔），直调版心跳停跳
        （>400ms）——同时证明测试方法本身能检出阻塞"""

        async def _max_gap(runner) -> float:
            """runner 占住 0.5s 期间，返回本协程 await 的最大间隔"""

            def _heavy_sync():  # 同步函数（写成 async def 会让直调分支空转）
                time.sleep(0.5)

            prev = time.perf_counter()
            max_gap = 0.0
            task = asyncio.create_task(runner(_heavy_sync))
            while not task.done():
                await asyncio.sleep(0.05)
                now = time.perf_counter()
                max_gap = max(max_gap, now - prev)
                prev = now
            await task
            return max_gap

        from webapi.services.base import run_sync

        async def _via_run_sync(heavy):
            return await run_sync(heavy)

        async def _direct(heavy):  # R-2 修复前的模式
            heavy()
            return "done"

        gap_fixed = await _max_gap(_via_run_sync)
        gap_old = await _max_gap(_direct)
        assert gap_fixed < 0.2, f"run_sync 版心跳间隔 {gap_fixed * 1000:.0f}ms，应不受阻塞"
        assert gap_old > 0.4, f"直调版心跳应停跳（实测 {gap_old * 1000:.0f}ms），否则测试失效"


class TestJobRecordPersistence:
    """验收③：终态落 job_record，内存 miss 后可回落查询"""

    async def test_manager_persists_terminal_state(self):
        from app.db import get_job_record
        from webapi.jobs.manager import JobManager
        from webapi.jobs.models import JobStatus

        jm = JobManager(max_workers=1)
        await jm.start()
        try:

            async def _task(job, progress_cb):
                return {"answer": 42}

            job = await jm.submit("persist-me", _task)
            # 必须 await 等待：同步轮询会阻塞事件循环，worker 无法推进
            rec = None
            for _ in range(100):
                await asyncio.sleep(0.05)
                rec = get_job_record(job.id)  # 同步 sqlite 读，毫秒级
                if rec is not None:
                    break
            assert job.status == JobStatus.COMPLETED
            assert rec is not None, "COMPLETED 后 job_record 应出现该 job"
            assert rec["result"] == {"answer": 42}
            assert rec["persisted"] is True
        finally:
            await jm.stop()

    def test_get_job_endpoint_falls_back_to_history(self):
        """模拟重启（内存清空）→ GET /api/jobs/{id} 命中 job_record 历史"""
        from fastapi.testclient import TestClient

        from app.db import save_job_record
        from webapi.main import app

        save_job_record(
            {
                "id": "history1",
                "name": "old-job",
                "status": "FAILED",
                "payload": {"k": "v"},
                "result": None,
                "error": "ValueError: boom",
                "progress": {},
                "created_by": "sysadmin",
                "created_at": "2026-12-01T00:00:00",
                "started_at": None,
                "finished_at": "2026-12-01T00:00:05",
            }
        )
        client = TestClient(app)  # 不启 lifespan：job_manager 内存为空，等价重启后
        r = client.get("/api/jobs/history1")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["status"] == "FAILED"
        assert body["error"] == "ValueError: boom"
        assert body["persisted"] is True
        assert client.get("/api/jobs/definitely-missing").status_code == 404
