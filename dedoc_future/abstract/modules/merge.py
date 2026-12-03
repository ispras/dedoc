from __future__ import annotations

from abc import ABCMeta, abstractmethod

from tdm import TalismanDocument

from dedoc_future.abstract import ContainerSpec, ImmutableBaseModel
from dedoc_future.abstract.modules.abstract import AbstractModule
from dedoc_future.abstract.modules.task_module import TaskModule


class MergeModule(TaskModule[tuple[TalismanDocument, ...], TalismanDocument], metaclass=ABCMeta):
    """
    A module that merges the per-subtask documents of the split module it closes into a whole.

    The split module is paired with the merge explicitly in the parent composite's :class:`~dedoc_future.abstract.modules.composite.ModuleSpec`.
    """

    def __init__(self) -> None:
        super().__init__()
        self._split: AbstractModule | None = None

    def set_split(self, split: AbstractModule) -> None:
        """
        Set the split module whose subtasks this merge closes (called by the parent composite).
        """
        if self._split is not None:
            raise RuntimeError(f"Split is already set for `{self.name}` module")
        self._split = split

    @property
    def split(self) -> AbstractModule:
        """
        The split module whose subtasks this merge closes (set by the parent composite at materialization).
        """
        if self._split is None:
            raise RuntimeError(f"Split is not set for `{self.name}` module")
        return self._split

    @classmethod
    def container_spec(cls) -> ContainerSpec:
        # a merge has no container: the plan builds its task data from the sublane documents of its split
        raise RuntimeError(f"`container_spec` is not used for `{cls.name}` merge module")

    @abstractmethod
    def run(self, data: tuple[TalismanDocument, ...], params: ImmutableBaseModel) -> TalismanDocument:
        """
        Merge the per-subtask documents (one per subtask of the split the merge closes, in subtask order) into a single document.

        :param data: the sublane documents, in subtask order.
        :param params: the module's own runtime config (the part of the system runtime config).
        :return: the merged document.
        """
        ...
