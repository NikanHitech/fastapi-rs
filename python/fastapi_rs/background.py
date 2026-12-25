"""Background tasks executed after the response (or stream) is produced."""
from __future__ import annotations

import asyncio
import functools
import inspect
import traceback
from typing import Any, Callable


class BackgroundTasks:
    """Collect tasks in a handler/dependency and run them after the response."""

    __slots__ = ("tasks",)

    def __init__(self) -> None:
        self.tasks: list[tuple[Callable[..., Any], tuple[Any, ...], dict[str, Any]]] = []

    def add_task(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        self.tasks.append((func, args, kwargs))

    async def run(self, executor: Any = None) -> None:
        for func, args, kwargs in self.tasks:
            try:
                if inspect.iscoroutinefunction(func):
                    await func(*args, **kwargs)
                else:
                    loop = asyncio.get_running_loop()
                    result = await loop.run_in_executor(
                        executor, functools.partial(func, *args, **kwargs)
                    )
                    if inspect.isawaitable(result):
                        await result
            except Exception:
                traceback.print_exc()

    def __len__(self) -> int:
        return len(self.tasks)
