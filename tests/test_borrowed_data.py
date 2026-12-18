import asyncio
import importlib.util
from pathlib import Path
import shutil
import sys

import capnp
from pydantic import ValidationError
import pytest
import rpp_common

from rpp_plugin_registrator.payload_builders import build_plugin_type_info_payload
from rpp_plugin_registrator.plugin_descriptors import capnp as descriptor
from rpp_plugin_registrator.plugin_descriptors.core import PluginTypeInfo, PluginTypeRegisterData
from rpp_plugin_registrator.plugin_scaffold.python_scaffold import scaffold_python_from_capnp
from rpp_py import capnp_schema
from rpp_py.adapter_info import AdapterClientParams, AdapterServerParams
from rpp_py.logger import RppLogger


@pytest.fixture
def generated_types(tmp_path, monkeypatch):
    annotations = tmp_path / "rpp_common" / "anot.capnp"
    annotations.parent.mkdir()
    shutil.copyfile(Path(rpp_common.__file__).parent / "plugin_types/anot.capnp", annotations)
    source = tmp_path / "borrowed_buffers.capnp"
    source.write_text('''@0x998792bc918e4901;
using Anot = import "rpp_common/anot.capnp";

struct Payload {
  cells @0 :Data $Anot.allowBorrowedData;
  ordinary @1 :Data;
}

struct Frame {
  layers @0 :List(Payload);
}

interface BufferEcho $Anot.plugin("BufferEcho") {
  exchange @0 (input :Frame) -> (output :Frame, count :UInt32);
}
''', encoding="utf-8")
    parser = capnp.SchemaParser()
    wire = parser.load(str(source))
    monkeypatch.setattr(descriptor, "load_capnp_schema_from_file",
                        lambda *args, **kwargs: (parser, wire))
    parsed = descriptor.parse_capnp_plugin(source, None, relative_to_source=False)
    assert parsed.is_valid, parsed.message
    data = parsed.data
    info = build_plugin_type_info_payload(data.plugins[0], data.interfaces["BufferEcho"], source)
    info.update(Library="borrowed_fixture", PluginTypeName="borrowed_fixture::BufferEcho")
    description = PluginTypeInfo(
        info, parse_data=data, register_data=PluginTypeRegisterData(str(source), ""))
    scaffold_python_from_capnp(description, tmp_path)

    def load_generated_module(package, name):
        qualified_name = f"{package}.borrowed_fixture.{name}"
        path = tmp_path / "python" / package / "borrowed_fixture" / f"{name}.py"
        spec = importlib.util.spec_from_file_location(qualified_name, path)
        module = importlib.util.module_from_spec(spec)
        monkeypatch.setitem(sys.modules, qualified_name, module)
        spec.loader.exec_module(module)
        return getattr(module, name)

    return wire, load_generated_module


def test_reader_passthrough_and_client_conversion(generated_types):
    wire, _ = generated_types
    reader = wire.Frame.new_message(layers=[dict(cells=b"abc", ordinary=b"xyz")]).as_reader()
    assert capnp_schema.to_capnp_value(reader) is reader
    assert capnp_schema.to_capnp_value(reader, convert_readers=True) == reader.to_dict()


def test_native_buffer_stays_borrowed_in_nested_structs(generated_types):
    _, load = generated_types
    payload_type = load("rpp_schema", "Payload")
    frame_type = load("rpp_schema", "Frame")
    source = bytearray(b"abc")
    payload = payload_type(cells=memoryview(source), ordinary=b"owned")
    frame = frame_type(layers=[payload])

    cells = frame.layers[0].cells
    assert cells.obj is source
    assert cells.readonly
    assert frame.as_dict()["layers"][0]["cells"] is cells
    assert frame.layers[0].ordinary == b"owned"
    del frame, payload, source
    assert cells.tobytes() == b"abc"


def test_borrowed_field_validates_views_on_assignment(generated_types):
    _, load = generated_types
    payload_type = load("rpp_schema", "Payload")
    payload = payload_type(cells=b"owned")
    assert payload.cells == b"owned"
    original = memoryview(b"abcd")
    payload.cells = original
    assert payload.cells is original
    with pytest.raises(ValidationError, match="requires a contiguous buffer"):
        payload.cells = original[::2]
    with pytest.raises(ValidationError):
        payload.ordinary = original


def test_generated_rpc_adapters_marshal_borrowed_fields_in_both_directions(
        generated_types, monkeypatch):
    wire, load = generated_types
    payload_type = load("rpp_schema", "Payload")
    frame_type = load("rpp_schema", "Frame")
    load("rpp_plugin_types", "BufferEcho")
    monkeypatch.setattr(capnp_schema, "get_server_class", lambda *args: wire.BufferEcho.Server)
    server_type = load("rpp_plugin_types", "BufferEcho_AdapterServer")
    client_type = load("rpp_plugin_types", "BufferEcho_AdapterClient")
    request_bytes = bytes((0, 127, 255))
    reply_bytes = bytes((255, 1, 0))
    source = memoryview(bytearray(request_bytes))
    reply = memoryview(bytearray(reply_bytes))
    request_frame = frame_type(layers=[payload_type(cells=source, ordinary=b"request")])

    class Backend:
        def exchange(self, input, **kwargs):
            assert input.layers[0].cells == request_bytes
            assert input.layers[0].ordinary == b"request"
            response = frame_type(layers=[payload_type(cells=reply, ordinary=b"response")])
            return response, len(reply)

    async def exchange():
        async with capnp.kj_loop():
            server = server_type()
            server.configure_adapter_server__(
                AdapterServerParams(backend=Backend(), plugin_name="BufferEcho"))
            client = client_type(logger=RppLogger("borrowed_data_test"))
            client.configure_adapter_client__(AdapterClientParams(plugin_name="BufferEcho"))
            # Use a local Cap'n Proto capability to exercise both wire adapters.
            client._client = wire.BufferEcho._new_client(server)
            client._caller_loop = asyncio.get_running_loop()
            try:
                output, count = await client.exchange_async(request_frame)
                assert output.layers[0].cells == reply_bytes
                assert output.layers[0].ordinary == b"response"
                assert count == len(reply)
                assert request_frame.layers[0].cells.obj is source.obj
            finally:
                await client.disconnect_adapter_client_async()

    asyncio.run(exchange())
