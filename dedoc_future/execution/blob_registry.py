"""
Run-scoped reference counting of shared-memory blobs (main process).

The blobs themselves and all operations on them live in
:class:`~dedoc_future.abstract.blob_ref.BlobRef` (created and read in any worker process).
The orchestrator keeps a run-scoped :class:`BlobRegistry` in the main process and keeps
the counters balanced by the node changes the tasks make:

- a blob is registered with refcount 1 when a task result introduces its node (:meth:`register`);
- every task pins the blobs of its input while it runs (:meth:`acquire`) and unpins them when it completes (:meth:`release`);
- a node removed from the document unpins the blob it referenced (:meth:`drop`).

The blob is released from shared memory when its counter reaches 0; the rest are released at the end of the run (:meth:`shutdown`).
Blobs that were not introduced by a task result (the input document of the run) are not owned by the engine.
"""
from __future__ import annotations

from typing import Iterable, Iterator

from tdm import TalismanDocument
from tdm.abstract.datamodel import AbstractNode

from dedoc_future.abstract.blob_ref import BlobId, BlobRef
from dedoc_future.datamodel.nodes.image_blob_ref import ImageBlobRefNode


def _blob_nodes(data: TalismanDocument | tuple[TalismanDocument, ...]) -> Iterator[ImageBlobRefNode]:
    """The image blob nodes of a task input (a document, or the sublane documents of a merge)."""
    for doc in data if isinstance(data, tuple) else (data,):
        yield from doc.get_nodes(ImageBlobRefNode)


class BlobRegistry:
    """
    A run-scoped registry of shared-memory blobs with reference counters (main process).

    See the module docstring for the counting scheme; the counters are only touched
    from the orchestrator's run loop (a single thread).
    """

    def __init__(self) -> None:
        self._refs: dict[BlobId, BlobRef] = {}
        self._counts: dict[BlobId, int] = {}

    def refcount(self, blob_id: BlobId) -> int:
        """
        The current reference count of a registered blob (0 when it is not registered).
        """
        return self._counts.get(blob_id, 0)

    def acquire(self, data: TalismanDocument | tuple[TalismanDocument, ...]) -> None:
        """
        Pin the blobs of a task input before the task is submitted: they must survive while the task runs.
        Blobs the engine does not own are ignored.
        """
        for node in _blob_nodes(data):
            if node.content in self._refs:
                self._counts[node.content] += 1

    def release(self, data: TalismanDocument | tuple[TalismanDocument, ...]) -> None:
        """
        Unpin the blobs of a task input when the task completes (the task is done with them).
        """
        for node in _blob_nodes(data):
            self._unpin(node.content)

    def register(self, nodes: Iterable[AbstractNode]) -> None:
        """
        Register the blobs introduced by a task result (the nodes the result added):
        - a new blob starts with refcount 1 (the document references it);
        - a blob that is already registered is left as is (its reference moved between documents).
        """
        for node in nodes:
            if isinstance(node, ImageBlobRefNode) and node.content not in self._refs:
                ref = node.blob_ref
                self._refs[ref.blob_id] = ref
                self._counts[ref.blob_id] = 1

    def drop(self, nodes: Iterable[AbstractNode]) -> None:
        """
        Unpin the blobs of the nodes removed from the document (the document does not reference them anymore).
        """
        for node in nodes:
            if isinstance(node, ImageBlobRefNode):
                self._unpin(node.content)

    def shutdown(self) -> None:
        """Release all the blobs not released yet."""
        for ref in self._refs.values():
            ref.release()
        self._refs.clear()
        self._counts.clear()

    # ---- internals ----

    def _unpin(self, blob_id: BlobId) -> None:
        count = self._counts.get(blob_id)
        if count is None:  # not owned by the engine
            return
        count -= 1
        if count > 0:
            self._counts[blob_id] = count
            return
        del self._counts[blob_id]
        self._refs.pop(blob_id).release()
