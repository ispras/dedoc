"""
Data blob references and the shared-memory operations they carry.

A :class:`BlobRef` is the single point of access to a data blob stored in a shared-memor segment:
- a producer task creates the blob (:meth:`BlobRef.create`),
- any worker process can read the data by the blob id (:meth:`BlobRef.materialize`),
- the engine releases the segment when the blob is no longer needed (:meth:`BlobRef.release`).

The platforms differ in how a named segment is kept alive:
- on POSIX it survives until ``shm_unlink`` (``close()`` only drops this process's mapping)
- on Windows it dies with its last handle (``unlink()`` is a no-op there).

So a blob created by a process pool worker has its section handle duplicated into the engine process (the worker's parent) and
the worker closes its own handle right away:
the engine owns the segment from creation on and frees it by closing that handle.
A blob created by the engine's own thread pool is kept mapped there (:data:`_keepers`) until release.
"""
from __future__ import annotations

import logging
import os
import uuid
from dataclasses import dataclass
from multiprocessing import Pipe, shared_memory
from multiprocessing.connection import Connection

import numpy as np

logger = logging.getLogger(__name__)

NodeId = str
BlobId = str

_ON_WINDOWS = os.name == "nt"

#: Windows only: the open mappings that keep the segments created by this process alive
_keepers: dict[BlobId, shared_memory.SharedMemory] = {}
#: Windows only, engine process: the section handles of the blobs the workers transferred to it
_owned_handles: dict[BlobId, int] = {}
#: a process pool worker only: the pipe the handles of the transferred blobs are reported on
_worker_blob_pipe: Connection | None = None
#: the engine process only: the other end of that pipe, drained when a blob is released
_engine_blob_pipe: Connection | None = None


def create_blob_report_pipe() -> tuple[Connection | None, Connection | None]:
    """
    - On Windows: the ``(recv, send)`` ends of the pipe the process pool workers report the transferred blob handles on;
    - On POSIX: ``(None, None)``.
    """
    if not _ON_WINDOWS:
        return None, None
    return Pipe(duplex=False)


def set_worker_blob_pipe(pipe: Connection | None) -> None:
    """
    The process pool initializer: workers report the handles of the blobs they transfer to the engine on this pipe (``None`` where there is no transfer).
    """
    global _worker_blob_pipe
    _worker_blob_pipe = pipe


