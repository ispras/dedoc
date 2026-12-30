from unittest import TestCase

from dedoc_future_tests.utils import file_node, page_doc
from dedocutils.data_structures import BBox
from tdm import DefaultDocumentFactory

from dedoc_future.datamodel.metadata.pdf_text import PdfTextMetadata
from dedoc_future.datamodel.nodes.page import PageNodeWrapper
from dedoc_future.datamodel.nodes.pdf_text import PdfTextNode
from dedoc_future.execution.document_state import DocumentState


class TestDocumentStateApply(TestCase):
    def test_update_within_scope(self) -> None:
        doc, pages = page_doc(file_node("/tmp/f.pdf"), numbers=(0, 1))
        state = DocumentState(doc)

        updated_page = PageNodeWrapper.wrap(pages[0]).set_text_layer(True)
        state.apply(doc, frozenset({pages[0].id}), doc.with_nodes([updated_page]))

        self.assertTrue(PageNodeWrapper.wrap(state.doc.id2node[pages[0].id]).text_layer)
        # the other page is untouched
        self.assertIsNone(PageNodeWrapper.wrap(state.doc.id2node[pages[1].id]).text_layer)

    def test_add_children(self) -> None:
        doc, pages = page_doc(file_node("/tmp/f.pdf"), numbers=(0,))
        state = DocumentState(doc)

        text = PdfTextNode(content="hello", metadata=PdfTextMetadata(bbox=BBox(0, 0, 1, 1)))
        result_doc = doc.with_nodes([text]).with_structure({pages[0]: [text]})
        state.apply(doc, frozenset({pages[0].id}), result_doc)

        children = [child.id for child in state.doc.child_nodes(pages[0].id)]
        self.assertIn(text.id, children)

    def test_remove(self) -> None:
        doc, pages = page_doc(file_node("/tmp/f.pdf"), numbers=(0, 1))
        state = DocumentState(doc)

        state.apply(doc, frozenset({pages[1].id}), doc.without_nodes([pages[1]]))

        self.assertNotIn(pages[1].id, state.doc.id2node)
        self.assertIn(pages[0].id, state.doc.id2node)

    def test_touching_outside_scope_rejected(self) -> None:
        doc, pages = page_doc(file_node("/tmp/f.pdf"), numbers=(0, 1))
        state = DocumentState(doc)

        updated_page = PageNodeWrapper.wrap(pages[1]).set_text_layer(True)
        with self.assertRaises(ValueError):
            state.apply(doc, frozenset({pages[0].id}), doc.with_nodes([updated_page]))

    def test_noop_result(self) -> None:
        doc, pages = page_doc(file_node("/tmp/f.pdf"), numbers=(0,))
        state = DocumentState(doc)
        state.apply(doc, frozenset({pages[0].id}), doc)
        self.assertEqual(doc.id2node, state.doc.id2node)


class TestDocumentStateMergeApply(TestCase):
    def test_merge_keeps_the_nodes_the_subtasks_do_not_own(self) -> None:
        # the file and the other subtask's page are not in the subtask document: the merge must leave them alone
        file = file_node("/tmp/f.pdf")
        doc, pages = page_doc(file, numbers=(0, 1))
        subtask = DefaultDocumentFactory.create_document().with_nodes([pages[0]])
        state = DocumentState(doc)

        updated_page = PageNodeWrapper.wrap(pages[0]).set_text_layer(True)
        state.apply(doc, frozenset(subtask.id2node), subtask.with_nodes([updated_page]), merge=True)

        self.assertTrue(PageNodeWrapper.wrap(state.doc.id2node[pages[0].id]).text_layer)
        self.assertIn(file.id, state.doc.id2node)
        self.assertIn(pages[1].id, state.doc.id2node)

    def test_merge_dropping_a_shared_node_rejected(self) -> None:
        # the merge is the union of the subtask documents: dropping one of its nodes is a bug
        file = file_node("/tmp/f.pdf")
        doc, pages = page_doc(file, numbers=(0,))
        subtask = DefaultDocumentFactory.create_document().with_nodes([pages[0]])
        state = DocumentState(doc)

        with self.assertRaises(ValueError):
            state.apply(doc, frozenset(subtask.id2node), subtask.without_nodes([pages[0]]), merge=True)

    def test_merge_updating_a_node_outside_scope_rejected(self) -> None:
        file = file_node("/tmp/f.pdf")
        doc, pages = page_doc(file, numbers=(0, 1))
        subtask = DefaultDocumentFactory.create_document().with_nodes([pages[0]])
        state = DocumentState(doc)

        updated_page = PageNodeWrapper.wrap(pages[1]).set_text_layer(True)
        with self.assertRaises(ValueError):
            state.apply(doc, frozenset(subtask.id2node), subtask.with_nodes([updated_page]), merge=True)
