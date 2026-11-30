from copy import deepcopy
from collections.abc import Mapping
from types import MappingProxyType
from typing import List

from rpp_common.parameter_description import ParameterDescription
from rpp_common.parameter_helpers import load_component_parameters


class Parameters(Mapping):

    def __init__(self, parameters_dict=None, *, read_only=False):
        values = parameters_dict if parameters_dict is not None else {}
        self.params = MappingProxyType(values) if read_only else values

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
        return Parameters(resolved_parameters)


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
