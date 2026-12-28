from unittest import TestCase

import numpy as np
from dedoc_future_tests.utils import new_image_node
from tdm import DefaultDocumentFactory, TalismanDocument

from dedoc_future.datamodel.nodes.image import ImageBlobRefNode
from dedoc_future.execution.blob_registry import BlobRegistry


def _doc_with(node: ImageBlobRefNode) -> TalismanDocument:
    return DefaultDocumentFactory.create_document().with_nodes([node])


class TestBlobRegistry(TestCase):
    def setUp(self) -> None:
        self.registry = BlobRegistry()
        self.addCleanup(self.registry.shutdown)

    def _node(self, *, owned: bool = True) -> ImageBlobRefNode:
        node, ref = new_image_node(np.zeros((2, 2, 3), dtype=np.uint8))
        if not owned:
            self.addCleanup(ref.release)  # the registry does not own it: release it here
        return node

    def test_register_new_blob(self) -> None:
        node = self._node()
        self.registry.register([node])
        self.assertEqual(1, self.registry.refcount(node.content))

    def test_release_on_zero(self) -> None:
        node = self._node()
        doc = _doc_with(node)
        self.registry.register([node])
        self.registry.acquire(doc)
        self.assertEqual(2, self.registry.refcount(node.content))

        self.registry.release(doc)  # the task is done with its input
        self.assertEqual(1, self.registry.refcount(node.content))
        node.blob_ref().materialize()  # still alive: the document references it

        self.registry.drop([node])  # the document does not reference it anymore
        self.assertEqual(0, self.registry.refcount(node.content))
        with self.assertRaises(FileNotFoundError):
            node.blob_ref().materialize()

    def test_acquire_ignores_unregistered(self) -> None:
        # a blob the engine does not own (not introduced by a task result) is left alone
        node = self._node(owned=False)
        doc = _doc_with(node)
        self.registry.acquire(doc)
        self.registry.release(doc)
        self.assertEqual(0, self.registry.refcount(node.content))
        node.blob_ref().materialize()  # still alive: the registry never released it

    def test_register_known_blob_is_noop(self) -> None:
        # a reference moved between documents (a merge) does not add a new one
        node = self._node()
        self.registry.register([node])
        self.registry.register([node])
        self.assertEqual(1, self.registry.refcount(node.content))

    def test_drop_unregistered_noop(self) -> None:
        node = self._node(owned=False)
        self.registry.drop([node])
        self.assertEqual(0, self.registry.refcount(node.content))
        node.blob_ref().materialize()

    def test_shutdown_releases_rest(self) -> None:
        node = self._node()
        self.registry.register([node])
        self.registry.shutdown()
        with self.assertRaises(FileNotFoundError):
            node.blob_ref().materialize()
