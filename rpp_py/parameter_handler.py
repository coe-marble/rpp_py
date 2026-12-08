from copy import deepcopy
from collections.abc import Mapping
from dataclasses import is_dataclass, replace
import math
from types import MappingProxyType
from typing import List

from rpp_common.parameter_description import ParameterDescription
from rpp_common.parameter_helpers import load_component_parameters


class Parameters(Mapping):

    def __init__(self, parameters_dict=None, *, read_only=False, declarations=None):
        values = parameters_dict if parameters_dict is not None else {}
        self.params = MappingProxyType(values) if read_only else values
        self.declarations = declarations if declarations is not None else {}

    def __getitem__(self, name):
        return self.params[name]

    def __iter__(self):
        return iter(self.params)

    def __len__(self):
        return len(self.params)

    def get(self, param_name, default_value=None):
        return self.params.get(param_name, default_value)

    def get_as(self, param_name, expected_type, default_value=None):
        value = self.get(param_name, default_value)
        if not isinstance(expected_type, type):
            raise TypeError(f"Expected type must be a type, got {type(expected_type).__name__} instead.")
        if not isinstance(value, dict):
            raise TypeError(f"Parameter '{param_name}' is not a dictionary, cannot convert to {expected_type.__name__}.")
        return_value = expected_type()
        for key, val in value.items():
            if not hasattr(return_value, key):
                raise AttributeError(f"'{expected_type.__name__}' object has no attribute '{key}'")
            setattr(return_value, key, val)
        return return_value

    def prepare_overrides(self, overrides):
        changes = {}
        for name, value in overrides.items():
            if name not in self.params:
                raise ValueError(f"Unknown parameter {name!r}")
            try:
                changes[name] = _normalize_value(value, self.declarations.get(name), self.params[name])
            except (TypeError, ValueError, OverflowError) as error:
                raise ValueError(f"Parameter {name!r}: {error}") from error
        updated = {**self.params, **changes}
        return Parameters(deepcopy(changes), read_only=True), Parameters(
            updated, declarations=self.declarations)


_VALUE_TYPES = {bool: "bool", int: "int", float: "float", str: "string",
                list: "array", tuple: "array", dict: "object"}


def _normalize_value(value, declaration, current):
    declaration = declaration or {}
    kind = declaration.get("type") or _VALUE_TYPES.get(type(current))
    if kind in (None, "null") and value is None and current is None:
        return None
    if kind == "float" and type(value) in (float, int):
        converted = float(value)
        if type(value) is int and not math.isfinite(converted):
            raise ValueError("outside the floating-point range")
        return converted
    if kind == "int" and type(value) is int:
        if not -(2**63) <= value < 2**63:
            raise ValueError("outside the signed 64-bit integer range")
        return value
    if (kind == "bool" and type(value) is bool) or (kind == "string" and isinstance(value, str)):
        return value
    if kind == "array" and isinstance(value, (list, tuple)):
        elements = declaration.get("elements", declaration.get("default_value", []))
        existing = current if isinstance(current, (list, tuple)) else ()
        converted = []
        for index, item in enumerate(value):
            element = {"type": declaration["element_type"]} if declaration.get("element_type") else None
            if elements:
                element = elements[index] if index < len(elements) else elements[0]
            previous = existing[index] if index < len(existing) else existing[0] if existing else None
            converted.append(_normalize_value(item, element, previous))
        return tuple(converted) if isinstance(current, tuple) else converted
    if kind == "object" and isinstance(value, Mapping):
        fields = declaration.get("fields") or {}
        existing = current if isinstance(current, Mapping) else getattr(current, "__dict__", {})
        if set(value) != (fields.keys() or existing.keys()):
            raise ValueError("object fields do not match the declaration")
        converted = {name: _normalize_value(item, fields.get(name), existing.get(name))
                     for name, item in value.items()}
        if is_dataclass(current):
            return replace(current, **converted)
        if not isinstance(current, Mapping) and hasattr(current, "__dict__"):
            result = deepcopy(current)
            for name, item in converted.items():
                setattr(result, name, item)
            return result
        return converted
    raise TypeError(f"expected {kind or 'a value with a declared type'}")

class ParameterHandler:

    def __init__(self, folder, parameter_context=None):
        self.folder = folder
        self.parameter_context = parameter_context


    def load_parameters_from_python_module(self):
        return load_component_parameters(self.folder, self.parameter_context)

    @classmethod
    def resolve_params(cls, description: dict | List[ParameterDescription], module_parameters: dict):
        resolved_parameters = {}
        if isinstance(description, dict):
            for param_name, param_info in description.items():
                default_value = cls.resolve_default_value(param_info)
                if hasattr(module_parameters, param_name):
                    resolved_parameters[param_name] = \
                        getattr(module_parameters, param_name)
                else:
                    resolved_parameters[param_name] = deepcopy(default_value)
        else:
            for param_info in description:
                default_value = param_info.default_value
                if hasattr(module_parameters, param_info.name):
                    resolved_parameters[param_info.name] = \
                        getattr(module_parameters, param_info.name)
                else:
                    resolved_parameters[param_info.name] = deepcopy(default_value)
        declarations = description if isinstance(description, dict) else None
        return Parameters(resolved_parameters, declarations=declarations)


    @classmethod
    def resolve_default_value(cls, param_info):
        # Handle custom class types by instantiating them with the provided parameters

        if param_info['type'] == 'array':
            return [cls.resolve_default_value(x) \
                    for x in param_info.get('default_value', [])]
        if param_info['type'] == 'object':
            resolved = {}
            for f in param_info.get('fields', []).values():
                resolved[f['name']] = cls.resolve_default_value(f)
            return resolved
        if 'default_value' in param_info:
            return param_info['default_value']

        raise RuntimeError(f"Parameter info does not contain a default value: {param_info}")



    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        pass
