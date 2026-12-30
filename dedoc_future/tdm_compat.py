"""
Compatibility patch for tdm: thread-safe generation of dataclass views
and process-pool pickling of documents with semantic links.

tdm lazily generates a dataclass "view" type for every datamodel type and registers
it in the type's module (``tdm.helper.module.register_in_module``). The generation is
guarded by a per-type cache, but the cache check and the registration are not atomic:
two threads that hit the cache cold for the same type both build a view class, and
the second registration raises ``RuntimeError`` (a different object under the same name).

The processing engine runs THREAD tasks concurrently on a thread pool, and a task body
builds document views (``doc.with_nodes`` / ``doc.with_node_links`` / ...), so the race
is reachable (intermittent ``RuntimeError`` inside ``doc.with_*`` under concurrent runs).

The patch serializes the cold generation with a reentrant lock (double-checked):
a cache hit stays on the lock-free fast path, and the nested generation of the field
views inside one generation stays in the same lock (hence reentrant).

The second issue: a document's pickled state carries the per-object view cache, and a
link view's state embeds mention views, so the payload references the generated view
classes. A view class is built with ``dataclasses.make_dataclass`` (``types.new_class``),
so its ``__module__`` is ``types`` and tdm registers it in ``sys.modules['types']``.
In-process that resolves (the views were generated when the document was built); in a
spawned process-pool worker nothing has generated the views yet (generation is lazy),
so unpickling the task's fragment container fails with ``AttributeError`` on ``types``.

The fix generates the view types of the fixed tdm mention types eagerly here: every
process that imports the engine (and thus this patch) can resolve the references.
"""
from __future__ import annotations

import threading
from typing import Callable

from tdm.datamodel import mentions as _tdm_mentions
from tdm.datamodel.common import _state as _tdm_state
from tdm.datamodel.common import _view as _tdm_view

_generation_lock = threading.RLock()
_original_generate = _tdm_view.generate_dataclass_view


def _thread_safe_generate_dataclass_view(type_: type) -> tuple[type, Callable[[object], object]]:
    if type_ in _tdm_view._CACHE:
        return _tdm_view._CACHE[type_]
    with _generation_lock:
        if type_ in _tdm_view._CACHE:
            return _tdm_view._CACHE[type_]
        return _original_generate(type_)


_tdm_view.generate_dataclass_view = _thread_safe_generate_dataclass_view
_tdm_state.generate_dataclass_view = _thread_safe_generate_dataclass_view

# Eagerly generate the view types of the fixed tdm mention types, so that a document
# with semantic links (whose pickled state references the mention views) can be
# unpickled in a spawned process-pool worker, where the lazy generation has not run yet.
for _mention_type in _tdm_mentions.__all__:
    _thread_safe_generate_dataclass_view(getattr(_tdm_mentions, _mention_type))
del _mention_type
