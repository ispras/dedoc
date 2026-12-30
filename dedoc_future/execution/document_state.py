from __future__ import annotations

import logging
import threading

from tdm import TalismanDocument
from tdm.abstract.datamodel import AbstractNode, AbstractNodeLink

from dedoc_future.abstract.blob_ref import NodeId

logger = logging.getLogger(__name__)


class DocumentState:
    """
    The state of a document (fragment) being processed.
    """

    def __init__(self, doc: TalismanDocument) -> None:
        self._doc = doc
        self._lock = threading.RLock()

    @property
    def doc(self) -> TalismanDocument:
        with self._lock:
            return self._doc

    def apply(
        self, input_doc: TalismanDocument, scope: frozenset[NodeId], result_doc: TalismanDocument, *, merge: bool = False,
    ) -> tuple[list[AbstractNode], list[AbstractNode]]:
        """
        Merge a task result into the shared document.

        The result document is diffed against the fragment the task was given (:data:`input_doc`):
        a task may change or remove only the nodes of its own scope and may add new nodes.
        Node links are diffed the same way.
        Removed nodes are removed with cascade: the links that depend on them are dropped as well.

        A merge (``merge=True``) is the union of the subtask documents: it may update only the nodes
        of its subtasks, must not drop any of them, and never removes the context nodes the
        subtasks do not own (added to the context after the split).

        :param input_doc: the diff base (the fragment the task was given).
        :param scope: ids of the nodes the task was given (for a merge: the subtask nodes).
        :param result_doc: the document the task returned.
        :param merge: the result is a merge of subtask documents (union removal semantics).
        :return: the ``(added, removed)`` nodes the result applied to the shared document.
        """
        with self._lock:
            doc = self._doc
            updated, added, removed = self._delta(input_doc, result_doc)

            # the container is built from the shared document, yet a node may have been removed by another task in the meantime:
            # only shared nodes may be put back and a task may remove only the nodes of its own scope
            global_ids = set(doc.id2node)
            updated = [node for node in updated if node.id in global_ids]
            if merge:
                # a merge is the union of the subtask documents: dropping one of its nodes is a bug,
                # and the context nodes the subtasks do not own must survive the merge
                dropped = removed & scope
                if dropped:
                    raise ValueError(f"Merge dropped shared nodes: {dropped}")
                removed = set()
            else:
                removed &= global_ids & scope

            foreign = {node.id for node in updated} - scope
            if foreign:
                raise ValueError(f"Task touched nodes outside its scope: {foreign}")

            if removed:
                doc = doc.without_nodes(list(removed), cascade=True)

            to_put = updated + added
            if to_put:
                doc = doc.with_nodes(to_put)

            # the nodes that may be referenced by the links applied below
            present = (set(doc.id2node) - set(removed)) | {node.id for node in added}

            # the links the task saw and dropped are dropped as well
            result_link_ids = {link.id for link in self._all_links(result_doc)}
            container_link_ids = {link.id for link in self._all_links(input_doc) if self._link_within(link, scope)}
            links_to_drop = [link for link in self._all_links(doc) if link.id in container_link_ids and link.id not in result_link_ids]
            if links_to_drop:
                doc = doc.without_node_links(links_to_drop)

            # the structure of the result is applied only among the nodes present in the
            # shared document, so nodes that disappeared in the meantime are ignored
            structure = self._extract_structure(result_doc, present)
            if structure:
                doc = doc.with_structure(structure, update=True, force=True)

            links = [link for link in self._all_links(result_doc) if self._link_within(link, present)]
            if links:
                doc = doc.with_node_links(links, update=True)

            self._doc = doc

            return added, [input_doc.get_node(node_id) for node_id in sorted(removed)]

    # ---- internals ----

    @staticmethod
    def _delta(container: TalismanDocument, result: TalismanDocument) -> tuple[list[AbstractNode], list[AbstractNode], set[NodeId]]:
        """
        The delta of the result relative to the fragment the task was given.

        Nodes are compared by value: tdm restores node objects separately in every
        document instance, so object identity would mark every node as changed.

        tdm re-materializes the whole node map on every ``id2node`` access,
        so the maps are bound once (indexing per node would be O(n^2)).
        """
        old_nodes = container.id2node
        new_nodes = result.id2node
        old_ids, new_ids = set(old_nodes), set(new_nodes)
        updated = [new_nodes[i] for i in old_ids & new_ids if not DocumentState._same(old_nodes[i], new_nodes[i])]
        removed = old_ids - new_ids
        added = [new_nodes[i] for i in new_ids - old_ids]
        return updated, added, removed

    @staticmethod
    def _same(old: AbstractNode, new: AbstractNode) -> bool:
        """Value equality that survives markup with array data (numpy ``==`` raises)."""
        if old is new:
            return True
        try:
            return old == new
        except (ValueError, TypeError):
            return False  # treat as changed; the re-put is harmless

    @staticmethod
    def _all_links(doc: TalismanDocument) -> list[AbstractNodeLink]:
        out: list[AbstractNodeLink] = []
        for links_of_type in doc.node_links.values():
            out.extend(links_of_type)
        return out

    @staticmethod
    def _link_within(link: AbstractNodeLink, ids: set[NodeId]) -> bool:
        return link.source.node.id in ids and link.target.node.id in ids

    @staticmethod
    def _extract_structure(result: TalismanDocument, ids: set[NodeId]) -> dict[AbstractNode, list[AbstractNode]]:
        """
        Parent->children edges of the result document, restricted to the nodes present
        in the shared document, so edges to/from nodes that disappeared in the meantime
        are not applied.
        """
        structure: dict[AbstractNode, list[AbstractNode]] = {}
        nodes = result.id2node  # bound once: every access re-materializes the whole map
        ids = ids & set(nodes)
        for node_id in ids:
            node = nodes[node_id]
            children = [child for child in result.child_nodes(node) if child.id in ids]
            if children:
                structure[node] = children
        return structure
