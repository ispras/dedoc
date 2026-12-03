from tdm import DefaultDocumentFactory, TalismanDocument

from dedoc_future.abstract import ContainerSpec, ImmutableBaseModel
from dedoc_future.abstract.modules import SplitModule
from dedoc_future.datamodel.nodes.page import PageNode


class PagesSplitter(SplitModule):
    name = "pages_splitter"
    description = "Split the document into per-page subtasks (in page order)."

    @classmethod
    def container_spec(cls) -> ContainerSpec:
        # the pages and their parent (the file node with the source file path the render needs)
        return ContainerSpec(nodes=frozenset({PageNode}), include_parents=True)

    def run(self, data: TalismanDocument, params: ImmutableBaseModel) -> tuple[TalismanDocument, ...]:
        pages = sorted(data.get_nodes(PageNode), key=lambda page: page.metadata.number)
        if not pages:
            return ()
        # the subtask document carries the page's parent (the file node) along with the page
        file = data.parent(pages[0])
        return tuple(DefaultDocumentFactory.create_document().with_nodes([file, page]).with_structure({file: [page]}) for page in pages)
