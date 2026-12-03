from __future__ import annotations

from abc import ABCMeta, abstractmethod

from tdm import TalismanDocument

from dedoc_future.abstract import ImmutableBaseModel
from dedoc_future.abstract.modules.task_module import TaskModule


class SplitModule(TaskModule[TalismanDocument, tuple[TalismanDocument, ...]], metaclass=ABCMeta):
    """
    A module that splits the task into subtasks for parts of the processed data.

    When the split task finishes, the plan opens one sublane per subtask, each with its own document state seeded from the subtask document.
    All modules that follow the split in the pipeline (up to the corresponding merge module) are executed once per subtask, in parallel, on the subtask data.

    The per-subtask results live in the sublane states; the parent document is updated by the corresponding merge module only.
    """

    @abstractmethod
    def run(self, data: TalismanDocument, params: ImmutableBaseModel) -> tuple[TalismanDocument, ...]:
        """
        Split the data into subtasks: one document per subtask, in subtask order (the order of the data in the document, e.g. page order).

        :param data: the container built by :meth:`container_spec`.
        :param params: the module's own runtime config (the part of the system runtime config).
        :return: one document per subtask; the document nodes are the data nodes the subtask operates on.
        """
        ...
