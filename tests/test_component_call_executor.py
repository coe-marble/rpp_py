import asyncio
import concurrent.futures

import pytest

from rpp_py.component_call_executor import ComponentCallExecutor


@pytest.fixture
def executor():
    executor = ComponentCallExecutor()
    executor.start()
    try:
        yield executor
    finally:
        executor.stop()


def test_concurrent_calls_keep_their_own_results(executor):
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        calls = [pool.submit(executor.call, asyncio.sleep(0, result=i)) for i in range(20)]
        assert [call.result(timeout=5) for call in calls] == list(range(20))


def test_call_propagates_errors_and_cancellation(executor):
    async def fail(error):
        raise error

    with pytest.raises(ValueError, match="failed"):
        executor.call(fail(ValueError("failed")))
    with pytest.raises(concurrent.futures.CancelledError):
        executor.call(fail(asyncio.CancelledError()))
    assert executor.submit(asyncio.sleep(0, result=42)).result(timeout=5) == 42


def test_nested_calls_can_return_to_waiting_loop(executor):
    other = ComponentCallExecutor()
    other.start()

    async def callback():
        assert executor.owns_current_loop()
        with pytest.raises(RuntimeError, match="cannot block"):
            executor.call(asyncio.sleep(0))
        return 42

    async def nested():
        assert other.owns_current_loop()
        return await asyncio.wrap_future(executor.submit(callback()))

    async def outer():
        return await asyncio.wrap_future(other.submit(nested()))

    try:
        assert executor.submit(outer()).result(timeout=5) == 42
    finally:
        other.stop()
