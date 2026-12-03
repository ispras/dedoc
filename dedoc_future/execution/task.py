"""
The task unit of the execution engine.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from tdm import TalismanDocument

from dedoc_future.execution.context_tree import ContextId

if TYPE_CHECKING:
    from dedoc_future.abstract import ImmutableBaseModel
    from dedoc_future.abstract.modules import TaskModule


@dataclass(frozen=True)
class Task:
    """
    A task ready to launch.

    Attributes
    ----------
    module:
        the module to run (its ``run`` is the task body, executed on a worker).
    data:
        the input of the task's ``run``: the container built by the module's ``container_spec``
        (a merge task receives the sublane documents of its split, in subtask order).
    params:
        the module's part of the system runtime config.
    context_id:
        the context id the task belongs to.
    """

    module: TaskModule
    data: TalismanDocument | tuple[TalismanDocument, ...]
    params: ImmutableBaseModel
    context_id: ContextId
