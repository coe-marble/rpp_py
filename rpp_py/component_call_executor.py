from __future__ import annotations

import asyncio
import concurrent.futures
import queue
import threading
from typing import Any, Coroutine, TypeVar


ResultT = TypeVar("ResultT")


class ComponentCallExecutor:
    """Execute component RPC coroutines on one dedicated loop thread."""

    def __init__(self) -> None:
        self._loop = asyncio.new_event_loop()
        self._ready = threading.Event()
        self._thread = threading.Thread(
            target=self._run, name="rpp-component-rpc", daemon=True)
        self._started = False

    def _run(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._ready.set()
        self._loop.run_forever()
        self._loop.close()

    def start(self) -> None:
        if self._started:
            return
        self._thread.start()
        self._ready.wait()
        self._started = True

    def submit(self, coroutine: Coroutine[Any, Any, ResultT]) \
            -> concurrent.futures.Future[ResultT]:
        if not self._started:
            raise RuntimeError("Component call executor is not running.")
        return asyncio.run_coroutine_threadsafe(coroutine, self._loop)

    def owns_current_loop(self) -> bool:
        """Check loop identity from an async adapter method."""
        return asyncio.get_running_loop() is self._loop

    def call(self, coroutine: Coroutine[Any, Any, ResultT]) -> ResultT:
        if threading.current_thread() is self._thread:
            coroutine.close()
            raise RuntimeError(
                "Component call executor cannot block its own event-loop thread.")
        if not self._started:
            raise RuntimeError("Component call executor is not running.")

        # A blocking caller needs just one result, without the second Future
        # and bidirectional cancellation callbacks used by submit().
        completed = queue.SimpleQueue()

        def finish(task):
            try:
                value = task.result()
            except asyncio.CancelledError:
                completed.put((False, concurrent.futures.CancelledError()))
            except BaseException as exc:
                completed.put((False, exc))
            else:
                completed.put((True, value))

        def schedule():
            try:
                self._loop.create_task(coroutine).add_done_callback(finish)
            except BaseException as exc:
                completed.put((False, exc))

        self._loop.call_soon_threadsafe(schedule)
        success, result = completed.get()
        if success:
            return result
        raise result

    def stop(self) -> None:
        if not self._started:
            return
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join()
        self._started = False
