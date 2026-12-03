from __future__ import annotations

from dataclasses import dataclass, field

from dedoc_future.abstract.modules import ModuleId
from dedoc_future.errors.config import ConfigError
from dedoc_future.execution import DocumentState

ContextId = int


@dataclass
class ContextNode:
    """
    A node of the processing context tree.

    The root context is the whole document; every split task completion adds a child context (a sublane) for one of its subtasks.
    A module runs in every context node whose ``split`` equals the module's processing context:
    once for the whole document in the root context, once per subtask in the sublane of its split.

    Attributes
    ----------
    ctx_id:
        unique id of the context (0 - the root context).
    document:
        fragment for work in the context (the whole document for the root context).
    split:
        the split whose subtask the context is (``None`` - the root context).
    parent:
        the id of the parent context (``None`` for the root context).
    children:
        the ids of the child contexts (sublanes), in the order the sublanes were opened.
    """

    ctx_id: ContextId
    document: DocumentState
    split: ModuleId | None
    parent: ContextId | None = None
    children: list[ContextId] = field(default_factory=list)


class ContextTree:
    """
    The tree of processing contexts of a run: the structure the plan resolves the run in.

    The root context (id 0) covers the whole document. When a split task finishes, one child context (a sublane) is opened per subtask.

    The tree keeps the context structure and the per-context document states (who runs where and with what status is the plan state):

    - :meth:`ancestor_with_split` - the context node a blocker of another context is settled in;
    - :meth:`is_ancestor` - skip marks propagate down the context lineage.
    """

    def __init__(self, document: DocumentState) -> None:
        self._nodes: dict[ContextId, ContextNode] = {
            self.root(): ContextNode(ctx_id=self.root(), document=document, split=None)
        }

    # ---- structure ----

    @classmethod
    def root(cls) -> ContextId:
        """
        The id of the root context (the whole document).
        """
        return 0

    def contexts(self) -> tuple[ContextId, ...]:
        """
        All context ids, in creation order (the root first).
        """
        return tuple(self._nodes)

    def node(self, ctx_id: ContextId) -> ContextNode:
        """
        The context node with the given id.
        """
        return self._nodes[ctx_id]

    def children(self, ctx_id: ContextId) -> tuple[ContextId, ...]:
        """
        The sublane context ids of the context, in subtask order.
        """
        return tuple(self._nodes[ctx_id].children)

    def open_sublane(self, parent: ContextId, split: ModuleId, document: DocumentState) -> int:
        """
        Open a child context (a sublane) of ``parent`` for one subtask of ``split``.
        """
        node = ContextNode(ctx_id=len(self._nodes), split=split, parent=parent, document=document)
        self._nodes[node.ctx_id] = node
        self._nodes[parent].children.append(node.ctx_id)
        return node.ctx_id

    # ---- lookup ----

    def is_ancestor(self, ancestor_id: ContextId, ctx_id: ContextId) -> bool:
        """
        Whether ``ancestor_id`` is ``ctx_id`` itself or one of its ancestors.
        """
        node = self._nodes[ctx_id]
        while node is not None:
            if node.ctx_id == ancestor_id:
                return True
            node = self._nodes[node.parent] if node.parent is not None else None
        return False

    def ancestor_with_split(self, ctx_id: ContextId, split: ModuleId | None) -> ContextId:
        """
        The context node (``ctx_id`` itself or an ancestor) whose split equals ``split``.
        """
        node = self._nodes[ctx_id]
        while node is not None:
            if node.split == split:
                return node.ctx_id
            node = self._nodes[node.parent] if node.parent is not None else None
        raise ConfigError(f"Module context `{split}` not found above context node {ctx_id}")
