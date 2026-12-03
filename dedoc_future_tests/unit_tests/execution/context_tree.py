from unittest import TestCase

from tdm import DefaultDocumentFactory

from dedoc_future.errors.config import ConfigError
from dedoc_future.execution import DocumentState
from dedoc_future.execution.context_tree import ContextTree


def make_tree() -> ContextTree:
    # the tests cover the tree structure, the document is a dummy
    return ContextTree(DocumentState(DefaultDocumentFactory.create_document()))


def make_state() -> DocumentState:
    return DocumentState(DefaultDocumentFactory.create_document())


class TestContextTreeStructure(TestCase):

    def test_open_sublanes(self) -> None:
        tree = make_tree()

        sublanes = [tree.open_sublane(0, "split", make_state()) for _ in range(3)]

        # one context per subtask, opened in the subtask order, children kept in that order
        self.assertEqual((0, 1, 2, 3), tree.contexts())
        self.assertEqual(tuple(sublanes), tree.children(0))
        for sublane in sublanes:
            node = tree.node(sublane)
            self.assertEqual("split", node.split)
            self.assertEqual(0, node.parent)

    def test_nested_sublanes(self) -> None:
        tree = make_tree()
        outer = tree.open_sublane(0, "s1", make_state())
        inner = tree.open_sublane(outer, "s2", make_state())

        self.assertEqual((outer,), tree.children(0))
        self.assertEqual((inner,), tree.children(outer))


class TestContextTreeLookup(TestCase):
    def test_is_ancestor(self) -> None:
        tree = make_tree()
        outer = tree.open_sublane(0, "s1", make_state())
        inner = tree.open_sublane(outer, "s2", make_state())

        self.assertTrue(tree.is_ancestor(inner, inner))
        self.assertTrue(tree.is_ancestor(outer, inner))
        self.assertTrue(tree.is_ancestor(0, inner))
        self.assertFalse(tree.is_ancestor(inner, outer))
        self.assertFalse(tree.is_ancestor(inner, 0))

    def test_ancestor_with_split(self) -> None:
        tree = make_tree()
        outer = tree.open_sublane(0, "s1", make_state())
        inner = tree.open_sublane(outer, "s2", make_state())

        self.assertEqual(0, tree.ancestor_with_split(inner, None))
        self.assertEqual(outer, tree.ancestor_with_split(inner, "s1"))
        self.assertEqual(inner, tree.ancestor_with_split(inner, "s2"))
        with self.assertRaises(ConfigError):
            tree.ancestor_with_split(inner, "s3")
