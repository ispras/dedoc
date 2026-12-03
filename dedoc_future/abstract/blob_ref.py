"""
Data blob references and the shared-memory operations they carry.

A :class:`BlobRef` is the single point of access to a data blob stored in a POSIX
shared-memory segment: a producer task creates the blob (:meth:`BlobRef.create`),
any worker process can read the data by the blob id (:meth:`BlobRef.materialize`),
and the last consumer releases the segment (:meth:`BlobRef.release`).
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from multiprocessing import shared_memory

import numpy as np

logger = logging.getLogger(__name__)

NodeId = str
BlobId = str


@dataclass(frozen=True)
class BlobRef:
    """
    A reference to a data blob (e.g. a rendered page image) stored in shared memory.

    The blob is created by a processor task (:meth:`create`) and can be read from
    any worker process by its :attr:`blob_id` (:meth:`materialize`); the segment name
    is a function of the id, so no extra lookup is needed between processes.
    """
    blob_id: BlobId
    shape: tuple[int, ...]
    dtype: str

    @staticmethod
    def shm_name(blob_id: BlobId) -> str:
        """
        The shared-memory segment name of the blob (the convention all processes follow).

        Shared-memory segment names are limited in length on some platforms (31 chars on macOS),
        so the name uses the first 16 hex chars of the id: 64 bits, collisions are negligible.
        """
        return f"dedoc_{blob_id[:16]}"

    @classmethod
    def create(cls, data: np.ndarray) -> BlobRef:
        """
        Create a shared-memory blob with a copy of ``data`` and return its reference.

        :param data: the array to store (any shape and dtype, e.g. a BGR page image).
        """
        blob_id = uuid.uuid4().hex
        shm = shared_memory.SharedMemory(name=cls.shm_name(blob_id), create=True, size=data.nbytes)
        try:
            np.ndarray(data.shape, dtype=data.dtype, buffer=shm.buf)[:] = data
        except BaseException:
            shm.close()
            try:
                shm.unlink()
            except FileNotFoundError:
                pass
            raise
        shm.close()
        return cls(blob_id=blob_id, shape=tuple(data.shape), dtype=data.dtype.name)

    def materialize(self) -> np.ndarray:
        """
        A read-only copy of the blob data.

        The segment is closed right away, so the returned array is a regular (owned) buffer:
        a view over the segment memory would dangle after ``close()`` (the mapping is gone) and crash on the first read.
        """
        try:
            shm = shared_memory.SharedMemory(name=self.shm_name(self.blob_id))
        except FileNotFoundError as exc:
            raise FileNotFoundError(f"shared memory blob not found: {self.blob_id}") from exc
        try:
            array = np.ndarray(self.shape, dtype=self.dtype, buffer=shm.buf).copy()
        finally:
            shm.close()
        array.setflags(write=False)
        return array

    def release(self) -> None:
        """
        Release (unlink) the blob from shared memory; a no-op if it is already gone.
        """
        try:
            shm = shared_memory.SharedMemory(name=self.shm_name(self.blob_id))
        except FileNotFoundError:
            logger.warning("blob %s is not in shared memory (already released?)", self.blob_id)
            return
        try:
            shm.unlink()
        finally:
            shm.close()
