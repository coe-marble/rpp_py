import asyncio
import threading
import weakref

import pytest

from rpp_py.rpp_runtime_client_context import RppRuntimeClientContext


def test_returned_capability_is_released_on_its_owning_loop():
    class WireClient:
        pass

    async def verify():
        context = RppRuntimeClientContext("localhost", 1)
        loop = asyncio.get_running_loop()
        context._loop = loop
        released = loop.create_future()

        def on_release(_):
            loop.call_soon_threadsafe(released.set_result, threading.get_ident())

        wire_client = WireClient()
        reference = weakref.ref(wire_client, on_release)
        returned = context.retain_returned_capability(wire_client)
        assert returned.get() is wire_client
        del wire_client

        await asyncio.to_thread(returned.close)
        assert await asyncio.wait_for(released, timeout=2) == threading.get_ident()
        assert reference() is None
        assert not context._capability_scope._capabilities
        with pytest.raises(RuntimeError, match="released"):
            returned.get()

    asyncio.run(verify())


def test_closing_the_connection_invalidates_returned_capabilities():
    async def verify():
        context = RppRuntimeClientContext("localhost", 1)
        context._loop = asyncio.get_running_loop()
        returned = context.retain_returned_capability(object())

        await context.stop()
        with pytest.raises(RuntimeError, match="connection is closed"):
            returned.get()

    asyncio.run(verify())
