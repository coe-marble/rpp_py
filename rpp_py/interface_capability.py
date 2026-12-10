"""Transport adapters for named Cap'n Proto interface references."""

import asyncio
from importlib import import_module
import inspect

from rpp_py.adapter_info import AdapterClientParams, AdapterServerParams


def _adapter_class(library, interface, role):
    class_name = f"{interface}_Adapter{role}"
    return getattr(import_module(f"rpp_plugin_types.{library}.{class_name}"), class_name)


def export_capability(plugin, library, interface, logger, *, wire_schema=None):
    native_type = getattr(import_module(f"rpp_plugin_types.{library}.{interface}"), interface)
    if not isinstance(plugin, native_type):
        raise TypeError(f"Capability must implement {library}::{interface}.")
    borrow = getattr(plugin, "_borrow_wire_capability", None)
    if borrow is not None:
        wire = borrow()
        if wire is not None:
            return wire.cast_as(wire_schema) if wire_schema is not None else wire
    adapter = _adapter_class(library, interface, "Server")(logger=logger)
    if wire_schema is not None:
        if adapter.schema.node.id != wire_schema.node.id:
            raise TypeError(f"Wire schema does not match {library}::{interface}.")
        # pycapnp checks the schema from the destination parser when assigning
        # a capability, even when both parsers loaded the same interface ID.
        adapter.schema = wire_schema
    adapter.configure_adapter_server__(AdapterServerParams(
        backend=plugin, plugin_name=f"{library}::{interface}"))
    return adapter.create_capability_adapter_server__(exported_reference=True)


def import_capability(lease, library, interface, *, logger, executor=None, loop=None):
    adapter = _adapter_class(library, interface, "Client")(logger=logger)
    adapter.configure_adapter_client__(AdapterClientParams(plugin_name=f"{library}::{interface}"))
    adapter._attach_wire_capability(lease, executor, loop)
    return adapter


async def invoke_capability_provider(provider, method, use_worker, /, **kwargs):
    # Forwarding across loops requires an async call on the original proxy.
    if getattr(provider, "_borrow_wire_capability", None) is not None:
        return await getattr(provider, f"{method}_async")(**kwargs)
    callback = getattr(provider, method)
    if use_worker and not inspect.iscoroutinefunction(callback):
        task = asyncio.create_task(asyncio.to_thread(callback, **kwargs))
        try:
            result = await asyncio.shield(task)
        except asyncio.CancelledError:
            # Keep the serial call occupied until the synchronous backend exits.
            await asyncio.gather(task, return_exceptions=True)
            raise
    else:
        result = callback(**kwargs)
    return await result if inspect.isawaitable(result) else result


class CallbackExecutor:
    """Let a synchronous plugin worker call a capability on its server loop."""

    def __init__(self, loop):
        self.loop = loop

    def submit(self, coroutine):
        try:
            return asyncio.run_coroutine_threadsafe(coroutine, self.loop)
        except RuntimeError:
            coroutine.close()
            raise

    def call(self, coroutine):
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self.loop:
            coroutine.close()
            raise RuntimeError("Use the async capability method on the RPC loop.")
        return self.submit(coroutine).result()
