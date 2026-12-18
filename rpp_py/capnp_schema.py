import capnp

from rpp_plugin_registrator.registry_config import get_app_registry_path
from rpp_plugin_registrator.plugin_descriptors.capnp import load_capnp_schema_from_file

_PLUGIN_CAPNP_REGISTRY = {}
_STRUCT_CAPNP_REGISTRY = {}


def _capnp_file_path(plugin_name: str, file_name: str):
    lib_name, _ = plugin_name.split("::")
    return get_app_registry_path() / "capnp" / lib_name / file_name


def _register_capnp_plugin(plugin_name: str, file_name: str):
    """Register a Cap'n Proto plugin class in the global registry."""
    _, class_name = plugin_name.split("::")
    capnp_file_path = _capnp_file_path(plugin_name, file_name)
    if not capnp_file_path.exists():
        raise FileNotFoundError(f"Cap'n Proto file '{capnp_file_path}' does not exist.")

    parser, loaded = load_capnp_schema_from_file(capnp_file_path, \
            relative_to_source=False,
            with_random_schema_id=False,
            use_global_parser=False)

    class_obj = getattr(loaded, class_name, None)
    if class_obj is None:
        raise ValueError(f"Class '{class_name}' not found in Cap'n Proto schema '{capnp_file_path}'.")
    # Keep the parser alive for the lifetime of the generated Cap'n Proto type.
    # Unlike capnp.load(), SchemaParser does not share mutable global state across
    # temporary RPP homes used in the same Python process.
    _PLUGIN_CAPNP_REGISTRY[(plugin_name, capnp_file_path.resolve())] = \
        (parser, class_obj)
    return class_obj

def get_client_class(plugin_name: str, file_name: str):
    capnp_file_path = _capnp_file_path(plugin_name, file_name).resolve()
    entry = _PLUGIN_CAPNP_REGISTRY.get((plugin_name, capnp_file_path), None)
    if entry is not None:
        return entry[1]
    return _register_capnp_plugin(plugin_name, file_name)


def get_server_class(plugin_name: str, file_name: str):
    capnp_file_path = _capnp_file_path(plugin_name, file_name).resolve()
    entry = _PLUGIN_CAPNP_REGISTRY.get((plugin_name, capnp_file_path), None)
    if entry is not None:
        return entry[1].Server
    return _register_capnp_plugin(plugin_name, file_name).Server


def get_struct_class(library_name: str, struct_name: str):
    """Load a registered data struct by its stable library/type identity."""
    key = (library_name, struct_name)
    if key in _STRUCT_CAPNP_REGISTRY:
        return _STRUCT_CAPNP_REGISTRY[key][1]
    directory = get_app_registry_path() / "capnp" / library_name
    for path in directory.glob("*.capnp"):
        parser, loaded = load_capnp_schema_from_file(
            path, relative_to_source=False, with_random_schema_id=False,
            use_global_parser=False)
        struct = getattr(loaded, struct_name, None)
        if struct is not None:
            _STRUCT_CAPNP_REGISTRY[key] = (parser, struct)
            return struct
    raise ValueError(f"Struct '{library_name}::{struct_name}' is not registered")


def to_capnp_value(value, *, convert_readers: bool = False):
    """Prepare a Python value for pycapnp without changing its native backing."""
    if isinstance(value, memoryview):
        # Use the portable pycapnp representation for Data on the wire.
        return value.tobytes()
    # Probing a reader for as_dict performs a failed schema field lookup.
    if isinstance(value, capnp._DynamicStructReader):
        if not convert_readers:
            return value
        value = value.to_dict()
    elif hasattr(value, "as_dict"):
        value = value.as_dict()
    elif convert_readers and hasattr(value, "to_dict"):
        value = value.to_dict()

    if isinstance(value, dict):
        return {
            key: to_capnp_value(item, convert_readers=convert_readers)
            for key, item in value.items()
        }
    if isinstance(value, list) or (convert_readers and isinstance(value, tuple)):
        return [to_capnp_value(item, convert_readers=convert_readers) for item in value]
    if isinstance(value, tuple):
        # pycapnp uses a top-level tuple to unpack multiple server results.
        return tuple(to_capnp_value(item) for item in value)
    return value


__all__ = ["get_client_class", "get_server_class", "get_struct_class", "to_capnp_value"]
