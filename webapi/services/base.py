"""Service 层公共基础（异常 + 通用工具）"""

from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Any, TypeVar

import anyio.to_thread
from fastapi import HTTPException, status

T = TypeVar("T")


# noqa UP047：PEP 695 写法 `run_sync[T]` 在 Python 3.11 上是语法错误，而 CI 矩阵目前仍含 3.11。
# 批次 3 把 requires-python 收紧到 >=3.12 时一并改写并去掉这个 noqa。
async def run_sync(func: Callable[..., T], *args: Any, **kwargs: Any) -> T:  # noqa: UP047
    """R-2（2026-11-23）：在工作线程中执行同步业务函数，避免阻塞事件循环。

    app/ 业务层是同步代码（sqlite3 线程本地连接 + CPU 计算 + LLM 网络调用）。
    webapi 的 async service 调用它们时一律经过这里，保证 SSE / 视口查询 / 健康检查不被卡住。
    业务层 `threading.local` 连接天然按线程隔离，线程安全由此保证。
    """
    return await anyio.to_thread.run_sync(functools.partial(func, *args, **kwargs))


class ServiceError(HTTPException):
    """业务异常（Service 层抛出，FastAPI 自动转 JSON 响应）"""

    def __init__(
        self, message: str, status_code: int = status.HTTP_400_BAD_REQUEST, code: str = "service_error"
    ) -> None:
        super().__init__(
            status_code=status_code,
            detail={"code": code, "message": message},
        )


class NotFoundError(ServiceError):
    def __init__(self, resource: str, id_: int | str) -> None:
        super().__init__(
            message=f"{resource} #{id_} not found",
            status_code=status.HTTP_404_NOT_FOUND,
            code="not_found",
        )


class PermissionDeniedError(ServiceError):
    def __init__(self, message: str = "Permission denied") -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_403_FORBIDDEN,
            code="permission_denied",
        )
