# rpp_py

Python [plugin][glossary-plugin] runtime, managed [components][glossary-component], and component server for RPP.

Each script configuration may set `ParameterContext`, a dictionary shared with
parameter loading and plugin contexts. Set `{"namespace": "jetski"}` and use
`rpp_common.parameter_helpers.append_namespace("map")` in `parameters.py`.
Plugins read it with `context.get_parameter_context()`, which returns the same
`Parameters` type used for component parameters, with `get()` and `get_as()`.

Documentation is maintained in `rpp_docs`:

- [Managed runtimes and lifecycle](../../rpp_docs/docs/runtime-lifecycle.md).
- [Component connections](../../rpp_docs/docs/component_connection.md).

[Read the guide on GitHub](https://github.com/coe-marble/rpp_docs/blob/develop/docs/runtime-lifecycle.md).

[glossary-plugin]: https://github.com/coe-marble/rpp_docs/blob/develop/docs/glossary.md#plugin "Plugin: a concrete implementation of a Plugin Type."
[glossary-component]: https://github.com/coe-marble/rpp_docs/blob/develop/docs/glossary.md#component "Component: a saved plugin configuration with parameters and optional subcomponents."
