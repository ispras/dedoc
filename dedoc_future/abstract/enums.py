from enum import Enum


class Resource(str, Enum):
    """
    Resource that processor needs for a faster work.

    Attributes
    ----------
    CPU:
        processor runs on CPU (cannot be accelerated on GPU).
    GPU:
        processor runs on GPU.
    """
    CPU = "cpu"
    GPU = "gpu"


class ExecMode(str, Enum):
    """
    How a task achieves parallelism on its own - this characterizes the *task*, not the orchestrator.

    Attributes
    ----------
    PROCESS:
        the task spawns its own OS process (e.g. Tesseract OCR, Java tabby); no extra wrapper needed,
        a thread worker is enough because the real work runs in the child process (GIL is released).
    THREAD:
        the task cannot spawn its own process; on its own it runs at most in a thread. To get real
        CPU parallelism (past the GIL) the orchestrator hosts such a task inside a persistent CPU process worker.
    """
    PROCESS = "process"
    THREAD = "thread"


class TaskStatus(str, Enum):
    """
    The status of a module instance during an orchestrator run.

    Attributes
    ----------
    DISPATCHED:
        the task is running on a worker pool.
    DONE:
        the module is finished (the task result is applied or the module settled).
    SKIPPED:
        the module does not run for the data (inapplicable, or its branch was skipped).
    """
    DISPATCHED = "dispatched"
    DONE = "done"
    SKIPPED = "skipped"


class ProcessingStatus(str, Enum):
    """
    The result of a document processing run.

    Attributes
    ----------
    OK:
        the run finished, the document is processed.
    FAILED:
        the run was aborted (the first task failure, see ``ProcessingResult.error``).
    """
    OK = "ok"
    FAILED = "failed"
