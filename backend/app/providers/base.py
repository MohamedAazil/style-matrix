"""A name -> factory registry, so a real provider can replace a mock by setting an env var.

    registry = ProviderRegistry("push", "push_provider")
    registry.register("mock", MockPushProvider)
    registry.register("webpush", WebPushProvider)   # added later, e.g. by a feature module
    provider = registry.get()                         # picks PUSH_PROVIDER, default "mock"
"""
import logging
from typing import Callable

from app.config import get_settings

logger = logging.getLogger(__name__)


class ProviderRegistry:
    def __init__(self, kind: str, setting: str):
        self.kind = kind
        self.setting = setting
        self._factories: dict[str, Callable[[], object]] = {}
        self._instances: dict[str, object] = {}

    def register(self, name: str, factory: Callable[[], object]):
        self._factories[name] = factory
        self._instances.pop(name, None)

    def names(self) -> list[str]:
        return sorted(self._factories)

    def selected_name(self) -> str:
        name = getattr(get_settings(), self.setting)
        if name not in self._factories:
            logger.warning("Unknown %s provider %r, using the mock", self.kind, name)
            return "mock"
        return name

    def get(self):
        name = self.selected_name()
        if name not in self._instances:
            self._instances[name] = self._factories[name]()
        return self._instances[name]

    def is_demo(self) -> bool:
        return self.selected_name() == "mock"

    def reset(self):
        """Drops cached instances, so mocks start empty. For tests."""
        self._instances.clear()
