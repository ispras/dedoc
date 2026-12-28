from __future__ import annotations

import os
import threading
from concurrent.futures import Executor, Future, ProcessPoolExecutor, ThreadPoolExecutor
from multiprocessing.connection import Connection
from types import TracebackType
from typing import TYPE_CHECKING

from dedoc_future.abstract import AbstractProcessor, ExecMode, Resource
from dedoc_future.abstract import blob_ref
from dedoc_future.abstract.modules import SimpleModule, TaskModule
from dedoc_future.abstract.processor import ResourceProfile
from dedoc_future.configs import DeployConfig

if TYPE_CHECKING:
    from dedoc_future.execution.task import Task

_proc_initializer: ProcessorInitializer | None = None


def _init_process(config: dict, blob_pipe: Connection | None) -> None:
    global _proc_initializer
    _proc_initializer = ProcessorInitializer(config)
    # the worker reports the blob handles it transfers to the engine over this pipe (None where there is no transfer)
    blob_ref.set_worker_blob_pipe(blob_pipe)


def _run_in_process(module: TaskModule, data, params):  # noqa
    if _proc_initializer is None:
        raise RuntimeError("ProcessorInitializer not initialized in worker")
    return _proc_initializer.run_module(module, data, params)


class ProcessorInitializer:
    """
    TODO handle too big cache
    """

    def __init__(self, config: dict) -> None:
        self._config = config
        self._cache: dict[str, AbstractProcessor] = {}  # module name -> its processor
        self._lock = threading.Lock()  # for ThreadPoolExecutor only

    def run_module(self, module: TaskModule, data, params):  # noqa
        if not isinstance(module, SimpleModule):
            return module.run(data, params)

        processor = self._cache.get(module.name)
        if processor is None:
            with self._lock:
                processor = self._cache.get(module.name)
                if processor is None:
                    cfg = type(module).deploy_schema().model_validate(self._config.get(module.name, {}))
                    processor = module.processor_type().get(cfg)
                    self._cache[module.name] = processor

        module.set_processor(processor)
        return module.run(data, params)


class WorkerPools:
    """
    Worker pools for executing tasks.

    A pool is chosen by the task :class:`~dedoc_future.abstract.processor.ResourceProfile`:

    - CPU tasks with ``ExecMode.PROCESS`` run in a thread pool, because the task spawns its own OS process and the GIL is released while waiting for it;
    - CPU and GPU tasks with ``ExecMode.THREAD`` run in a process pool, so that several such tasks achieve real CPU parallelism past the GIL.
    """

    def __init__(self, deploy_config: DeployConfig, cpu_workers: int | None = None, gpu_workers: int = 1) -> None:
        """
        TODO: work with GPU
        """
        cpu_workers = cpu_workers or max(1, (os.cpu_count() or 1) - 1)
        config = deploy_config.model_dump()

        # on windows the process pool workers report the blob section handles they transfer to the engine over this pipe
        # on other platforms there is no transfer and the pipe does not exist (both ends are None)
        self._blob_pipe_recv, self._blob_pipe_send = blob_ref.create_blob_report_pipe()
        blob_ref.set_engine_blob_pipe(self._blob_pipe_recv)

        self._pools: dict[str, Executor] = dict()
        self._pools[self._key(ResourceProfile(resource=Resource.GPU))] = ProcessPoolExecutor(
            max_workers=gpu_workers, initializer=_init_process, initargs=(config, self._blob_pipe_send)
        )
        self._pools[self._key(ResourceProfile(concurrency=ExecMode.PROCESS))] = ThreadPoolExecutor(max_workers=cpu_workers)
        self._pools[self._key(ResourceProfile())] = ProcessPoolExecutor(
            max_workers=cpu_workers, initializer=_init_process, initargs=(config, self._blob_pipe_send)
        )
        self._thread_initializer = ProcessorInitializer(config)

    def pool_for(self, profile: ResourceProfile) -> Executor:
        pool = self._pools[self._key(profile)]
        return pool

    def submit(self, task: Task) -> Future:
        pool = self.pool_for(task.module.resource_profile())
        run_func = self._thread_initializer.run_module if isinstance(pool, ThreadPoolExecutor) else _run_in_process
        return pool.submit(run_func, task.module, task.data, task.params)

    def _key(self, profile: ResourceProfile) -> str:
        if profile.resource == Resource.GPU:
            return Resource.GPU.value
        return f"{Resource.CPU}_{profile.concurrency}"

    def shutdown(self, wait: bool = True) -> None:
        pools = list(self._pools.values())
        self._pools.clear()
        for pool in pools:
            pool.shutdown(wait=wait)

        # the workers are gone: the blob handle report pipe is not needed anymore
        blob_ref.set_engine_blob_pipe(None)
        if self._blob_pipe_recv is not None:
            self._blob_pipe_recv.close()
        if self._blob_pipe_send is not None:
            self._blob_pipe_send.close()

    def __enter__(self) -> WorkerPools:
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None) -> None:
        self.shutdown(wait=True)
