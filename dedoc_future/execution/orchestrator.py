from __future__ import annotations

import logging
from concurrent.futures import FIRST_COMPLETED, Future, wait
from dataclasses import dataclass
from typing import Any, Mapping, TYPE_CHECKING

from tdm import TalismanDocument

from dedoc_future.abstract import ProcessingStatus
from dedoc_future.abstract.processor import ProcessorResult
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
    """

    def __init__(self, system_config: SystemConfig, workers: WorkerPools) -> None:
        self._system_config = system_config
        self._workers = workers
        self._inflight: dict[Future, Task] = {}

    def run(self, document: TalismanDocument, runtime_params: Mapping[str, Any] | RuntimeConfig, *, strict_run: bool = True) -> ProcessingResult:
        plan = self._system_config.bind(DocumentState(document), runtime_params, strict_run=strict_run)
        blobs = BlobRegistry()
        self._inflight = {}

        try:
            while True:
                for task in plan.ready():
                    future = self._workers.pool_for(task.module.resource_profile()).submit(task.module.run, task.data, task.params)
                    self._inflight[future] = task
                if not self._inflight:
                    if plan.complete:
                        break
                    raise ConfigError("Execution deadlocked: no ready modules and no running tasks")
                done, _ = wait(list(self._inflight), return_when=FIRST_COMPLETED)
                for future in done:
                    self._on_completed(plan, blobs, future)
            return ProcessingResult(doc=plan.result, status=ProcessingStatus.OK)
        except Exception as exc:
            self._abort()
            logger.exception("Processing failed", exc_info=exc)
            return ProcessingResult(doc=plan.result, status=ProcessingStatus.FAILED, error=str(exc))
        finally:
            blobs.shutdown()

    def _on_completed(self, plan: RuntimePlan, blobs: BlobRegistry, future: Future) -> None:
        task = self._inflight.pop(future)
        result = future.result()  # raises on task failure, the run is then aborted
        plan.on_result(task, result)

        if isinstance(result, ProcessorResult):
            if result.new_blobs:
                blobs.register(result.new_blobs)
            for blob_id in result.consumed_blobs:
                blobs.release(blob_id)

    def _abort(self) -> None:
        for future in list(self._inflight):
            future.cancel()
        self._inflight.clear()