def set_engine_blob_pipe(pipe: Connection | None) -> None:
    """
    The engine process: the other end of the worker report pipe (``None`` clears it, e.g. on pool shutdown).
    """
    global _engine_blob_pipe
    _engine_blob_pipe = pipe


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
        if _ON_WINDOWS and _worker_blob_pipe is not None:
            # a process pool worker: transfer the section ownership to the engine process,
            # this process keeps nothing (the segment does not depend on it anymore)
            try:
                _create_and_transfer(data, blob_id)
                return cls(blob_id=blob_id, shape=tuple(data.shape), dtype=data.dtype.name)
            except OSError as exc:
                # the transfer failed (e.g. OpenProcess is denied by policy): keep the segment here
                logger.warning("blob %s: handle transfer to the engine process failed (%s), keeping the segment in this process", blob_id, exc)
                blob_id = uuid.uuid4().hex  # a failed attempt may have left a section the engine owns: use a fresh id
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
        if _ON_WINDOWS:
            # Windows: the segment dies with its last mapping, so the creating process keeps it mapped until :meth:`release`
            _keepers[blob_id] = shm
        else:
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
        Release the blob from shared memory; a no-op if it is already gone.

        On Windows the engine owns the transferred blobs by their section handle:
        releasing closes the handle (the last one) and the segment dies.
        A blob created by the engine's own thread pool is kept mapped there and releasing closes that mapping.
        A blob whose creating process kept it without a successful transfer lives on until that process exits.
        """
        if _ON_WINDOWS:
            handle = _owned_handles.pop(self.blob_id, None)
            if handle is None:
                _adopt_worker_handles()  # the worker may have reported the handle after the last adoption
                handle = _owned_handles.pop(self.blob_id, None)
            if handle is not None:
                _kernel32.CloseHandle(handle)
                return
            keeper = _keepers.pop(self.blob_id, None)
            if keeper is None:
                return  # created in another process without a transfer: freed when that process exits
            keeper.close()
            return
        try:
            shm = shared_memory.SharedMemory(name=self.shm_name(self.blob_id))
        except FileNotFoundError:
            logger.warning("blob %s is not in shared memory (already released?)", self.blob_id)
            return
        try:
            shm.unlink()
        finally:
            shm.close()


# ---- Windows only: the section handle transfer to the engine process ----

if _ON_WINDOWS:
    import ctypes
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _INVALID_HANDLE_VALUE = -1  # the CreateFileMapping hFile of a pagefile-backed section
    _CURRENT_PROCESS = -1  # the GetCurrentProcess() pseudo-handle (the DuplicateHandle source)
    _PAGE_READWRITE = 0x04
    _FILE_MAP_WRITE = 0x0002
    _PROCESS_DUP_HANDLE = 0x0040
    _DUPLICATE_SAME_ACCESS = 0x02

    _kernel32.CreateFileMappingW.restype = wintypes.HANDLE
    _kernel32.CreateFileMappingW.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.LPCWSTR]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.DuplicateHandle.restype = wintypes.BOOL
    _kernel32.DuplicateHandle.argtypes = [
        wintypes.HANDLE, wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.HANDLE), wintypes.DWORD, wintypes.BOOL, wintypes.DWORD,
    ]
    _kernel32.MapViewOfFile.restype = wintypes.LPVOID
    _kernel32.MapViewOfFile.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_size_t]
    _kernel32.UnmapViewOfFile.restype = wintypes.BOOL
    _kernel32.UnmapViewOfFile.argtypes = [wintypes.LPVOID]
    _kernel32.CloseHandle.restype = wintypes.BOOL
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def _adopt_worker_handles() -> None:
    """
    Code for the engine process (orchestrator): take the section handles the process pool workers reported
    (they are sent before their tasks finish, so by the time a blob is released the report is already in the pipe).
    """
    if _engine_blob_pipe is None:
        return
    try:
        while _engine_blob_pipe.poll(0):
            blob_id, handle = _engine_blob_pipe.recv()
            _owned_handles[blob_id] = handle
    except (OSError, EOFError):
        pass  # the pipe is closed or broken: the handles not adopted yet die with this process


def _create_and_transfer(data: np.ndarray, blob_id: str) -> None:
    """
    Create the section, transfer its ownership to the engine process and write the data.

    The section handle is duplicated into the engine process (this process's parent) before
    this process closes its own handle, so from then on the segment lives independently of this process.
    The transferred handle is reported to the engine over the pool pipe:
    the send is synchronous, so it reaches the engine before the task result does.
    """
    if _worker_blob_pipe is None:
        return

    size = data.nbytes
    contiguous = np.ascontiguousarray(data)
    h_map = _kernel32.CreateFileMappingW(_INVALID_HANDLE_VALUE, None, _PAGE_READWRITE, (size >> 32) & 0xFFFFFFFF, size & 0xFFFFFFFF, BlobRef.shm_name(blob_id))
    if not h_map:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        h_parent = _kernel32.OpenProcess(_PROCESS_DUP_HANDLE, False, os.getppid())
        if not h_parent:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            dup = wintypes.HANDLE()
            if not _kernel32.DuplicateHandle(_CURRENT_PROCESS, h_map, h_parent, ctypes.byref(dup), 0, False, _DUPLICATE_SAME_ACCESS):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            _kernel32.CloseHandle(h_parent)

        p_buf = _kernel32.MapViewOfFile(h_map, _FILE_MAP_WRITE, 0, 0, size)
        if not p_buf:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            ctypes.memmove(p_buf, contiguous.ctypes.data, size)
        finally:
            _kernel32.UnmapViewOfFile(p_buf)
    finally:
        _kernel32.CloseHandle(h_map)
    # shortcut: if the report fails (the engine pipe is broken), the duplicated handle is
    # orphaned and its segment lives until the engine exits; upgrade with an ack round-trip if it ever matters
    _worker_blob_pipe.send((blob_id, dup.value))
