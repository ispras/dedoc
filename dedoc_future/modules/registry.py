from dedoc_future.abstract.modules import AbstractModule
from dedoc_future.errors.config import ConfigError


class ModuleRegistry:
    """
    Module types available to the system, keyed by module name.
    """

    def __init__(self) -> None:
        self._name2module: dict[str, type[AbstractModule]] = {}

    def register(self, module: type[AbstractModule]) -> None:
        name = module.name
        if not name.isidentifier():
            raise ConfigError(f"Module name `{name}` must be a valid python identifier")
        if name in self._name2module:
            raise ConfigError(f"Duplicate module name: {name}")
        self._name2module[name] = module

    def get(self, name: str) -> type[AbstractModule]:
        if name not in self._name2module:
            raise ConfigError(f"Module not found: {name}")
        return self._name2module[name]

    def reachable_types(self, root_name: str) -> tuple[type[AbstractModule], ...]:
        """
        All module types reachable from the root module, one config entry per module name.

        Different module types may share a name, the config of such a name is generated from the first type encountered.
        """
        types: dict[str, type[AbstractModule]] = {}
        seen: set[type[AbstractModule]] = set()

        def visit(module_type: type[AbstractModule]) -> None:
            if module_type in seen:
                return
            seen.add(module_type)
            types.setdefault(module_type.name, module_type)
            for child_type in module_type.child_types():
                visit(child_type)

        visit(self.get(root_name))
        return tuple(types.values())
