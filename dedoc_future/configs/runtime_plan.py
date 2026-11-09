from dataclasses import dataclass

from networkx import DiGraph
from tdm import TalismanDocument

from dedoc_future.abstract import ImmutableBaseModel
from dedoc_future.abstract.modules import AbstractModule
from dedoc_future.configs.runtime import RuntimeConfig


@dataclass(frozen=True)
class ResolvedStep:
    module: AbstractModule
    params: ImmutableBaseModel


class RuntimePlan:
    def __init__(self, graph: DiGraph, modules: dict[str, AbstractModule], runtime_config: RuntimeConfig):
        self._graph = graph
        self._modules = modules  # instance_id -> module
        self._config = runtime_config
        self._completed: set[str] = set()
        self._failed: set[str] = set()
        self._in_progress: set[str] = set()

    def ready_steps(self, document: TalismanDocument) -> tuple[ResolvedStep, ...]:
        result: list[ResolvedStep] = []

        for iid, module in self._modules.items():
            if iid in self._completed or iid in self._failed:
                continue
            if not self._blockers_done(iid):
                continue

            chain = module.resolve(document, self._config.get_for(module))
            if not chain:
                continue

            for i, submodule in enumerate(chain):
                result.append(ResolvedStep(module=submodule, params=self._config.get_for(submodule)))

        return tuple(result)

    def _blockers_done(self, iid: str) -> bool:
        module = self._modules[iid]
        return all(b in self._completed for b in (module.blockers or ()))

    def mark_started(self, iid: str) -> None:
        self._in_progress.add(iid)

    def mark_completed(self, iid: str) -> None:
        self._in_progress.discard(iid)
        self._completed.add(iid)

    def mark_failed(self, iid: str) -> None:
        self._in_progress.discard(iid)
        self._failed.add(iid)

    @property
    def is_finished(self) -> bool:
        return all(iid in self._completed or iid in self._failed for iid in self._modules)

    @property
    def has_failed(self) -> bool:
        return bool(self._failed)

    def pending_blocked(self) -> list[str]:
        return [
            iid for iid in self._modules if iid not in self._completed and iid not in self._failed and not self._blockers_done(iid)
        ]
