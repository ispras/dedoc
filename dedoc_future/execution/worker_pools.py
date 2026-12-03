from __future__ import annotations

import os
import threading
from concurrent.futures import Executor, ProcessPoolExecutor, ThreadPoolExecutor
from types import TracebackType

from dedoc_future.abstract import ExecMode, Resource
from dedoc_future.abstract.processor import ResourceProfile


class WorkerPools:
    """
    Worker pools for executing tasks.

    A pool is chosen by the task :class:`~dedoc_future.abstract.processor.ResourceProfile`:

    - GPU tasks run in a thread pool (GPU work is serialized);
    - CPU tasks with ``ExecMode.PROCESS`` run in a thread pool, because the task spawns
      its own OS process and the GIL is released while waiting for it;
    - CPU tasks with ``ExecMode.THREAD`` run in a process pool, so that several such
      tasks achieve real CPU parallelism past the GIL.
      With ``use_process_pool=False`` (e.g. in tests) they run in a thread pool instead.
    """

    def __init__(self, cpu_workers: int | None = None, gpu_workers: int = 1, *, use_process_pool: bool = True) -> None:
        self._cpu_workers = cpu_workers or max(1, (os.cpu_count() or 1) - 1)
        self._gpu_workers = gpu_workers
        self._use_process_pool = use_process_pool
        self._pools: dict[str, Executor] = {}
        self._lock = threading.Lock()

    def pool_for(self, profile: ResourceProfile) -> Executor:
        key = self._key(profile)
        with self._lock:
            pool = self._pools.get(key)
            if pool is None:
                pool = self._create(profile)
                self._pools[key] = pool
            return pool

    def _key(self, profile: ResourceProfile) -> str:
        if profile.resource == Resource.GPU:
            return Resource.GPU
        return f"{Resource.CPU}_{profile.concurrency}_{self._use_process_pool}"

    def _create(self, profile: ResourceProfile) -> Executor:
        if profile.resource == Resource.GPU:
            pool_type, workers = ThreadPoolExecutor, self._gpu_workers
        elif profile.concurrency == ExecMode.PROCESS:
            pool_type, workers = ThreadPoolExecutor, self._cpu_workers
        elif self._use_process_pool:
            pool_type, workers = ProcessPoolExecutor, self._cpu_workers
        else:
            pool_type, workers = ThreadPoolExecutor, self._cpu_workers

        if pool_type is ThreadPoolExecutor:
            return pool_type(max_workers=workers, thread_name_prefix=str(profile.resource))
        return pool_type(max_workers=workers)

    def shutdown(self, wait: bool = True) -> None:
        with self._lock:
            pools = list(self._pools.values())
            self._pools.clear()
        for pool in pools:
            pool.shutdown(wait=wait)

    def __enter__(self) -> WorkerPools:
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None) -> None:
        self.shutdown(wait=True)
