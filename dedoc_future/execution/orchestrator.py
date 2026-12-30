from __future__ import annotations

import logging
from concurrent.futures import FIRST_COMPLETED, Future, wait
from dataclasses import dataclass
from typing import Any, Mapping, TYPE_CHECKING

from tdm import TalismanDocument

from dedoc_future.abstract import ProcessingStatus
from dedoc_future.errors.config import ConfigError
from dedoc_future.execution.blob_registry import BlobRegistry
from dedoc_future.execution.document_state import DocumentState
from dedoc_future.execution.worker_pools import WorkerPools

if TYPE_CHECKING:
    from dedoc_future.configs.runtime import RuntimeConfig
    from dedoc_future.execution.runtime_plan import RuntimePlan
    from dedoc_future.execution.system_config import SystemConfig
    from dedoc_future.execution.task import Task

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ProcessingResult:
    """
    The result of a document processing run.
    """
    doc: TalismanDocument
    status: ProcessingStatus
    error: str | None = None


class Orchestrator:
    """
    Runs the tasks of a document processing run and stores their results.

    The per-run dynamic plan (see :class:`~dedoc_future.execution.runtime_plan.RuntimePlan`, built by :meth:`SystemConfig.bind`)
    keeps the processing state and decides which task modules are ready to launch;
    the orchestrator dispatches the ready tasks to the worker pools and feeds the finished task results back to the plan,
    which merges them into the run's per-context document states (a root state for the whole document, a sublane state per subtask);
    the orchestrator also keeps the run-scoped blob bookkeeping.

    The per-subtask results live in the sublane states, opened by a split result; the parent document is updated by the merge result only.

    On the first task failure the run is aborted (in-flight tasks are cancelled).

    A single orchestrator can be shared between threads: the run state (the plan, the blob registry, the in-flight tasks)
    is local to each :meth:`run` call; the shared parts (the system config, the worker pools) are read-only during a run.
    """

    def __init__(self, system_config: SystemConfig, workers: WorkerPools, max_concurrent_sublanes: int | None = None) -> None:
        """
        :param max_concurrent_sublanes: the sublane limit of the runs (``None`` - twice the worker count).
        """
        self._system_config = system_config
        self._workers = workers
        # the default limit: the sublane chains are sequential (each task is blocked by the previous one), so it bounds
        # the in-flight tasks; twice the worker count keeps the pools busy with headroom for the transitions
        self._sublane_limit = max_concurrent_sublanes if max_concurrent_sublanes is not None else 2 * self._workers.cpu_workers

    def run(self, document: TalismanDocument, runtime_params: Mapping[str, Any] | RuntimeConfig, *, strict_run: bool = True) -> ProcessingResult:
        plan = self._system_config.bind(DocumentState(document), runtime_params, strict_run=strict_run, max_concurrent_sublanes=self._sublane_limit)
        blobs = BlobRegistry()
        inflight: dict[Future, Task] = {}

        try:
            while True:
                for task in plan.ready():
                    blobs.acquire(task.data)
                    future = self._workers.submit(task)
                    inflight[future] = task
                if not inflight:
                    if plan.complete:
                        break
                    raise ConfigError("Execution deadlocked: no ready modules and no running tasks")
                done, _ = wait(list(inflight), return_when=FIRST_COMPLETED)
                for future in done:
                    self._on_completed(plan, blobs, inflight, future)
            return ProcessingResult(doc=plan.result, status=ProcessingStatus.OK)
        except Exception as exc:
            self._abort(inflight)
            logger.exception("Processing failed", exc_info=exc)
            return ProcessingResult(doc=plan.result, status=ProcessingStatus.FAILED, error=str(exc))
        finally:
            blobs.shutdown()

    def _on_completed(self, plan: RuntimePlan, blobs: BlobRegistry, inflight: dict[Future, Task], future: Future) -> None:
        task = inflight.pop(future)
        result = future.result()  # raises on task failure, the run is then aborted
        added, removed = plan.on_result(task, result)

        blobs.release(task.data)  # the task is done with the blobs of its input
        blobs.register(added)  # the blobs the result introduced (refcount 1)
        blobs.drop(removed)  # the document does not reference the removed nodes anymore

    def _abort(self, inflight: dict[Future, Task]) -> None:
        for future in list(inflight):
            future.cancel()
        inflight.clear()
