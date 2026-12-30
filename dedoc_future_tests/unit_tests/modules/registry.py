from unittest import TestCase

from dedoc_future_tests.fakes import MarkerAModule, MarkerBModule

from dedoc_future.errors.config import ConfigError
from dedoc_future.modules.registry import ModuleRegistry


class TestModuleRegistry(TestCase):
    def test_register_and_get(self) -> None:
        registry = ModuleRegistry()
        registry.register(MarkerAModule)

        self.assertIs(registry.get("marker_a"), MarkerAModule)

    def test_get_missing(self) -> None:
        registry = ModuleRegistry()
        with self.assertRaises(ConfigError):
            registry.get("nope")

    def test_duplicate_name(self) -> None:
        class SameName(MarkerBModule):
            name = "marker_a"

        registry = ModuleRegistry()
        registry.register(MarkerAModule)
        with self.assertRaises(ConfigError):
            registry.register(SameName)

    def test_invalid_name(self) -> None:
        class BadName(MarkerAModule):
            name = "not valid"

        registry = ModuleRegistry()
        with self.assertRaises(ConfigError):
            registry.register(BadName)
