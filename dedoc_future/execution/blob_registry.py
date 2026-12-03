"""
Run-scoped bookkeeping of shared-memory blobs (main process).

The blobs themselves and all operations on them live in
:class:`~dedoc_future.abstract.blob_ref.BlobRef` (created, read and released in
any worker process). The orchestrator keeps a run-scoped :class:`BlobRegistry`
in the main process: it books the blobs reported by finished tasks
(:meth:`BlobRegistry.register`) and releases them when a task reports them as
consumed, or at the end of the run (:meth:`BlobRegistry.shutdown`).
"""
from dedoc_future.abstract.blob_ref import BlobId, BlobRef


class BlobRegistry:
    """
    A run-scoped registry of shared-memory blobs (main process).

    Books the blobs reported by the finished tasks (:meth:`register`), releases them
    when a task reports them as consumed (:meth:`release`) and releases the rest
    at the end of the run (:meth:`shutdown`).
    """

    def __init__(self) -> None:
        self._refs: dict[BlobId, BlobRef] = {}

    def register(self, blobs: dict[BlobId, BlobRef]) -> None:
        """Book the blobs created by a task."""
        for blob_id, ref in blobs.items():
            if blob_id in self._refs:
                raise ValueError(f"blob already registered: {blob_id}")
            self._refs[blob_id] = ref

    def release(self, blob_id: BlobId) -> None:
        """Release (unlink) the blob; a no-op if it is not registered."""
        ref = self._refs.pop(blob_id, None)
        if ref is not None:
            ref.release()

    def shutdown(self) -> None:
        """Release all the blobs not released yet."""
        for ref in self._refs.values():
            ref.release()
        self._refs.clear()
