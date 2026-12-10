import asyncio
from itertools import count

import capnp

from rpp_py.capnp_runtime import CapnpRuntime


class _ReturnedCapability:
    """Keep the wire client on the loop that owns its RPC connection."""

    def __init__(self, context, token, loop):
        self._context = context
        self._token = token
        self._loop = loop

    def get(self):
        context = self._context
        if context is None:
            raise RuntimeError("Returned capability has been released.")
        if asyncio.get_running_loop() is not self._loop:
            raise RuntimeError("Use the asyncio loop that owns this returned capability.")
        if self._token not in context._capabilities:
            raise RuntimeError("Returned capability's connection is closed.")
        return context._capabilities[self._token]

    def borrow(self):
        try:
            owner = asyncio.get_running_loop() is self._loop
        except RuntimeError:
            owner = False
        return self.get() if owner else None

    def retain_related(self, client):
        self.get()
        return self._context.retain(client)

    def close(self):
        context = self._context
        if context is None:
            return
        self._context = None
        capabilities = context._capabilities
        try:
            same_loop = asyncio.get_running_loop() is self._loop
        except RuntimeError:
            same_loop = False
        if same_loop:
            capabilities.pop(self._token, None)
            return
        try:
            self._loop.call_soon_threadsafe(capabilities.pop, self._token, None)
        except RuntimeError:
            # The context clears every live capability before closing its loop.
            pass

    def __del__(self):
        self.close()


class RppRuntimeClientContext:
    def __init__(self, host: str, port: int, runtime=None):
        self.host = host
        self.port = port
        self._stream = None
        self._rpc_client = None
        self._loop = None
        self._capability_scope = CapabilityScope()
        if runtime is None:
            self.runtime = CapnpRuntime()
        else:
            self.runtime = runtime



    def get_runtime(self):
        return self.runtime

    @property
    def is_started(self) -> bool:
        return self._stream is not None

    def get_client(self):
        return self._rpc_client.bootstrap()

    def retain_returned_capability(self, client):
        if self._loop is None or asyncio.get_running_loop() is not self._loop:
            raise RuntimeError("Retain returned capabilities on the connection's asyncio loop.")
        return self._capability_scope.retain(client)

    async def start(self, timeout=None): # in ms
        await self.runtime.start()
        while True:
            try:
                self._stream = await capnp.AsyncIoStream.create_connection(self.host, self.port)
                self._rpc_client = capnp.TwoPartyClient(self._stream)
                self._loop = asyncio.get_running_loop()
                return True, None
            except Exception as e:
                if timeout is not None and timeout <= 0:
                    return False, e
                if timeout is not None:
                    timeout -= 100  # Decrease timeout by 100 ms
                await asyncio.sleep(0.1)  # Wait for 100 ms before retrying


    async def stop(self):
        if self._loop is not None and asyncio.get_running_loop() is not self._loop:
            raise RuntimeError("Close the connection on its owning asyncio loop.")
        self._capability_scope.clear()
        self._loop = None
        self._rpc_client = None
        self._stream = None
        await self.runtime.stop()


    async def __aenter__(self):
        await self.runtime.start()
        return self

    async def __aexit__(self, exc_type, exc_value, traceback):
        await self.stop()


class CapabilityScope:
    """Own pycapnp clients on the loop that received them."""

    def __init__(self):
        self._tokens = count()
        self._capabilities = {}

    def retain(self, client):
        token = next(self._tokens)
        self._capabilities[token] = client
        return _ReturnedCapability(self, token, asyncio.get_running_loop())

    def clear(self):
        self._capabilities.clear()
